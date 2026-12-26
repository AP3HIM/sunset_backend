from django.db import models
from django.conf import settings
from django.contrib.auth.models import User


# Create your models here.
# billing/models.py

class Customer(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    stripe_customer_id = models.CharField(max_length=100)

class Membership(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="membership"
    )
    plan = models.CharField(max_length=10, default="free")  # "free" or "pro"
    stripe_customer_id = models.CharField(max_length=64, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    trial_ends_at = models.DateTimeField(null=True, blank=True)
    trial_code = models.CharField(max_length=40, blank=True)

    def __str__(self):
        return f"{self.user} ({self.plan})"

class Subscription(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE)
    stripe_subscription_id = models.CharField(max_length=100)
    status = models.CharField(max_length=50)  # active, canceled, etc.
    created = models.DateTimeField(auto_now_add=True)

class UploadLog(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="upload_logs"
    )
    platforms = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

class CaptionLog(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="caption_logs"
    )
    platform = models.CharField(max_length=20, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)