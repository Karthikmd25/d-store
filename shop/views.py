
import json
from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.db import transaction
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import notify, payments
from .cart import Cart

from .forms import (
    CheckoutForm,
    CustomerRegistrationForm,
    DeliveryAddressForm,
    CustomerProfileEditForm,
    ProductReviewForm,
)

from .models import (
    Category,
    Product,
    ProductVariant,
    Order,
    OrderItem,
    StockMovement,
    OrderTracking,
    DeliveryAddress,
    CustomerProfile,
    ProductReview,
)


# --------------------------------------------------
# HOME PAGE AND PRODUCT SEARCH
# --------------------------------------------------

def home(request, slug=None):

    categories = Category.objects.all()

    products = Product.objects.filter(is_active=True)

    current = None

    # Category filtering
    if slug:
        current = get_object_or_404(Category, slug=slug)
        products = products.filter(category=current)

    # Product search
    search_query = request.GET.get("q", "").strip()

    if search_query:
        products = products.filter(
            Q(name__icontains=search_query)
            | Q(description__icontains=search_query)
        )

    # Autocomplete product suggestions
    search_suggestions = list(
        Product.objects.filter(
            is_active=True
        ).values_list(
            "name",
            flat=True
        ).distinct()
    )

    return render(
        request,
        "shop/home.html",
        {
            "categories": categories,
            "products": products,
            "current": current,
            "search_query": search_query,
            "search_suggestions": search_suggestions,
        }
    )


# --------------------------------------------------
# BACK BUTTON
# --------------------------------------------------

def _back(request):
    """Return to the previous page if it belongs to this website."""

    url = request.META.get("HTTP_REFERER", "")

    if url and url_has_allowed_host_and_scheme(
        url,
        allowed_hosts={request.get_host()}
    ):
        return url

    return "cart"



# --------------------------------------------------
# PRODUCT DETAILS
# --------------------------------------------------


def product_detail(request, slug):

    product = get_object_or_404(
        Product.objects.select_related("category").prefetch_related(
            "images",
            "variants"
        ),
        slug=slug,
        is_active=True
    )

    variants = product.variants.filter(
        is_active=True
    ).order_by("size", "colour")

    requires_size = variants.exclude(size="").exists()
    requires_colour = variants.exclude(colour="").exists()

    sizes = list(
        variants.exclude(size="")
        .values_list("size", flat=True)
        .distinct()
    )

    colours = list(
        variants.exclude(colour="")
        .values_list("colour", flat=True)
        .distinct()
    )

    # Fetch customer reviews
    reviews = list(
        product.reviews.select_related("user").order_by("-created_at")
    )

    # Calculate average rating
    review_count = len(reviews)

    average_rating = (
        round(
            sum(review.rating for review in reviews) / review_count,
            1
        )
        if review_count else 0
    )

    return render(
        request,
        "shop/product_detail.html",
        {
            "product": product,
            "variants": variants,
            "requires_size": requires_size,
            "requires_colour": requires_colour,
            "sizes": sizes,
            "colours": colours,
            "reviews": reviews,
            "review_count": review_count,
            "average_rating": average_rating,
        }
    )


# --------------------------------------------------
# CART
# --------------------------------------------------


def cart_detail(request):
    items = Cart(request).items()
    subtotal = sum(i["total"] for i in items)

    return render(
        request,
        "shop/cart.html",
        {
            "items": items,
            "subtotal": subtotal,
        }
    )


def _qty(value, default=1):
    """Convert quantity into a whole number of at least 1."""
    try:
        return max(1, int(value))
    except (TypeError, ValueError):
        return default


@require_POST
def cart_add(request, product_id):
    product = get_object_or_404(
        Product,
        id=product_id,
        is_active=True
    )

    qty = _qty(request.POST.get("qty"))

    variants = ProductVariant.objects.filter(
        product=product,
        is_active=True
    )

    variant = None

    if variants.exists():
        variant_id = request.POST.get("variant_id")

        if not variant_id:
            messages.error(
                request,
                "Please select the required product size and colour."
            )
            return redirect("product_detail", slug=product.slug)

        variant = variants.filter(id=variant_id).first()

        if not variant:
            messages.error(
                request,
                "Please select a valid product variation."
            )
            return redirect("product_detail", slug=product.slug)

    stock = variant.stock if variant else product.stock

    if stock < 1:
        messages.error(
            request,
            f"Sorry, {product.name} is out of stock."
        )
        return redirect("product_detail", slug=product.slug)

    final, limited = Cart(request).add(
        product,
        qty,
        variant=variant
    )

    item_name = product.name

    if variant:
        item_name += f" ({variant.display_name})"

    if limited:
        messages.warning(
            request,
            f"Only {stock} of {item_name} available. "
            f"Your cart now has {final}."
        )
    else:
        messages.success(
            request,
            f"{item_name} added to your cart."
        )

    return redirect(_back(request))


