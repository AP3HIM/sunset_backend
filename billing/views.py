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


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def me(request):
    m, _ = Membership.objects.get_or_create(user=request.user)
    return Response({
        "id": request.user.pk,
        "username": request.user.get_username(),
        "email": request.user.email,
        "plan": m.plan,
    })