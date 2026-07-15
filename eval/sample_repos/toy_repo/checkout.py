"""Checkout flow — depends on Cart.apply_discount's exact signature/behavior."""
from cart import Cart


def checkout_total(cart: Cart, discount_percent: float = 0) -> float:
    if discount_percent:
        return cart.apply_discount(discount_percent)
    return cart.subtotal()


def format_receipt(cart: Cart, discount_percent: float = 0) -> str:
    total = checkout_total(cart, discount_percent)
    lines = [f"{item['name']} x{item['quantity']}: ${item['price'] * item['quantity']:.2f}" for item in cart.items]
    lines.append(f"Total: ${total:.2f}")
    return "\n".join(lines)
