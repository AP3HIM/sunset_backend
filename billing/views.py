import json
import os

import stripe
from django.contrib.auth import get_user_model
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Membership
from datetime import timedelta
from django.utils import timezone
from .models import Membership, UploadLog
from .limits import caption_usage

WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")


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


FREE_WEEKLY_UPLOADS = 5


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
    return Response({
        "id": request.user.pk,
        "username": request.user.get_username(),
        "email": request.user.email,
        "plan": m.plan,
        "usage": _usage(request.user, m.plan),
        "captions": caption_usage(request.user, m.plan),
    })

@api_view(["POST"])
@permission_classes([IsAuthenticated])
def authorize_upload(request):
    m, _ = Membership.objects.get_or_create(user=request.user)
    usage = _usage(request.user, m.plan)

    if m.plan != "pro" and usage["remaining"] <= 0:
        since = timezone.now() - timedelta(days=7)
        oldest = (
            UploadLog.objects.filter(user=request.user, created_at__gte=since)
            .order_by("created_at").first()
        )
        resets_at = (oldest.created_at + timedelta(days=7)).isoformat() if oldest else None
        return Response(
            {"allowed": False, "plan": m.plan, **usage, "resets_at": resets_at},
            status=403,
        )

    plats = request.data.get("platforms") or []
    if not isinstance(plats, list):
        plats = []
    UploadLog.objects.create(user=request.user, platforms=",".join(map(str, plats))[:100])
    return Response({"allowed": True, "plan": m.plan, **_usage(request.user, m.plan)})