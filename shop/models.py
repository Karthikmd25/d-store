
import secrets

from django.conf import settings
from django.db import models
from django.db.models import F


# --------------------------------------------------
# CATEGORY MODEL
# --------------------------------------------------

class Category(models.Model):
    name = models.CharField(max_length=50)
    slug = models.SlugField(unique=True)
    icon = models.CharField(
        max_length=4,
        blank=True,
        help_text="An emoji, e.g. 🏏"
    )

    class Meta:
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name


# --------------------------------------------------
# PRODUCT MODEL
# --------------------------------------------------

class Product(models.Model):
    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE,
        related_name="products"
    )

    name = models.CharField(max_length=120)
    slug = models.SlugField(unique=True)
    description = models.TextField(blank=True)

    price = models.DecimalField(
        max_digits=8,
        decimal_places=2
    )

    old_price = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True
    )

    rating = models.DecimalField(
        max_digits=2,
        decimal_places=1,
        default=0
    )

    image = models.ImageField(
        upload_to="products/",
        blank=True
    )

    stock = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return self.name

    @property
    def has_active_variants(self):
        return self.variants.filter(is_active=True).exists()

    @property
    def available_stock(self):
        variants = self.variants.filter(is_active=True)

        if variants.exists():
            return variants.aggregate(
                total=models.Sum("stock")
            )["total"] or 0

        return self.stock

    @property
    def display_price(self):
        variants = self.variants.filter(is_active=True)

        if variants.exists():
            return variants.order_by("price").first().price

        return self.price

    def star_list(self):
        r = float(self.rating)
        full = int(r)
        half = 1 if r - full >= 0.5 else 0
        return (
            ["full"] * full
            + ["half"] * half
            + ["empty"] * (5 - full - half)
        )


# --------------------------------------------------
# PRODUCT IMAGE GALLERY
# --------------------------------------------------

class ProductImage(models.Model):
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="images"
    )

    image = models.ImageField(
        upload_to="products/gallery/"
    )

    alt_text = models.CharField(
        max_length=150,
        blank=True
    )

    sort_order = models.PositiveIntegerField(default=0)

    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["sort_order", "id"]
        verbose_name = "Product Image"
        verbose_name_plural = "Product Images"

    def __str__(self):
        return f"{self.product.name} - Image {self.pk}"


# --------------------------------------------------
# PRODUCT SIZE / COLOUR VARIANTS
# --------------------------------------------------

class ProductVariant(models.Model):
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="variants"
    )

    size = models.CharField(
        max_length=30,
        blank=True
    )

    colour = models.CharField(
        max_length=40,
        blank=True
    )

    image = models.ImageField(
        upload_to="products/variants/",
        blank=True
    )

    sku = models.CharField(
        max_length=60,
        blank=True
    )

    price = models.DecimalField(
        max_digits=8,
        decimal_places=2
    )

    stock = models.PositiveIntegerField(default=0)

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["size", "colour", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "size", "colour"],
                name="unique_product_size_colour"
            )
        ]

    def __str__(self):
        options = []

        if self.size:
            options.append(self.size)

        if self.colour:
            options.append(self.colour)

        label = " / ".join(options) if options else "Standard"

        return f"{self.product.name} - {label}"

    @property
    def display_name(self):
        options = []

        if self.size:
            options.append(self.size)

        if self.colour:
            options.append(self.colour)

        return " / ".join(options) if options else "Standard"


# --------------------------------------------------
# ORDER NUMBER GENERATOR
# --------------------------------------------------

def make_order_number():
    return "KM" + secrets.token_hex(4).upper()


# --------------------------------------------------
# ORDER MODEL
# --------------------------------------------------

