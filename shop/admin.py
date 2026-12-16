
from threading import Thread
import logging

from django.contrib import admin, messages
from django.db import transaction
from django.db.models import Count, Sum
from django.utils import timezone
from django.utils.html import format_html

from . import notify
from .models import (
    Category,
    Product,
    ProductImage,
    ProductVariant,
    Order,
    OrderItem,
    StockMovement,
    OrderTracking,
    CustomerProfile,
    ProductReview,
)

logger = logging.getLogger(__name__)


# --------------------------------------------------
# TELEGRAM NOTIFICATION HELPER
# --------------------------------------------------

def send_telegram_notification(notification_function, *args):
    """
    Run Telegram notifications in a background thread.
    Log errors without interrupting the admin save process.
    """
    try:
        result = notification_function(*args)

        if isinstance(result, tuple) and len(result) >= 2:
            success, detail = result[0], result[1]
        else:
            success = bool(result)
            detail = result

        if not success:
            logger.error(
                "Telegram notification failed: %s",
                detail,
            )

    except Exception:
        logger.exception("Telegram notification error")


def queue_telegram_notification(notification_function, *args):
    """
    Send a notification only after the database transaction commits.
    """
    transaction.on_commit(
        lambda: Thread(
            target=send_telegram_notification,
            args=(notification_function, *args),
            daemon=True,
        ).start()
    )


# --------------------------------------------------
# ADMIN SITE SETTINGS
# --------------------------------------------------

admin.site.site_header = "D Store Admin"
admin.site.site_title = "D Store"
admin.site.index_title = "Manage D Store"


# --------------------------------------------------
# PRODUCT STOCK FILTER
# --------------------------------------------------

class StockFilter(admin.SimpleListFilter):
    title = "stock level"
    parameter_name = "stock"

    def lookups(self, request, model_admin):
        return [
            ("out", "Out of stock"),
            ("low", "Low (1 to 5 left)"),
        ]

    def queryset(self, request, queryset):
        if self.value() == "out":
            return queryset.filter(stock=0)

        if self.value() == "low":
            return queryset.filter(stock__range=(1, 5))

        return queryset


# --------------------------------------------------
# CATEGORY ADMIN
# --------------------------------------------------

@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):

    list_display = (
        "icon",
        "name",
        "slug",
        "product_count",
    )

    list_display_links = ("icon", "name")
    prepopulated_fields = {"slug": ("name",)}

    @admin.display(description="Products")
    def product_count(self, obj):
        return obj.products.count()


# --------------------------------------------------
# PRODUCT IMAGE INLINE
# --------------------------------------------------

class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 1

    fields = (
        "image",
        "alt_text",
        "sort_order",
        "is_active",
    )


# --------------------------------------------------
# PRODUCT VARIANT INLINE
# --------------------------------------------------

class ProductVariantInline(admin.TabularInline):
    model = ProductVariant
    extra = 1

    fields = (
        "size",
        "colour",
        "image",
        "sku",
        "price",
        "stock",
        "is_active",
    )


# --------------------------------------------------
# PRODUCT ADMIN
# --------------------------------------------------

