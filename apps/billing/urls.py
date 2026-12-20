from django.urls import path

from apps.billing.views import CheckoutView

app_name = "billing"

urlpatterns = [
    path("checkout/", CheckoutView.as_view(), name="checkout"),
]