class Order(models.Model):

    PAYMENT_CHOICES = [
        ("RZP", "Pay online (UPI / Cards / Net banking)"),
        ("UPI", "UPI / Bank transfer"),
        ("COD", "Cash on Delivery"),
    ]

    STATUS_CHOICES = [
        ("new", "New"),
        ("confirmed", "Confirmed"),
        ("shipped", "Shipped"),
        ("delivered", "Delivered"),
        ("cancelled", "Cancelled"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="shop_orders"
    )

    order_number = models.CharField(
        max_length=12,
        unique=True,
        default=make_order_number,
        editable=False
    )

    name = models.CharField("Full name", max_length=100)
    phone = models.CharField("Mobile number", max_length=15)
    address = models.TextField("Delivery address")
    city = models.CharField(max_length=60)
    state = models.CharField(max_length=60)
    pincode = models.CharField(max_length=6)

    payment_method = models.CharField(
        max_length=3,
        choices=PAYMENT_CHOICES,
        default="UPI"
    )

    paid = models.BooleanField(default=False)

    razorpay_order_id = models.CharField(
        max_length=40,
        blank=True
    )

    razorpay_payment_id = models.CharField(
        max_length=40,
        blank=True
    )

    status = models.CharField(
        max_length=12,
        choices=STATUS_CHOICES,
        default="new"
    )

    total = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0
    )

    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return f"{self.order_number} - {self.name}"

    def save(self, *args, **kwargs):
        creating = self.pk is None

        super().save(*args, **kwargs)

        if creating:
            self.order_number = f"KM{1000 + self.pk}"

            Order.objects.filter(pk=self.pk).update(
                order_number=self.order_number
            )

    def mark_paid(self, payment_id=""):
        if self.paid:
            return False

        self.paid = True
        self.razorpay_payment_id = payment_id

        self.save(
            update_fields=["paid", "razorpay_payment_id"]
        )

        return True

    def cancel(self):
        if self.status == "cancelled":
            return

        for item in self.items.all():
            if item.variant_id:
                ProductVariant.objects.filter(
                    pk=item.variant_id
                ).update(
                    stock=F("stock") + item.quantity
                )

            elif item.product_id:
                Product.objects.filter(
                    pk=item.product_id
                ).update(
                    stock=F("stock") + item.quantity
                )

        self.status = "cancelled"
        self.save(update_fields=["status"])


# --------------------------------------------------
# ORDER ITEM MODEL
# --------------------------------------------------

class OrderItem(models.Model):

    order = models.ForeignKey(
        Order,
        related_name="items",
        on_delete=models.CASCADE
    )

    product = models.ForeignKey(
        Product,
        null=True,
        blank=True,
        on_delete=models.SET_NULL
    )

    variant = models.ForeignKey(
        ProductVariant,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="order_items"
    )

    name = models.CharField(max_length=120)

    variant_size = models.CharField(
        max_length=30,
        blank=True
    )

    variant_colour = models.CharField(
        max_length=40,
        blank=True
    )

    price = models.DecimalField(
        max_digits=8,
        decimal_places=2
    )

    quantity = models.PositiveIntegerField()

    def line_total(self):
        return self.price * self.quantity

    def __str__(self):
        return f"{self.name} x {self.quantity}"


# --------------------------------------------------
# ORDER TRACKING MODEL
# --------------------------------------------------