@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):

    list_display = (
        "thumb",
        "name",
        "category",
        "price",
        "display_price_column",
        "stock",
        "available_stock_column",
        "is_active",
    )

    list_display_links = ("thumb", "name")
    list_editable = ("price", "is_active")

    list_filter = (
        "category",
        "is_active",
        StockFilter,
    )

    search_fields = (
        "name",
        "description",
    )

    prepopulated_fields = {
        "slug": ("name",),
    }

    list_per_page = 25

    actions = [
        "make_active",
        "make_inactive",
    ]

    inlines = [
        ProductImageInline,
        ProductVariantInline,
    ]

    change_list_template = "admin/shop/product/change_list.html"

    def changelist_view(self, request, extra_context=None):

        low_stock_products = Product.objects.filter(
            stock__range=(1, 5)
        ).order_by("stock", "name")

        out_of_stock_products = Product.objects.filter(
            stock=0
        ).order_by("name")

        if extra_context is None:
            extra_context = {}

        extra_context.update({
            "low_stock_products": low_stock_products,
            "out_of_stock_products": out_of_stock_products,
            "low_stock_count": low_stock_products.count(),
            "out_of_stock_count": out_of_stock_products.count(),
        })

        return super().changelist_view(
            request,
            extra_context=extra_context,
        )

    @admin.display(description="Photo")
    def thumb(self, obj):

        if obj.image:
            return format_html(
                '<img src="{}" style="height:44px;width:44px;'
                'object-fit:cover;border-radius:6px">',
                obj.image.url,
            )

        return "—"

    @admin.display(description="Display Price")
    def display_price_column(self, obj):
        return obj.display_price

    @admin.display(description="Available Stock")
    def available_stock_column(self, obj):
        return obj.available_stock

    # --------------------------------------------------
    # SAVE PRODUCT
    # NEW PRODUCT + MAIN PRODUCT STOCK NOTIFICATIONS
    # --------------------------------------------------

    def save_model(self, request, obj, form, change):

        is_new = not change
        previous_stock = None

        if change:
            previous_stock = (
                Product.objects
                .filter(pk=obj.pk)
                .values_list("stock", flat=True)
                .first()
            )

        super().save_model(
            request,
            obj,
            form,
            change,
        )

        current_stock = obj.stock

        # New product
        if is_new:

            # Record initial stock in stock history
            if current_stock > 0:
                StockMovement.objects.create(
                    product=obj,
                    product_name=obj.name,
                    previous_stock=0,
                    new_stock=current_stock,
                    quantity_changed=current_stock,
                    reason="manual_restock",
                    changed_by=request.user,
                )

            # Send new product notification
            queue_telegram_notification(
                notify.new_product_alert,
                obj,
            )

            return

        if previous_stock is None:
            return

        # Existing product stock changed
        if current_stock != previous_stock:

            quantity_changed = current_stock - previous_stock

            reason = (
                "manual_restock"
                if quantity_changed > 0
                else "manual_adjustment"
            )

            StockMovement.objects.create(
                product=obj,
                product_name=obj.name,
                previous_stock=previous_stock,
                new_stock=current_stock,
                quantity_changed=quantity_changed,
                reason=reason,
                changed_by=request.user,
            )

            # Notify only when stock increases
            if current_stock > previous_stock:

                queue_telegram_notification(
                    notify.restock_alert,
                    obj,
                    previous_stock,
                    current_stock,
                )

    # --------------------------------------------------
    # SAVE INLINE FORMS
    # TRACK VARIANT STOCK CHANGES
    # --------------------------------------------------

    def save_formset(self, request, form, formset, change):

        # Keep normal behavior for product images
        if formset.model is not ProductVariant:
            return super().save_formset(
                request,
                form,
                formset,
                change,
            )

        # Get changed and newly added variants
        instances = formset.save(commit=False)

        # Delete removed variants
        for deleted_object in formset.deleted_objects:
            deleted_object.delete()

        # Save variants and track stock changes
        for variant in instances:

            previous_stock = None

            if variant.pk:
                previous_stock = (
                    ProductVariant.objects
                    .filter(pk=variant.pk)
                    .values_list("stock", flat=True)
                    .first()
                )

            # Save the variant
            variant.save()

            # A newly created variant starts from zero stock
            if previous_stock is None:
                previous_stock = 0

            current_stock = variant.stock

            if current_stock == previous_stock:
                continue

            quantity_changed = current_stock - previous_stock

            reason = (
                "manual_restock"
                if quantity_changed > 0
                else "manual_adjustment"
            )

            # Record variant stock history
            StockMovement.objects.create(
                product=form.instance,
                product_name=form.instance.name,
                variant=variant,
                variant_label=variant.display_name,
                previous_stock=previous_stock,
                new_stock=current_stock,
                quantity_changed=quantity_changed,
                reason=reason,
                changed_by=request.user,
            )

            # Notify only when variant stock increases
            if current_stock > previous_stock:

                queue_telegram_notification(
                    notify.variant_restock_alert,
                    form.instance,
                    variant,
                    previous_stock,
                    current_stock,
                )

        formset.save_m2m()

    # --------------------------------------------------
    # PRODUCT ACTIONS
    # --------------------------------------------------

    @admin.action(description="Show selected products on the shop")
    def make_active(self, request, queryset):
        queryset.update(is_active=True)

    @admin.action(description="Hide selected products from the shop")
    def make_inactive(self, request, queryset):
        queryset.update(is_active=False)


