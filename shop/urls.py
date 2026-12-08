
from django.urls import path
from . import views


urlpatterns = [

    # Home and Categories
    path("", views.home, name="home"),
    path("category/<slug:slug>/", views.home, name="category"),
    path("product/<slug:slug>/", views.product_detail, name="product_detail"),
    # Cart
    path("cart/", views.cart_detail, name="cart"),
    path("cart/add/<int:product_id>/", views.cart_add, name="cart_add"),
    path("cart/update/<int:product_id>/", views.cart_update, name="cart_update"),
    path("cart/remove/<int:product_id>/", views.cart_remove, name="cart_remove"),

    # Checkout and Orders
    path("checkout/", views.checkout, name="checkout"),
    path("order/<str:order_number>/", views.order_success, name="order_success"),

    # Payments
    path("pay/<str:order_number>/", views.pay, name="pay"),
    path("payment/webhook/", views.razorpay_webhook, name="razorpay_webhook"),
    path(
        "payment/practice/<str:order_number>/",
        views.payment_practice,
        name="payment_practice"
    ),

    # Customer Accounts
    path("register/", views.register, name="register"),
    path("login/", views.customer_login, name="customer_login"),
    path("logout/", views.customer_logout, name="customer_logout"),
    path("account/", views.customer_account, name="customer_account"),

    # Customer Order Details
    path(
        "account/orders/<str:order_number>/",
        views.order_details,
        name="order_details"
    ),

    # Customer Saved Addresses
    path(
        "account/addresses/",
        views.customer_addresses,
        name="customer_addresses"
    ),

    path(
    "product/<int:product_id>/review/",
    views.submit_product_review,
    name="submit_product_review"
),

    # Add New Delivery Address
    path(
        "account/addresses/add/",
        views.add_delivery_address,
        name="add_delivery_address"
    ),

    # Edit saved address
path(
    "account/addresses/edit/<int:address_id>/",
    views.edit_delivery_address,
    name="edit_delivery_address"
),

# Set default address
path(
    "account/addresses/default/<int:address_id>/",
    views.set_default_address,
    name="set_default_address"
),

# Delete saved address
path(
    "account/addresses/delete/<int:address_id>/",
    views.delete_delivery_address,
    name="delete_delivery_address"
),

]
