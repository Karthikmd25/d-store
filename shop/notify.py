
import json
import urllib.request
import urllib.error
import ssl
import certifi

from django.conf import settings


# ==================================================
# D STORE LOW STOCK SETTINGS
# ==================================================

LOW_STOCK_LIMIT = 10


# ==================================================
# SEND TELEGRAM MESSAGE
# ==================================================

def post_message(message):

    bot_token = settings.TELEGRAM_BOT_TOKEN
    chat_id = settings.TELEGRAM_CHAT_ID

    if not bot_token or not chat_id:
        return False, "Telegram bot token or chat ID is missing."

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"

    payload = {
        "chat_id": chat_id,
        "text": message,
        "disable_web_page_preview": True,
    }

    data = json.dumps(payload).encode("utf-8")

    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        ssl_context = ssl.create_default_context(
            cafile=certifi.where()
        )

        with urllib.request.urlopen(
            request,
            context=ssl_context,
            timeout=15
        ) as response:
            result = json.loads(response.read().decode("utf-8"))

        if result.get("ok"):
            return True, "Message sent successfully."

        return False, result.get("description", "Telegram API error.")

    except Exception as exc:
        return False, f"Telegram connection failed: {exc}"


# ==================================================
# GET ORDER PRODUCTS AND ADDRESS
# ==================================================

def get_order_details(order):

    product_lines = []

    for item in order.items.all():

        product_lines.append(
            f"• {item.name} x {item.quantity}\n"
            f"  Price: ₹{item.price} each | "
            f"Subtotal: ₹{item.line_total()}"
        )

    products = (
        "\n".join(product_lines)
        if product_lines
        else "No products found."
    )

    address = (
        f"{order.address}\n"
        f"{order.city}, {order.state} - {order.pincode}"
    )

    return products, address


# ==================================================
# NEW ORDER NOTIFICATION
# ==================================================

def new_order(order):

    products, address = get_order_details(order)

    message = (
        "🛒 D STORE - NEW ORDER!\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"📦 Order: {order.order_number}\n"
        f"👤 Customer: {order.name}\n"
        f"📞 Phone: {order.phone}\n\n"
        "🛍️ PRODUCTS:\n"
        f"{products}\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"💰 TOTAL: ₹{order.total}\n"
        f"💳 Payment: {order.get_payment_method_display()}\n"
        f"📌 Payment Status: {'PAID' if order.paid else 'PENDING'}\n"
        f"📋 Order Status: {order.get_status_display()}\n\n"
        "🚚 DELIVERY ADDRESS:\n"
        f"{address}\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "D STORE\n"
        "SHOP SMART. SHOP EASY."
    )

    return post_message(message)


# ==================================================
# PAYMENT SUCCESS NOTIFICATION
# ==================================================

def paid_order(order):

    products, address = get_order_details(order)

    message = (
        "✅ D STORE - PAYMENT RECEIVED!\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"📦 Order: {order.order_number}\n"
        f"👤 Customer: {order.name}\n"
        f"📞 Phone: {order.phone}\n\n"
        "🛍️ PRODUCTS:\n"
        f"{products}\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"💰 AMOUNT PAID: ₹{order.total}\n"
        f"💳 Payment: {order.get_payment_method_display()}\n"
        "✅ Payment Status: PAID\n\n"
        "🚚 DELIVERY ADDRESS:\n"
        f"{address}\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "D STORE\n"
        "SHOP SMART. SHOP EASY."
    )

    return post_message(message)


# ==================================================
# ORDER STATUS CHANGE NOTIFICATION
# ==================================================

def order_status_changed(order, old_status, new_status):

    status_messages = {
        "confirmed": "✅ ORDER CONFIRMED",
        "shipped": "🚚 ORDER SHIPPED",
        "delivered": "📦 ORDER DELIVERED",
        "cancelled": "❌ ORDER CANCELLED",
    }

    heading = status_messages.get(new_status)

    if not heading or old_status == new_status:
        return False, "No notification required."

    products, address = get_order_details(order)

    message = (
        f"D STORE - {heading}\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"📦 Order: {order.order_number}\n"
        f"👤 Customer: {order.name}\n"
        f"📞 Phone: {order.phone}\n\n"
        f"🛍️ PRODUCTS:\n{products}\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"💰 Total: ₹{order.total}\n"
        f"💳 Payment: {order.get_payment_method_display()}\n"
        f"📌 Payment Status: {'PAID' if order.paid else 'PENDING'}\n\n"
        f"🚚 DELIVERY ADDRESS:\n{address}\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "D STORE\n"
        "SHOP SMART. SHOP EASY."
    )

    return post_message(message)