# --------------------------------------------------
# STOCK MOVEMENT HISTORY ADMIN
# --------------------------------------------------

@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):

    change_list_template = (
        "admin/shop/stockmovement/change_list.html"
    )

    list_display = (
        "product_name",
        "variant_label",
        "previous_stock",
        "new_stock",
        "quantity_changed",
        "reason",
        "order",
        "changed_by",
        "created_at",
    )

    list_filter = (
        "product",
        "reason",
        "created_at",
    )

    search_fields = (
        "product_name",
        "variant_label",
        "order__order_number",
    )

    readonly_fields = (
        "product",
        "product_name",
        "variant",
        "variant_label",
        "previous_stock",
        "new_stock",
        "quantity_changed",
        "reason",
        "order",
        "changed_by",
        "created_at",
    )

    ordering = ("-created_at",)

    def changelist_view(self, request, extra_context=None):

        today = timezone.localdate()

        today_movements = StockMovement.objects.filter(
            created_at__date=today
        )

        selected_product = request.GET.get(
            "product__id__exact"
        )

        product_summary = None

        if selected_product:

            product = Product.objects.filter(
                pk=selected_product
            ).first()

            if product:

                movements = StockMovement.objects.filter(
                    product=product
                )

                product_summary = {
                    "name": product.name,
                    "current_stock": product.available_stock,

                    "total_sold": abs(
                        movements.filter(
                            reason="new_order"
                        ).aggregate(
                            total=Sum("quantity_changed")
                        )["total"] or 0
                    ),

                    "total_returned": (
                        movements.filter(
                            reason="cancellation"
                        ).aggregate(
                            total=Sum("quantity_changed")
                        )["total"] or 0
                    ),

                    "total_added": (
                        movements.filter(
                            reason="manual_restock"
                        ).aggregate(
                            total=Sum("quantity_changed")
                        )["total"] or 0
                    ),
                }

        manual_added = (
            today_movements
            .filter(reason="manual_restock")
            .aggregate(
                total=Sum("quantity_changed")
            )["total"] or 0
        )

        deducted = (
            today_movements
            .filter(
                reason__in=[
                    "new_order",
                    "manual_adjustment",
                ],
                quantity_changed__lt=0,
            )
            .aggregate(
                total=Sum("quantity_changed")
            )["total"] or 0
        )

        cancellation_returned = (
            today_movements
            .filter(reason="cancellation")
            .aggregate(
                total=Sum("quantity_changed")
            )["total"] or 0
        )

        if extra_context is None:
            extra_context = {}

        extra_context.update({
            "stock_manual_added": manual_added,
            "stock_deducted": abs(deducted),
            "stock_cancellation_returned": cancellation_returned,
            "stock_movement_count": today_movements.count(),
            "stock_dashboard_date": today,
            "stock_product_summary": product_summary,
        })

        return super().changelist_view(
            request,
            extra_context=extra_context,
        )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# --------------------------------------------------
# ORDER ITEMS INLINE
# --------------------------------------------------

class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    can_delete = False

    readonly_fields = (
        "product",
        "variant",
        "variant_size",
        "variant_colour",
        "name",
        "price",
        "quantity",
    )

    def has_add_permission(self, request, obj=None):
        return False


# --------------------------------------------------
# RESTORE STOCK AND RECORD CANCELLATION
# --------------------------------------------------