@require_POST
def cart_update(request, product_id):
    product = get_object_or_404(
        Product,
        id=product_id,
        is_active=True
    )

    variant = None
    variant_id = request.POST.get("variant_id")
    cart_key = request.POST.get("cart_key")

    if variant_id:
        variant = get_object_or_404(
            ProductVariant,
            id=variant_id,
            product=product,
            is_active=True
        )

    cart = Cart(request)

    final, limited = cart.set_qty(
        product,
        _qty(request.POST.get("qty")),
        variant=variant,
        cart_key=cart_key or None
    )

    stock = variant.stock if variant else product.stock

    if limited:
        messages.warning(
            request,
            f"Only {stock} of {product.name} available. "
            f"We set the quantity to {final}."
        )

    return redirect("cart")


@require_POST
def cart_remove(request, product_id):
    variant_id = request.POST.get("variant_id")
    cart_key = request.POST.get("cart_key")

    variant = None

    if variant_id:
        variant = get_object_or_404(
            ProductVariant,
            id=variant_id,
            product_id=product_id
        )

    Cart(request).remove(
        product_id,
        variant=variant,
        cart_key=cart_key or None
    )

    messages.success(
        request,
        "Item removed from your cart."
    )

    return redirect("cart")


# --------------------------------------------------
# MONEY FORMAT
# --------------------------------------------------

def money(value):

    s = f"{value:,.2f}"

    if s.endswith(".00"):
        s = s[:-3]

    return "₹" + s


# --------------------------------------------------
# DELIVERY ADDRESS FORMATTER
# --------------------------------------------------

def _format_delivery_address(address):
    parts = [
        address.address_line,
        address.landmark,
        address.area,
    ]

    return ", ".join(part for part in parts if part)

    if address.address_line:
        parts.append(address.address_line)

    if address.landmark:
        parts.append("Near " + address.landmark)

    if address.area:
        parts.append(address.area)

    return ", ".join(parts)


# --------------------------------------------------
# CHECKOUT
# --------------------------------------------------


# --------------------------------------------------
# CHECKOUT
# --------------------------------------------------


