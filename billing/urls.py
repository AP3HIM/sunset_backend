# billing/urls.py

from django.urls import path
from .views import me, authorize_upload, redeem_trial

urlpatterns = [
    path("me/", me, name="billing-me"),
    path("uploads/authorize/", authorize_upload, name="authorize-upload"),
    path("trial/redeem/", redeem_trial)
]