def restore_stock(order, changed_by=None):
    """
    Restore the exact product variant stock when a variant
    was ordered. Otherwise restore the main product stock.
    """

    for item in order.items.all():

        if not item.product_id:
            continue

        product = (
            Product.objects
            .select_for_update()
            .filter(pk=item.product_id)
            .first()
        )

        if product is None:
            continue

        if item.variant_id:

            variant = (
                ProductVariant.objects
                .select_for_update()
                .filter(pk=item.variant_id)
                .first()
            )

            if variant is None:
                continue

            previous_stock = variant.stock
            variant.stock += item.quantity

            variant.save(
                update_fields=["stock"]
            )

            StockMovement.objects.create(
                product=product,
                product_name=product.name,
                variant=variant,
                variant_label=variant.display_name,
                previous_stock=previous_stock,
                new_stock=variant.stock,
                quantity_changed=item.quantity,
                reason="cancellation",
                order=order,
                changed_by=changed_by,
            )

        else:

            previous_stock = product.stock
            product.stock += item.quantity

            product.save(
                update_fields=["stock"]
            )

            StockMovement.objects.create(
                product=product,
                product_name=product.name,
                previous_stock=previous_stock,
                new_stock=product.stock,
                quantity_changed=item.quantity,
                reason="cancellation",
                order=order,
                changed_by=changed_by,
            )


# --------------------------------------------------
# ORDER TRACKING INLINE
# --------------------------------------------------

class OrderTrackingInline(admin.TabularInline):
    model = OrderTracking
    extra = 1
    can_delete = False

    readonly_fields = ("created_at",)

    fields = (
        "status",
        "message",
        "location",
        "created_at",
    )

    ordering = ("created_at",)


# --------------------------------------------------
# ORDER ADMIN
# --------------------------------------------------

@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):

    list_display = (
        "order_number",
        "name",
        "phone",
        "items_summary",
        "total",
        "pay",
        "paid",
        "status",
        "created",
    )

    list_editable = (
        "paid",
        "status",
    )

    list_filter = (
        "status",
        "paid",
        "payment_method",
        "created",
        "items__name",
    )

    search_fields = (
        "order_number",
        "name",
        "phone",
        "items__name",
    )

    readonly_fields = (
        "order_number",
        "total",
        "created",
        "razorpay_order_id",
        "razorpay_payment_id",
    )

    inlines = [
        OrderItemInline,
        OrderTrackingInline,
    ]

    actions = [
        "mark_confirmed",
        "mark_shipped",
        "mark_delivered",
        "cancel_orders",
    ]

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .prefetch_related("items")
        )

    @admin.display(description="Items")
    def items_summary(self, obj):
        return ", ".join(
            f"{item.name} × {item.quantity}"
            for item in obj.items.all()
        )

    @admin.display(description="Pay")
    def pay(self, obj):
        return obj.payment_method

    def has_add_permission(self, request):
        return False

    # --------------------------------------------------
    # SAVE ORDER AND SEND TELEGRAM STATUS NOTIFICATION
    # --------------------------------------------------

    def save_model(self, request, obj, form, change):

        old_status = None

        if change:

            old_status = Order.objects.get(
                pk=obj.pk
            ).status

            if (
                old_status == "cancelled"
                and obj.status != "cancelled"
            ):

                obj.status = "cancelled"

                self.message_user(
                    request,
                    (
                        f"{obj.order_number} is cancelled "
                        "and cannot be reopened."
                    ),
                    messages.WARNING,
                )

            elif (
                obj.status == "cancelled"
                and old_status != "cancelled"
            ):

                restore_stock(
                    obj,
                    request.user,
                )

        super().save_model(
            request,
            obj,
            form,
            change,
        )

        if change and old_status != obj.status:

            success, result = notify.order_status_changed(
                obj,
                old_status,
                obj.status,
            )

            if not success:

                self.message_user(
                    request,
                    f"Telegram notification failed: {result}",
                    messages.WARNING,
                )

    # --------------------------------------------------
    # BULK STATUS ACTIONS
    # --------------------------------------------------

    @admin.action(description="Mark selected orders as Confirmed")
    def mark_confirmed(self, request, queryset):
        self.update_order_status(
            request,
            queryset,
            "confirmed",
        )

    @admin.action(description="Mark selected orders as Shipped")
    def mark_shipped(self, request, queryset):
        self.update_order_status(
            request,
            queryset,
            "shipped",
        )

    @admin.action(description="Mark selected orders as Delivered")
    def mark_delivered(self, request, queryset):
        self.update_order_status(
            request,
            queryset,
            "delivered",
        )

    @admin.action(
        description="Cancel selected orders (stock is added back)"
    )
    def cancel_orders(self, request, queryset):
        self.update_order_status(
            request,
            queryset,
            "cancelled",
        )

    # --------------------------------------------------
    # COMMON STATUS UPDATE FUNCTION
    # --------------------------------------------------

    def update_order_status(self, request, queryset, new_status):

        updated_count = 0
        failed_count = 0

        for order in queryset:

            old_status = order.status

            if old_status == new_status:
                continue

            if old_status == "cancelled":
                continue

            with transaction.atomic():

                if new_status == "cancelled":
                    restore_stock(
                        order,
                        request.user,
                    )

                order.status = new_status

                order.save(
                    update_fields=["status"]
                )

            success, result = notify.order_status_changed(
                order,
                old_status,
                new_status,
            )

            updated_count += 1

            if not success:
                failed_count += 1

        self.message_user(
            request,
            (
                f"{updated_count} order(s) updated. "
                f"{failed_count} Telegram notification(s) failed."
            ),
            (
                messages.SUCCESS
                if failed_count == 0
                else messages.WARNING
            ),
        )