def checkout(request):

    cart = Cart(request)
    items = cart.items()

    if not items:
        messages.error(request, "Your cart is empty.")
        return redirect("cart")

    # Prevent checkout with an invalid or missing variant.
    if any(
        item.get("requires_variant") and not item.get("variant")
        for item in items
    ):
        messages.error(
            request,
            "Please select the required size and colour for your products."
        )
        return redirect("cart")

    subtotal = sum(item["total"] for item in items)

    # ----------------------------------------------
    # POST: CUSTOMER SUBMITS CHECKOUT
    # ----------------------------------------------

    if request.method == "POST":

        checkout_data = request.POST.copy()

        # Load selected saved address.
        if request.user.is_authenticated:

            selected_address_id = checkout_data.get("saved_address")

            if selected_address_id:

                selected_address = DeliveryAddress.objects.filter(
                    pk=selected_address_id,
                    user=request.user
                ).first()

                if selected_address:

                    checkout_data["name"] = selected_address.full_name
                    checkout_data["phone"] = selected_address.phone
                    checkout_data["address"] = _format_delivery_address(
                        selected_address
                    )
                    checkout_data["city"] = selected_address.city
                    checkout_data["state"] = selected_address.state
                    checkout_data["pincode"] = selected_address.pincode

        form = CheckoutForm(
            checkout_data,
            user=request.user
        )

        if form.is_valid():

            with transaction.atomic():

                # ----------------------------------
                # LOCK PRODUCTS
                # ----------------------------------

                product_ids = list({
                    item["product"].id
                    for item in items
                })

                locked_products = {
                    product.id: product
                    for product in Product.objects.select_for_update().filter(
                        id__in=product_ids
                    )
                }

                # ----------------------------------
                # LOCK SELECTED VARIANTS
                # ----------------------------------

                variant_ids = [
                    item["variant"].id
                    for item in items
                    if item.get("variant")
                ]

                locked_variants = {
                    variant.id: variant
                    for variant in ProductVariant.objects.select_for_update().filter(
                        id__in=variant_ids,
                        is_active=True
                    )
                }

                # ----------------------------------
                # VALIDATE ALL STOCK BEFORE ORDER
                # ----------------------------------

                checkout_total = 0

                for item in items:

                    product = locked_products.get(
                        item["product"].id
                    )

                    if product is None or not product.is_active:

                        messages.error(
                            request,
                            f"{item['product'].name} is no longer available."
                        )

                        return redirect("cart")

                    variant = item.get("variant")

                    if variant:

                        variant = locked_variants.get(variant.id)

                        if (
                            variant is None
                            or variant.product_id != product.id
                        ):

                            messages.error(
                                request,
                                "One of your selected product variations is no longer available."
                            )

                            return redirect("cart")

                        available_stock = variant.stock
                        item_price = variant.price

                    else:

                        # Do not allow products with active variants
                        # to be purchased without selecting a variant.
                        if ProductVariant.objects.filter(
                            product=product,
                            is_active=True
                        ).exists():

                            messages.error(
                                request,
                                f"Please select a size and colour for {product.name}."
                            )

                            return redirect("cart")

                        available_stock = product.stock
                        item_price = product.price

                    if available_stock < item["qty"]:

                        messages.error(
                            request,
                            f"Only {available_stock} of {product.name} "
                            "are available. Please update your cart."
                        )

                        return redirect("cart")

                    checkout_total += item_price * item["qty"]

                # ----------------------------------
                # CREATE ORDER
                # ----------------------------------

                order = form.save(commit=False)

                if request.user.is_authenticated:
                    order.user = request.user

                order.total = checkout_total
                order.save()

                # ----------------------------------
                # FIRST ORDER TRACKING UPDATE
                # ----------------------------------

                OrderTracking.objects.create(
                    order=order,
                    status="order_placed",
                    message="Your order has been placed successfully."
                )

                # ----------------------------------
                # CREATE ORDER ITEMS AND DEDUCT STOCK
                # ----------------------------------

                for item in items:

                    product = locked_products[item["product"].id]
                    variant = item.get("variant")

                    if variant:

                        variant = locked_variants[variant.id]

                        item_price = variant.price
                        previous_stock = variant.stock

                        # Deduct selected variant stock.
                        variant.stock -= item["qty"]

                        variant.save(update_fields=["stock"])

                        # Store selected variant in order history.
                        OrderItem.objects.create(
                            order=order,
                            product=product,
                            variant=variant,
                            variant_size=variant.size,
                            variant_colour=variant.colour,
                            name=product.name,
                            price=item_price,
                            quantity=item["qty"]
                        )

                        # Record variant stock movement.
                        StockMovement.objects.create(
                            product=product,
                            variant=variant,
                            variant_label=variant.display_name,
                            product_name=product.name,
                            previous_stock=previous_stock,
                            new_stock=variant.stock,
                            quantity_changed=-item["qty"],
                            reason="new_order",
                            order=order,
                            changed_by=(
                                request.user
                                if request.user.is_authenticated
                                else None
                            ),
                        )

                        current_stock = variant.stock

                    else:

                        item_price = product.price
                        previous_stock = product.stock

                        # Deduct normal product stock.
                        product.stock -= item["qty"]

                        product.save(update_fields=["stock"])

                        OrderItem.objects.create(
                            order=order,
                            product=product,
                            name=product.name,
                            price=item_price,
                            quantity=item["qty"]
                        )

                        # Record normal stock movement.
                        StockMovement.objects.create(
                            product=product,
                            product_name=product.name,
                            previous_stock=previous_stock,
                            new_stock=product.stock,
                            quantity_changed=-item["qty"],
                            reason="new_order",
                            order=order,
                            changed_by=(
                                request.user
                                if request.user.is_authenticated
                                else None
                            ),
                        )

                        current_stock = product.stock

                    # Telegram stock notification after commit.
                    transaction.on_commit(
                        lambda product=product,
                        old_stock=previous_stock,
                        new_stock=current_stock:
                            notify.stock_alert(
                                product,
                                old_stock,
                                new_stock
                            )
                    )

            # ----------------------------------
            # CLEAR CART AFTER SUCCESSFUL ORDER
            # ----------------------------------

            cart.clear()

            request.session["last_order"] = order.order_number

            # ----------------------------------
            # RAZORPAY PAYMENT
            # ----------------------------------

            if order.payment_method == "RZP":

                return redirect(
                    "pay",
                    order_number=order.order_number
                )

            # ----------------------------------
            # TELEGRAM NEW ORDER NOTIFICATION
            # ----------------------------------

            transaction.on_commit(
                lambda: notify.new_order(order)
            )

            return redirect(
                "order_success",
                order_number=order.order_number
            )

    # ----------------------------------------------
    # GET: DISPLAY CHECKOUT PAGE
    # ----------------------------------------------

    else:

        form = CheckoutForm(user=request.user)

        # Automatically load default saved address.
        if request.user.is_authenticated:

            default_address = DeliveryAddress.objects.filter(
                user=request.user,
                is_default=True
            ).first()

            if not default_address:

                default_address = DeliveryAddress.objects.filter(
                    user=request.user
                ).first()

            if default_address:

                form.initial.update({
                    "saved_address": default_address.pk,
                    "name": default_address.full_name,
                    "phone": default_address.phone,
                    "address": _format_delivery_address(default_address),
                    "city": default_address.city,
                    "state": default_address.state,
                    "pincode": default_address.pincode,
                })

    return render(
        request,
        "shop/checkout.html",
        {
            "form": form,
            "items": items,
            "subtotal": subtotal,
        }
    )