# ==================================================
# LOW STOCK / OUT OF STOCK NOTIFICATION
# ==================================================

def stock_alert(product, previous_stock, current_stock):

    product_name = product.name

    if previous_stock > 0 and current_stock == 0:

        message = (
            "🚨 D STORE - OUT OF STOCK ALERT!\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            f"📦 Product: {product_name}\n"
            f"📉 Previous Stock: {previous_stock}\n"
            "❌ Available Stock: 0\n\n"
            "This product is now OUT OF STOCK.\n"
            "Please restock immediately.\n\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "D STORE\n"
            "SHOP SMART. SHOP EASY."
        )

        return post_message(message)

    elif (
        previous_stock > LOW_STOCK_LIMIT
        and 0 < current_stock <= LOW_STOCK_LIMIT
    ):

        message = (
            "⚠️ D STORE - LOW STOCK ALERT!\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            f"📦 Product: {product_name}\n"
            f"📉 Previous Stock: {previous_stock}\n"
            f"⚠️ Available Stock: {current_stock}\n\n"
            f"Please restock this product. "
            f"Low-stock limit: {LOW_STOCK_LIMIT} units.\n\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "D STORE\n"
            "SHOP SMART. SHOP EASY."
        )

        return post_message(message)

    return False, "No stock notification required."


# ==================================================
# PRODUCT RESTOCK NOTIFICATION
# ==================================================

def restock_alert(product, previous_stock, current_stock):

    if current_stock <= previous_stock:
        return False, "No restock notification required."

    message = (
        "✅ D STORE - PRODUCT RESTOCKED!\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"📦 Product: {product.name}\n"
        f"📉 Previous Stock: {previous_stock}\n"
        f"📈 Updated Stock: {current_stock}\n"
        f"➕ Stock Added: {current_stock - previous_stock}\n\n"
        "Product stock has been increased successfully.\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "D STORE\n"
        "SHOP SMART. SHOP EASY."
    )

    return post_message(message)


# ==================================================
# NEW PRODUCT NOTIFICATION
# ==================================================

def new_product_alert(product):

    category_name = (
        product.category.name
        if product.category_id
        else "Uncategorized"
    )

    message = (
        "🆕 D STORE - NEW PRODUCT ADDED!\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"📦 Product: {product.name}\n"
        f"🏷️ Category: {category_name}\n"
        f"💰 Base Price: ₹{product.price}\n"
        f"📦 Main Stock: {product.stock}\n"
        f"📌 Status: {'Active' if product.is_active else 'Inactive'}\n\n"
        "Product has been added successfully to the shop.\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "D STORE\n"
        "SHOP SMART. SHOP EASY."
    )

    return post_message(message)


# ==================================================
# PRODUCT VARIANT STOCK NOTIFICATION
# ==================================================

def variant_restock_alert(
    product,
    variant,
    previous_stock,
    current_stock,
):

    if current_stock <= previous_stock:
        return False, "No stock increase notification required."

    message = (
        "✅ D STORE - VARIANT STOCK UPDATED!\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"📦 Product: {product.name}\n"
        f"📏 Size: {variant.size or 'N/A'}\n"
        f"🎨 Colour: {variant.colour or 'N/A'}\n"
        f"💰 Variant Price: ₹{variant.price}\n\n"
        f"📉 Previous Stock: {previous_stock}\n"
        f"📈 Updated Stock: {current_stock}\n"
        f"➕ Stock Added: {current_stock - previous_stock}\n\n"
        "Variant stock has been updated successfully.\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "D STORE\n"
        "SHOP SMART. SHOP EASY."
    )

    return post_message(message)