# --------------------------------------------------
# D STORE REGISTERED CUSTOMERS
# --------------------------------------------------

@admin.register(CustomerProfile)
class CustomerProfileAdmin(admin.ModelAdmin):

    list_display = (
        "username",
        "customer_name",
        "email",
        "phone",
        "joined_date",
        "total_orders",
        "active_status",
    )

    search_fields = (
        "user__username",
        "user__first_name",
        "user__email",
        "phone",
    )

    list_filter = (
        "user__is_active",
        "user__date_joined",
    )

    ordering = ("-user__date_joined",)

    list_select_related = ("user",)

    def get_queryset(self, request):

        queryset = super().get_queryset(request)

        return queryset.annotate(
            customer_order_count=Count("user__shop_orders")
        )

    @admin.display(description="Username", ordering="user__username")
    def username(self, obj):
        return obj.user.username

    @admin.display(description="Customer Name")
    def customer_name(self, obj):
        return obj.user.first_name or "—"

    @admin.display(description="Email", ordering="user__email")
    def email(self, obj):
        return obj.user.email or "—"

    @admin.display(description="Registered Date", ordering="user__date_joined")
    def joined_date(self, obj):
        return obj.user.date_joined

    @admin.display(description="Total Orders", ordering="customer_order_count")
    def total_orders(self, obj):
        return obj.customer_order_count

    @admin.display(description="Active", boolean=True, ordering="user__is_active")
    def active_status(self, obj):
        return obj.user.is_active 

    
# --------------------------------------------------
# PRODUCT REVIEW ADMIN
# --------------------------------------------------


# --------------------------------------------------
# PRODUCT REVIEW ADMIN - READ ONLY
# --------------------------------------------------

@admin.register(ProductReview)
class ProductReviewAdmin(admin.ModelAdmin):

    list_display = (
        "product",
        "user",
        "rating_stars",
        "order",
        "created_at",
    )

    list_filter = (
        "rating",
        "created_at",
    )

    search_fields = (
        "product__name",
        "user__username",
        "user__email",
        "comment",
    )

    ordering = ("-created_at",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def rating_stars(self, obj):
      return format_html(
        '<span style="color:#f5a623;font-size:20px;">{}</span>',
        "★" * obj.rating + "☆" * (5 - obj.rating)
    )

    rating_stars.short_description = "Customer Rating"