# --------------------------------------------------
# ORDER SUCCESS
# --------------------------------------------------

def order_success(request, order_number):

    # Only the person who placed this order can view it
    if request.session.get("last_order") != order_number:
        raise Http404

    order = Order.objects.filter(
        order_number=order_number
    ).first()

    if order is None:

        request.session.pop("last_order", None)

        messages.error(
            request,
            "We could not find that order. "
            "Please contact us on WhatsApp."
        )

        return redirect("home")

    items = list(order.items.all())

    lines = "\n".join(
        f"{n}. {it.name} x {it.quantity} = {money(it.line_total())}"
        for n, it in enumerate(items, 1)
    )

    if order.payment_method == "COD":

        pay_text = "Cash on Delivery"

    elif order.payment_method == "RZP":

        pay_text = (
            "Paid online (Razorpay)"
            if order.paid
            else "Online payment pending"
        )

    else:

        pay_text = (
            "UPI / Bank transfer – please send payment details"
        )

    msg = (
        f"New Order {order.order_number}\n\n"
        f"Name: {order.name}\nPhone: {order.phone}\n"
        f"Address: {order.address}, {order.city}, "
        f"{order.state} - {order.pincode}\n\n"
        f"Items:\n{lines}\n\n"
        f"Total: {money(order.total)}\nPayment: {pay_text}"
    )

    wa_url = (
        f"https://wa.me/{settings.WHATSAPP_NUMBER}"
        f"?text={quote(msg)}"
    )

    upi_url = ""

    if order.payment_method == "UPI" and settings.UPI_ID:

        upi_url = (
            f"upi://pay?pa={quote(settings.UPI_ID)}"
            f"&pn={quote(settings.SHOP_NAME)}"
            f"&am={order.total}&cu=INR"
            f"&tn={order.order_number}"
        )

    return render(
        request,
        "shop/order_success.html",
        {
            "order": order,
            "items": items,
            "wa_url": wa_url,
            "upi_url": upi_url,
            "upi_configured": bool(settings.UPI_ID),
            "payment_pending": (
                order.payment_method == "RZP"
                and not order.paid
                and order.status != "cancelled"
            ),
        }
    )


# --------------------------------------------------
# RAZORPAY PAYMENT
# --------------------------------------------------

