from datetime import timedelta
from django.utils import timezone
from .models import CaptionLog

FREE_MONTHLY_CAPTIONS = 10
PRO_MONTHLY_CAPTIONS = 300
DAILY_CAPTION_CAP = 40  # per user, any plan: keeps a runaway script from costing you


def caption_usage(user, plan):
    now = timezone.now()
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    used = CaptionLog.objects.filter(user=user, created_at__gte=start).count()
    limit = PRO_MONTHLY_CAPTIONS if plan == "pro" else FREE_MONTHLY_CAPTIONS
    return {"used": used, "limit": limit, "remaining": max(0, limit - used)}


def captions_last_day(user):
    since = timezone.now() - timedelta(days=1)
    return CaptionLog.objects.filter(user=user, created_at__gte=since).count()

def effective_plan(m):
    if m.plan == "pro":
        return "pro"
    if m.trial_ends_at and m.trial_ends_at > timezone.now():
        return "pro"
    return "free"