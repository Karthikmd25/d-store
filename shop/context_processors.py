from .cart import Cart


def cart(request):
    """Makes {{ cart_count }} available in every template."""
    return {"cart_count": Cart(request).count()}