def pay(request, order_number):
    """Page that opens the Razorpay payment window."""

    if request.session.get("last_order") != order_number:
        raise Http404

    order = get_object_or_404(
        Order,
        order_number=order_number,
        payment_method="RZP"
    )

    if order.paid or order.status == "cancelled":

        return redirect(
            "order_success",
            order_number=order_number
        )

    if payments.practice_mode():

        return render(
            request,
            "shop/pay_practice.html",
            {"order": order}
        )

    if not payments.is_configured():

        messages.error(
            request,
            "Online payment is not available right now. "
            "Please contact us on WhatsApp."
        )

        return redirect(
            "order_success",
            order_number=order_number
        )

    try:

        if not order.razorpay_order_id:

            order.razorpay_order_id = payments.create_order(order)

            order.save(
                update_fields=["razorpay_order_id"]
            )

    except payments.PaymentError as e:

        messages.error(request, str(e))

        return redirect(
            "order_success",
            order_number=order_number
        )

    return render(
        request,
        "shop/pay.html",
        {
            "order": order,
            "key_id": settings.RAZORPAY_KEY_ID,
            "amount_paise": payments.to_paise(order.total),
            "shop_name": settings.SHOP_NAME,
        }
    )


# --------------------------------------------------
# RAZORPAY PRACTICE PAYMENT
# --------------------------------------------------

@require_POST
def payment_practice(request, order_number):
    """Practice payment. Disabled when DEBUG is False."""

    if (
        not payments.practice_mode()
        or request.session.get("last_order") != order_number
    ):
        raise Http404

    order = get_object_or_404(
        Order,
        order_number=order_number,
        payment_method="RZP"
    )

    if request.POST.get("result") == "success":

        if order.mark_paid(
            "pay_PRACTICE_" + order.order_number
        ):
            notify.paid_order(order)

        messages.success(
            request,
            "Practice payment received. Thank you!"
        )

    else:

        messages.error(
            request,
            "Practice payment failed. You can try again."
        )

    return redirect(
        "order_success",
        order_number=order_number
    )


# --------------------------------------------------
# RAZORPAY PAYMENT VERIFICATION
# --------------------------------------------------

def payment_verify(request):
    """Verify the online payment result sent by the browser."""

    rzp_order = request.POST.get(
        "razorpay_order_id",
        ""
    )

    order = (
        Order.objects.filter(
            razorpay_order_id=rzp_order
        ).first()
        if rzp_order
        else None
    )

    if (
        order is None
        or request.session.get("last_order") != order.order_number
    ):
        raise Http404

    if payments.verify_payment_signature(
        rzp_order,
        request.POST.get("razorpay_payment_id", ""),
        request.POST.get("razorpay_signature", "")
    ):

        if order.mark_paid(
            request.POST.get("razorpay_payment_id", "")
        ):
            notify.paid_order(order)

        messages.success(
            request,
            "Payment received. Thank you!"
        )

    else:

        messages.error(
            request,
            "We could not verify your payment. "
            "If money was deducted, please contact us on WhatsApp "
            "with your order number."
        )

    return redirect(
        "order_success",
        order_number=order.order_number
    )


# --------------------------------------------------
# CUSTOMER REGISTRATION
# --------------------------------------------------

def register(request):

    if request.user.is_authenticated:
        return redirect("customer_account")

    if request.method == "POST":

        form = CustomerRegistrationForm(request.POST)

        if form.is_valid():

            user = form.save()

            login(request, user, backend="django.contrib.auth.backends.ModelBackend")

            messages.success(
                request,
                "Your D STORE account has been created successfully!"
            )

            return redirect("customer_account")

    else:

        form = CustomerRegistrationForm()

    return render(
        request,
        "shop/register.html",
        {"form": form}
    )


# --------------------------------------------------
# CUSTOMER LOGIN
# --------------------------------------------------

def customer_login(request):

    if request.user.is_authenticated:
        return redirect("customer_account")

    if request.method == "POST":

        form = AuthenticationForm(
            request,
            data=request.POST
        )

        if form.is_valid():

            user = form.get_user()

            login(request, user)

            messages.success(
                request,
                "Welcome back to D STORE!"
            )

            return redirect("customer_account")

    else:

        form = AuthenticationForm()

    return render(
        request,
        "shop/login.html",
        {"form": form}
    )


# --------------------------------------------------
# CUSTOMER LOGOUT
# --------------------------------------------------

def customer_logout(request):

    if request.method == "POST":

        logout(request)

        messages.success(
            request,
            "You have logged out successfully."
        )

    return redirect("home")


# --------------------------------------------------
# CUSTOMER ACCOUNT
# --------------------------------------------------



