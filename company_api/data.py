"""Deterministic seed data for the mock company API."""

import random
from datetime import date, timedelta

FIRST = ["Aarav", "Diya", "Kabir", "Meera", "Rohan", "Isha", "Vihaan", "Ananya", "Arjun", "Sara",
         "Liam", "Emma", "Noah", "Olivia", "Mia"]
LAST = ["Sharma", "Patel", "Iyer", "Gupta", "Khan", "Reddy", "Das", "Singh", "Smith", "Brown"]
CITIES = ["Bengaluru", "Mumbai", "Delhi", "Pune", "Hyderabad", "Chennai", "Kolkata", "Jamshedpur"]
PRODUCTS = [
    ("Wireless Earbuds", 59.0), ("Mechanical Keyboard", 89.0), ("Running Shoes", 120.0),
    ("Smartwatch", 199.0), ("Laptop Stand", 35.0), ("Noise Cancelling Headphones", 299.0),
    ("4K Monitor", 649.0), ("Office Chair", 420.0), ("Backpack", 45.0), ("Phone Case", 15.0),
    ("Espresso Machine", 780.0), ("Desk Lamp", 28.0),
]
CARRIERS = ["BlueDart", "Delhivery", "DHL"]
STATUSES = ["processing", "shipped", "delivered", "delivered", "delivered", "cancelled"]


def build(today: date | None = None, seed: int = 7):
    today = today or date.today()
    rng = random.Random(seed)
    customers, orders, shipments = {}, {}, {}

    for i in range(1, 31):
        cid = f"C{i:03d}"
        name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
        customers[cid] = {
            "customer_id": cid,
            "name": name,
            "email": f"{name.split()[0].lower()}.{cid.lower()}@example.com",
            "tier": rng.choice(["standard", "standard", "gold"]),
        }

    for n in range(1001, 1081):
        oid = f"ORD-{n}"
        cid = f"C{rng.randint(1, 30):03d}"
        items = []
        for name, price in rng.sample(PRODUCTS, rng.randint(1, 2)):
            items.append({"name": name, "quantity": 1, "price": price})
        status = rng.choice(STATUSES)
        ordered = today - timedelta(days=rng.randint(1, 60))
        order = {
            "order_id": oid,
            "customer_id": cid,
            "status": status,
            "items": items,
            "total": round(sum(i["price"] * i["quantity"] for i in items), 2),
            "ordered_on": ordered.isoformat(),
            "delivered_on": None,
            "shipping_address": f"{rng.randint(1, 999)} Main Road, {rng.choice(CITIES)}",
            "tracking_id": None,
            "refunds": [],
        }
        if status in ("shipped", "delivered"):
            tid = f"TRK{n}{rng.randint(10, 99)}"
            order["tracking_id"] = tid
            shipped = ordered + timedelta(days=1)
            events = [{"date": shipped.isoformat(), "status": "picked_up", "location": "Warehouse"}]
            eta = shipped + timedelta(days=rng.randint(2, 6))
            if status == "delivered":
                delivered = min(eta, today)
                order["delivered_on"] = delivered.isoformat()
                events.append({"date": delivered.isoformat(), "status": "delivered", "location": "Customer"})
            else:
                events.append({"date": min(shipped + timedelta(days=1), today).isoformat(),
                               "status": "in_transit", "location": rng.choice(CITIES) + " hub"})
            shipments[tid] = {
                "tracking_id": tid,
                "order_id": oid,
                "carrier": rng.choice(CARRIERS),
                "estimated_delivery": eta.isoformat(),
                "events": events,
            }
        orders[oid] = order

    return customers, orders, shipments
