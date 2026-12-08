
from .models import Product, ProductVariant


class Cart:
    """
    Shopping cart stored in the visitor's session.

    Supports:
    - Existing cart entries: product_id
    - Standard products: product_id
    - Variant products: product_id:v:variant_id
    """

    def __init__(self, request):
        self.session = request.session

        raw = self.session.get("cart", {})

        self.data = {
            str(key): int(value)
            for key, value in raw.items()
            if str(value).isdigit() and int(value) > 0
        }

    def save(self):
        self.session["cart"] = self.data
        self.session.modified = True

    @staticmethod
    def make_key(product, variant=None):
        if variant:
            return f"{product.id}:v:{variant.id}"

        return str(product.id)

    def add(self, product, qty=1, variant=None):
        """Add a product or specific variant to the cart."""

        if variant:
            if variant.product_id != product.id or not variant.is_active:
                raise ValueError("Invalid product variant.")

            available_stock = variant.stock
        else:
            if product.has_active_variants:
                raise ValueError("Please select the required product options.")

            available_stock = product.stock

        key = self.make_key(product, variant)

        wanted = self.data.get(key, 0) + qty
        final = max(0, min(wanted, available_stock))

        if final > 0:
            self.data[key] = final
        else:
            self.data.pop(key, None)

        self.save()

        return final, wanted > available_stock

    def set_qty(self, product, qty, variant=None, cart_key=None):
        """Update the quantity of a product or variant."""

        key = cart_key or self.make_key(product, variant)

        if qty < 1:
            self.remove(product.id, variant=variant, cart_key=key)
            return 0, False

        if variant:
            if variant.product_id != product.id or not variant.is_active:
                raise ValueError("Invalid product variant.")

            available_stock = variant.stock
        else:
            available_stock = product.stock

        final = min(qty, available_stock)

        if final > 0:
            self.data[key] = final
        else:
            self.data.pop(key, None)

        self.save()

        return final, qty > available_stock

    def remove(self, product_id, variant=None, cart_key=None):
        """Remove one product or variant from the cart."""

        if cart_key:
            self.data.pop(str(cart_key), None)
        elif variant:
            self.data.pop(
                f"{product_id}:v:{variant.id}",
                None
            )
        else:
            self.data.pop(str(product_id), None)

        self.save()

    @staticmethod
    def parse_key(key):
        """Return (product_id, variant_id) from a cart key."""

        parts = str(key).split(":v:")

        try:
            product_id = int(parts[0])
        except (TypeError, ValueError):
            return None, None

        if len(parts) == 2:
            try:
                return product_id, int(parts[1])
            except ValueError:
                return None, None

        return product_id, None

    def items(self):
        if not self.data:
            return []

        parsed = {
            key: self.parse_key(key)
            for key in self.data
        }

        product_ids = {
            product_id
            for product_id, variant_id in parsed.values()
            if product_id is not None
        }

        products = Product.objects.filter(
            id__in=product_ids,
            is_active=True
        ).select_related("category")

        product_map = {
            product.id: product
            for product in products
        }

        variant_ids = {
            variant_id
            for product_id, variant_id in parsed.values()
            if variant_id is not None
        }

        variants = ProductVariant.objects.filter(
            id__in=variant_ids,
            is_active=True
        ).select_related("product")

        variant_map = {
            variant.id: variant
            for variant in variants
        }

        out = []

        for key, saved_qty in self.data.items():

            product_id, variant_id = parsed[key]

            product = product_map.get(product_id)

            if product is None:
                continue

            variant = None

            if variant_id is not None:
                variant = variant_map.get(variant_id)

                if variant is None or variant.product_id != product.id:
                    continue

                available_stock = variant.stock
                unit_price = variant.price

            else:
                # Do not silently purchase a variant product
                # without the customer's selected options.
                if product.has_active_variants:
                    available_stock = 0
                else:
                    available_stock = product.stock

                unit_price = product.price

            qty = min(saved_qty, available_stock)

            if qty < 1:
                continue

            out.append({
                "product": product,
                "variant": variant,
                "variant_size": variant.size if variant else "",
                "variant_colour": variant.colour if variant else "",
                "unit_price": unit_price,
                "qty": qty,
                "total": unit_price * qty,
                "available_stock": available_stock,
                "cart_key": key,
                "at_max": qty >= available_stock,
                "reduced": saved_qty > available_stock,
                "requires_variant": (
                    variant is None and product.has_active_variants
                ),
            })

        return out

    def count(self):
        return sum(item["qty"] for item in self.items())

    def clear(self):
        self.data = {}
        self.save()
