import json
import os
from datetime import timedelta

import stripe
from django.contrib.auth import get_user_model
from django.http import HttpResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .limits import caption_usage, effective_plan
from .models import Membership, UploadLog

WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")
FREE_WEEKLY_UPLOADS = 5
TRIAL_CODES = {"linkedin": {"days": 7, "max": 100}}  # first 100 people


@csrf_exempt
def stripe_webhook(request):
    sig = request.META.get("HTTP_STRIPE_SIGNATURE", "")
    try:
        event = stripe.Webhook.construct_event(request.body, sig, WEBHOOK_SECRET)
    except Exception:
        return HttpResponse(status=400)  # bad signature: not from Stripe

    obj = json.loads(request.body)["data"]["object"]
    etype = event["type"]

    if etype == "checkout.session.completed":
        paid = obj.get("payment_status") in ("paid", "no_payment_required")
        user = None
        try:
            user = get_user_model().objects.filter(pk=int(obj.get("client_reference_id"))).first()
        except (TypeError, ValueError):
            pass
        if user and paid:
            Membership.objects.update_or_create(
                user=user,
                defaults={"plan": "pro", "stripe_customer_id": obj.get("customer") or ""},
            )

    elif etype == "customer.subscription.deleted":
        Membership.objects.filter(stripe_customer_id=obj.get("customer")).update(plan="free")

    return HttpResponse(status=200)


def _usage(user, plan):
    since = timezone.now() - timedelta(days=7)
    used = UploadLog.objects.filter(user=user, created_at__gte=since).count()
    if plan == "pro":
        return {"used": used, "limit": None, "remaining": None}
    return {
        "used": used,
        "limit": FREE_WEEKLY_UPLOADS,
        "remaining": max(0, FREE_WEEKLY_UPLOADS - used),
    }


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def me(request):
    m, _ = Membership.objects.get_or_create(user=request.user)
    plan = effective_plan(m)
    on_trial = m.plan != "pro" and plan == "pro"
    return Response({
        "id": request.user.pk,
        "username": request.user.get_username(),
        "email": request.user.email,
        "plan": plan,
        "trial_ends_at": m.trial_ends_at.isoformat() if on_trial else None,
        "usage": _usage(request.user, plan),
        "captions": caption_usage(request.user, plan),
    })


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def authorize_upload(request):
    m, _ = Membership.objects.get_or_create(user=request.user)
    plan = effective_plan(m)
    usage = _usage(request.user, plan)

    if plan != "pro" and usage["remaining"] <= 0:
        since = timezone.now() - timedelta(days=7)
        oldest = (
            UploadLog.objects.filter(user=request.user, created_at__gte=since)
            .order_by("created_at").first()
        )
        resets_at = (oldest.created_at + timedelta(days=7)).isoformat() if oldest else None
        return Response(
            {"allowed": False, "plan": plan, **usage, "resets_at": resets_at},
            status=403,
        )

    plats = request.data.get("platforms") or []
    if not isinstance(plats, list):
        plats = []
    UploadLog.objects.create(user=request.user, platforms=",".join(map(str, plats))[:100])
    return Response({"allowed": True, "plan": plan, **_usage(request.user, plan)})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def redeem_trial(request):
    code = str(request.data.get("code", "")).strip().lower()
    cfg = TRIAL_CODES.get(code)
    if not cfg:
        return Response({"error": "That trial link isn't valid."}, status=400)
    m, _ = Membership.objects.get_or_create(user=request.user)
    if m.plan == "pro":
        return Response({"error": "You're already on Pro."}, status=409)
    if m.trial_ends_at:
        return Response({"error": "A trial was already used on this account."}, status=409)
    if Membership.objects.filter(trial_code=code).count() >= cfg["max"]:
        return Response({"error": "This trial offer is full."}, status=410)
    m.trial_code = code
    m.trial_ends_at = timezone.now() + timedelta(days=cfg["days"])
    m.save()
    return Response({"ok": True, "plan": "pro", "trial_ends_at": m.trial_ends_at.isoformat()})