@login_required
def customer_account(request):

    # Customer profile
    profile, created = CustomerProfile.objects.get_or_create(
        user=request.user
    )

    # Edit customer profile
    if request.method == "POST":
        form = CustomerProfileEditForm(
            request.POST,
            instance=profile,
            user=request.user
        )

        if form.is_valid():
            form.save()

            messages.success(
                request,
                "Your profile has been updated successfully!"
            )

            return redirect("customer_account")

    else:
        form = CustomerProfileEditForm(
            instance=profile,
            user=request.user
        )

    # Customer orders
    orders = Order.objects.filter(
        user=request.user
    ).prefetch_related(
         "items__product",
        "tracking_updates"
    )

    # Search orders by order number.
    search_query = request.GET.get("q", "").strip()

    if search_query:
        orders = orders.filter(
            order_number__icontains=search_query
        )

    # Filter orders by status.
    selected_status = request.GET.get("status", "")

    valid_statuses = [
        choice[0] for choice in Order.STATUS_CHOICES
    ]

    if selected_status in valid_statuses:
        orders = orders.filter(status=selected_status)
    else:
        selected_status = ""

    return render(
        request,
        "shop/account.html",
        {
            "orders": orders,
            "search_query": search_query,
            "selected_status": selected_status,
            "status_choices": Order.STATUS_CHOICES,
            "profile_form": form,
        }
    )


# --------------------------------------------------
# CUSTOMER PRODUCT REVIEW
# --------------------------------------------------

@login_required
def submit_product_review(request, product_id):

    product = get_object_or_404(
        Product,
        pk=product_id,
        is_active=True
    )

    # Check whether this customer has purchased
    # this product in a delivered order.

    delivered_order = Order.objects.filter(
        user=request.user,
        status="delivered",
        items__product=product
    ).order_by("-created").first()

    if not delivered_order:

        messages.error(
            request,
            "You can review this product only after it has been delivered."
        )

        return redirect("customer_account")

    # Find an existing review so the customer
    # can update it instead of creating duplicates.

    existing_review = ProductReview.objects.filter(
        user=request.user,
        product=product
    ).first()

    if request.method == "POST":

        form = ProductReviewForm(
            request.POST,
            request.FILES,
            instance=existing_review
        )

        if form.is_valid():

            review = form.save(commit=False)

            review.user = request.user
            review.product = product
            review.order = delivered_order

            review.save()

            messages.success(
                request,
                "Your product review has been submitted successfully!"
            )

            return redirect("customer_account")

    else:

        form = ProductReviewForm(
            instance=existing_review
        )

    return render(
        request,
        "shop/product_review_form.html",
        {
            "product": product,
            "form": form,
            "existing_review": existing_review,
        }
    )


# --------------------------------------------------
# CUSTOMER SAVED DELIVERY ADDRESSES
# --------------------------------------------------

@login_required
def customer_addresses(request):

    search_query = request.GET.get("q", "").strip()

    addresses = DeliveryAddress.objects.filter(
        user=request.user
    )

    if search_query:

        addresses = addresses.filter(
            Q(full_name__icontains=search_query)
            | Q(phone__icontains=search_query)
            | Q(address_line__icontains=search_query)
            | Q(landmark__icontains=search_query)
            | Q(area__icontains=search_query)
            | Q(city__icontains=search_query)
            | Q(state__icontains=search_query)
            | Q(pincode__icontains=search_query)
        )

    return render(
        request,
        "shop/addresses.html",
        {
            "addresses": addresses,
            "search_query": search_query,
        }
    )


# --------------------------------------------------
# ADD NEW DELIVERY ADDRESS
# --------------------------------------------------

@login_required
def add_delivery_address(request):

    if request.method == "POST":

        form = DeliveryAddressForm(request.POST)

        if form.is_valid():

            address = form.save(commit=False)

            address.user = request.user

            has_address = DeliveryAddress.objects.filter(
                user=request.user
            ).exists()

            # First saved address becomes default
            if address.is_default or not has_address:

                DeliveryAddress.objects.filter(
                    user=request.user
                ).update(is_default=False)

                address.is_default = True

            address.save()

            messages.success(
                request,
                "Your delivery address has been saved successfully!"
            )

            return redirect("customer_addresses")

    else:

        form = DeliveryAddressForm()

    return render(
        request,
        "shop/address_form.html",
        {
            "form": form,
        }
    )


