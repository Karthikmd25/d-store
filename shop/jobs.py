
from datetime import timedelta

from django.db.models import Sum
from django.utils import timezone

from .models import Product, StockMovement, Order, OrderItem
from .notify import post_message


# ==================================================
# DAILY STOCK AND BUSINESS SUMMARY
# ==================================================

def daily_stock_summary():

    today = timezone.localdate()

    # Daily sales summary
    orders_today = Order.objects.filter(created__date=today)

    total_orders = orders_today.count()

    paid_orders = orders_today.filter(paid=True)
    pending_orders = orders_today.filter(paid=False)
    cancelled_orders = orders_today.filter(status="cancelled")

    total_revenue = paid_orders.exclude(
        status="cancelled"
    ).aggregate(
        total=Sum("total")
    )["total"] or 0

    # Stock summary
    total_products = Product.objects.count()

    total_stock = Product.objects.aggregate(
        total=Sum("stock")
    )["total"] or 0

    low_stock = Product.objects.filter(stock__range=(1, 10))
    out_of_stock = Product.objects.filter(stock=0)

    # Stock movements today
    restocked = StockMovement.objects.filter(
        reason="manual_restock",
        created_at__date=today
    )

    sold = StockMovement.objects.filter(
        reason="new_order",
        created_at__date=today,
        quantity_changed__lt=0
    )

    restocked_units = restocked.aggregate(
        total=Sum("quantity_changed")
    )["total"] or 0

    sold_units = sold.aggregate(
        total=Sum("quantity_changed")
    )["total"] or 0

    # Telegram daily report
    message = (
        "📊 D STORE - DAILY BUSINESS SUMMARY!\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"📅 Date: {today}\n\n"

        "📦 STOCK SUMMARY\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"Total Products: {total_products}\n"
        f"Total Stock: {total_stock} units\n"
        f"⚠️ Low Stock Products: {low_stock.count()}\n"
        f"🚨 Out of Stock Products: {out_of_stock.count()}\n"
        f"📥 Restocked Today: +{restocked_units} units\n"
        f"📤 Sold Today: {abs(sold_units)} units\n\n"

        "💰 DAILY SALES SUMMARY\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🛒 Total Orders: {total_orders}\n"
        f"✅ Paid Orders: {paid_orders.count()}\n"
        f"⏳ Pending Payments: {pending_orders.count()}\n"
        f"❌ Cancelled Orders: {cancelled_orders.count()}\n"
        f"💵 Total Revenue: ₹{total_revenue}\n\n"

        "━━━━━━━━━━━━━━━━━━\n"
        "D STORE\n"
        "SHOP SMART. SHOP EASY."
    )

    return post_message(message)


# ==================================================
# MONTHLY BUSINESS SUMMARY
# ==================================================

def monthly_business_summary():

    today = timezone.localdate()

    # Calculate the previous completed month
    first_day_this_month = today.replace(day=1)

    last_day_previous_month = (
        first_day_this_month - timedelta(days=1)
    )

    first_day_previous_month = last_day_previous_month.replace(day=1)

    orders = Order.objects.filter(
        created__date__gte=first_day_previous_month,
        created__date__lte=last_day_previous_month
    )

    total_orders = orders.count()

    paid_orders = orders.filter(
        paid=True
    ).exclude(status="cancelled")

    pending_orders = orders.filter(
        paid=False
    ).exclude(status="cancelled")

    cancelled_orders = orders.filter(status="cancelled")

    revenue = paid_orders.aggregate(
        total=Sum("total")
    )["total"] or 0

    total_units_sold = OrderItem.objects.filter(
        order__in=orders
    ).aggregate(
        total=Sum("quantity")
    )["total"] or 0

    best_sellers = (
        OrderItem.objects.filter(order__in=orders)
        .values("name")
        .annotate(units=Sum("quantity"))
        .order_by("-units")[:5]
    )

    best_seller_text = ""

    for item in best_sellers:
        best_seller_text += (
            f"• {item['name']} - {item['units']} units\n"
        )

    if not best_seller_text:
        best_seller_text = "No products sold this month.\n"

    # Telegram monthly report
    message = (
        "📊 D STORE - MONTHLY BUSINESS REPORT!\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"📅 Month: {first_day_previous_month.strftime('%B %Y')}\n\n"
        f"🛒 Total Orders: {total_orders}\n"
        f"✅ Paid Orders: {paid_orders.count()}\n"
        f"⏳ Pending Payments: {pending_orders.count()}\n"
        f"❌ Cancelled Orders: {cancelled_orders.count()}\n\n"
        f"💰 Monthly Revenue: ₹{revenue}\n"
        f"📦 Total Products Sold: {total_units_sold} units\n\n"
        "🏆 TOP 5 BEST-SELLING PRODUCTS\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"{best_seller_text}\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "D STORE\n"
        "SHOP SMART. SHOP EASY."
    )

    return post_message(message)
