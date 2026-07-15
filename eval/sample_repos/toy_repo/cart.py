"""Shopping cart pricing logic."""


class Cart:
    def __init__(self):
        self.items = []

    def add_item(self, name: str, price: float, quantity: int = 1):
        self.items.append({"name": name, "price": price, "quantity": quantity})

    def subtotal(self) -> float:
        return sum(item["price"] * item["quantity"] for item in self.items)

    def apply_discount(self, discount_rate: float) -> float:
        """Applies a discount to the subtotal. discount_rate is 0-1 (e.g. 0.2 = 20% off)."""
        total = self.subtotal()
        return total - (total * discount_rate / 100)