class OrderTracking(models.Model):

    STATUS_CHOICES = [
        ("order_placed", "Order Placed"),
        ("confirmed", "Order Confirmed"),
        ("packed", "Packed"),
        ("shipped", "Shipped"),
        ("at_hub", "Received at Hub"),
        ("out_for_delivery", "Out for Delivery"),
        ("delivered", "Delivered"),
        ("cancelled", "Cancelled"),
    ]

    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="tracking_updates"
    )

    status = models.CharField(
        max_length=25,
        choices=STATUS_CHOICES
    )

    message = models.TextField(blank=True)

    location = models.CharField(
        max_length=150,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        verbose_name = "Order Tracking"
        verbose_name_plural = "Order Tracking History"

    def __str__(self):
        return (
            f"{self.order.order_number} - "
            f"{self.get_status_display()}"
        )


# --------------------------------------------------
# STOCK MOVEMENT MODEL
# --------------------------------------------------

class StockMovement(models.Model):

    REASON_CHOICES = [
        ("new_order", "New Order"),
        ("cancellation", "Order Cancellation"),
        ("manual_restock", "Manual Restock"),
        ("manual_adjustment", "Manual Adjustment"),
    ]

    product = models.ForeignKey(
        Product,
        on_delete=models.SET_NULL,
        null=True,
        related_name="stock_movements"
    )

    variant = models.ForeignKey(
        ProductVariant,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="stock_movements"
    )

    product_name = models.CharField(max_length=120)

    variant_label = models.CharField(
        max_length=80,
        blank=True
    )

    previous_stock = models.PositiveIntegerField()
    new_stock = models.PositiveIntegerField()
    quantity_changed = models.IntegerField()

    reason = models.CharField(
        max_length=30,
        choices=REASON_CHOICES
    )

    order = models.ForeignKey(
        Order,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="stock_movements"
    )

    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Stock Movement"
        verbose_name_plural = "Stock Movement History"

    def __str__(self):
        return (
            f"{self.product_name} "
            f"({self.quantity_changed:+})"
        )


# --------------------------------------------------
# CUSTOMER PROFILE MODEL
# --------------------------------------------------

class CustomerProfile(models.Model):

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="customer_profile"
    )

    phone = models.CharField(max_length=15)

    def __str__(self):
        return self.user.username


# --------------------------------------------------
# CUSTOMER SAVED DELIVERY ADDRESSES
# --------------------------------------------------

class DeliveryAddress(models.Model):

    ADDRESS_TYPES = [
        ("home", "Home"),
        ("work", "Work"),
        ("other", "Other"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="delivery_addresses"
    )

    address_type = models.CharField(
        max_length=10,
        choices=ADDRESS_TYPES,
        default="home"
    )

    full_name = models.CharField(max_length=100)
    phone = models.CharField(max_length=15)

    address_line = models.TextField(
        verbose_name="House / Flat / Building / Street"
    )

    landmark = models.CharField(
        max_length=150,
        blank=True
    )

    area = models.CharField(max_length=120)
    city = models.CharField(max_length=60)
    state = models.CharField(max_length=60)

    pincode = models.CharField(
        max_length=6,
        db_index=True
    )

    country = models.CharField(
        max_length=60,
        default="India"
    )

    latitude = models.DecimalField(
        max_digits=10,
        decimal_places=7,
        null=True,
        blank=True
    )

    longitude = models.DecimalField(
        max_digits=10,
        decimal_places=7,
        null=True,
        blank=True
    )

    is_default = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_default", "-created_at"]
        verbose_name = "Customer Delivery Address"
        verbose_name_plural = "Customer Delivery Addresses"

    def __str__(self):
        return (
            f"{self.full_name} - "
            f"{self.area}, {self.pincode}"
        )


# --------------------------------------------------
# CUSTOMER PRODUCT REVIEWS
# --------------------------------------------------

class ProductReview(models.Model):

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="product_reviews"
    )

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="reviews"
    )

    order = models.ForeignKey(
        Order,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="product_reviews"
    )

    rating = models.PositiveSmallIntegerField(
        choices=[
            (1, "1 Star"),
            (2, "2 Stars"),
            (3, "3 Stars"),
            (4, "4 Stars"),
            (5, "5 Stars"),
        ]
    )

    comment = models.TextField(
        blank=True,
        help_text="Optional written feedback"
    )

    photo = models.ImageField(
        upload_to="reviews/",
        blank=True,
        null=True,
        help_text="Optional customer review photo"
    )

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

        constraints = [
            models.UniqueConstraint(
                fields=["user", "product"],
                name="unique_customer_product_review"
            ),
            models.CheckConstraint(
                condition=models.Q(
                    rating__gte=1,
                    rating__lte=5
                ),
                name="product_review_rating_1_to_5"
            ),
        ]

        verbose_name = "Product Review"
        verbose_name_plural = "Product Reviews"

    def __str__(self):
        return (
            f"{self.product.name} - "
            f"{self.user.username} - "
            f"{self.rating}/5"
        )