# --------------------------------------------------
# EDIT SAVED DELIVERY ADDRESS
# --------------------------------------------------

@login_required
def edit_delivery_address(request, address_id):

    address = get_object_or_404(
        DeliveryAddress,
        id=address_id,
        user=request.user
    )

    was_default = address.is_default

    if request.method == "POST":

        form = DeliveryAddressForm(
            request.POST,
            instance=address
        )

        if form.is_valid():

            updated_address = form.save(commit=False)

            if updated_address.is_default:

                DeliveryAddress.objects.filter(
                    user=request.user
                ).exclude(
                    id=address.id
                ).update(is_default=False)

            updated_address.save()

            # Ensure that a default address remains selected
            if was_default and not updated_address.is_default:

                next_address = DeliveryAddress.objects.filter(
                    user=request.user
                ).exclude(
                    id=address.id
                ).order_by("created_at").first()

                if next_address:

                    next_address.is_default = True

                    next_address.save(
                        update_fields=["is_default"]
                    )

                else:

                    updated_address.is_default = True

                    updated_address.save(
                        update_fields=["is_default"]
                    )

            messages.success(
                request,
                "Delivery address updated successfully!"
            )

            return redirect("customer_addresses")

    else:

        form = DeliveryAddressForm(
            instance=address
        )

    return render(
        request,
        "shop/address_form.html",
        {
            "form": form,
            "editing": True,
        }
    )


# --------------------------------------------------
# SET DEFAULT DELIVERY ADDRESS
# --------------------------------------------------

@login_required
@require_POST
def set_default_address(request, address_id):

    address = get_object_or_404(
        DeliveryAddress,
        id=address_id,
        user=request.user
    )

    with transaction.atomic():

        DeliveryAddress.objects.filter(
            user=request.user
        ).update(is_default=False)

        address.is_default = True

        address.save(
            update_fields=["is_default"]
        )

    messages.success(
        request,
        "Default delivery address changed successfully!"
    )

    return redirect("customer_addresses")


# --------------------------------------------------
# DELETE DELIVERY ADDRESS
# --------------------------------------------------

@login_required
@require_POST
def delete_delivery_address(request, address_id):

    address = get_object_or_404(
        DeliveryAddress,
        id=address_id,
        user=request.user
    )

    was_default = address.is_default

    address.delete()

    # Choose another default if the deleted address was default
    if was_default:

        next_address = DeliveryAddress.objects.filter(
            user=request.user
        ).order_by("created_at").first()

        if next_address:

            next_address.is_default = True

            next_address.save(
                update_fields=["is_default"]
            )

    messages.success(
        request,
        "Delivery address deleted successfully!"
    )

    return redirect("customer_addresses")


# --------------------------------------------------
# CUSTOMER ORDER DETAILS
# --------------------------------------------------

@login_required
def order_details(request, order_number):

    order = get_object_or_404(
        Order.objects.prefetch_related(
            "items",
            "tracking_updates"
        ),
        order_number=order_number,
        user=request.user
    )

    latest_tracking_update = order.tracking_updates.last()

    return render(
        request,
        "shop/order_details.html",
        {
            "order": order,
            "items": order.items.all(),
            "tracking_updates": order.tracking_updates.all(),
            "latest_tracking_update": latest_tracking_update,
        }
    )


# --------------------------------------------------
# RAZORPAY WEBHOOK
# --------------------------------------------------

@csrf_exempt
@require_POST
def razorpay_webhook(request):
    """Razorpay sends payment updates to this endpoint."""

    if not payments.verify_webhook_signature(
        request.body,
        request.headers.get("X-Razorpay-Signature", "")
    ):

        return HttpResponse(status=400)

    try:

        event = json.loads(request.body)

    except ValueError:

        return HttpResponse(status=400)

    if event.get("event") in ("payment.captured", "order.paid"):

        payment = (
            event.get("payload", {})
            .get("payment", {})
            .get("entity", {})
        )

        rzp_order = payment.get("order_id")

        order = (
            Order.objects.filter(
                razorpay_order_id=rzp_order
            ).first()
            if rzp_order
            else None
        )

        if (
            order
            and payment.get("amount") == payments.to_paise(order.total)
        ):

            if order.mark_paid(payment.get("id", "")):
                notify.paid_order(order)

    return HttpResponse(status=200)
