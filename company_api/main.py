"""Mock internal company API: customers, orders, shipments and refunds.

Business rules the agents have to respect:
- refunds only for delivered orders, within 30 days of delivery, once per order
- refunds above REFUND_APPROVAL_LIMIT need a human (403 approval_required)
- the shipping address can change only while the order is still processing
"""

from datetime import date, datetime, timedelta, timezone
from itertools import count

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .data import build

REFUND_WINDOW_DAYS = 30
REFUND_APPROVAL_LIMIT = 500.0

app = FastAPI(title="Company API (mock)")
CUSTOMERS, ORDERS, SHIPMENTS = build()
_refund_ids = count(1)


def reset(today: date | None = None):
    """Reload seed data (used by tests)."""
    global CUSTOMERS, ORDERS, SHIPMENTS
    CUSTOMERS, ORDERS, SHIPMENTS = build(today)


def _order(order_id: str) -> dict:
    order = ORDERS.get(order_id.upper())
    if not order:
        raise HTTPException(404, detail={"code": "order_not_found", "message": f"No order {order_id}"})
    return order


class RefundRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)
    amount: float | None = Field(default=None, gt=0, description="Defaults to the order total")


class AddressUpdate(BaseModel):
    address: str = Field(min_length=10, max_length=200)


@app.post("/admin/reset")
def admin_reset():
    """Restore the seed data (used between evaluation runs)."""
    reset()
    return {"status": "reset"}


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.get("/customers/{customer_id}")
def get_customer(customer_id: str):
    customer = CUSTOMERS.get(customer_id.upper())
    if not customer:
        raise HTTPException(404, detail={"code": "customer_not_found", "message": f"No customer {customer_id}"})
    orders = [o["order_id"] for o in ORDERS.values() if o["customer_id"] == customer["customer_id"]]
    return {**customer, "order_ids": orders}


@app.get("/orders/{order_id}")
def get_order(order_id: str):
    return _order(order_id)


@app.get("/orders/{order_id}/shipment")
def get_shipment(order_id: str):
    order = _order(order_id)
    if not order["tracking_id"]:
        raise HTTPException(409, detail={"code": "not_shipped", "message": f"Order is {order['status']}, not shipped yet"})
    return SHIPMENTS[order["tracking_id"]]


@app.post("/orders/{order_id}/refunds", status_code=201)
def create_refund(order_id: str, body: RefundRequest):
    order = _order(order_id)
    if order["status"] != "delivered":
        raise HTTPException(409, detail={"code": "not_refundable",
                                         "message": f"Order is {order['status']}; only delivered orders can be refunded"})
    if order["refunds"]:
        raise HTTPException(409, detail={"code": "already_refunded", "message": "This order was already refunded"})
    delivered = date.fromisoformat(order["delivered_on"])
    if date.today() - delivered > timedelta(days=REFUND_WINDOW_DAYS):
        raise HTTPException(409, detail={"code": "refund_window_expired",
                                         "message": f"Delivered on {delivered}, outside the {REFUND_WINDOW_DAYS}-day window"})
    amount = body.amount if body.amount is not None else order["total"]
    if amount > order["total"]:
        raise HTTPException(422, detail={"code": "amount_too_high", "message": f"Order total is {order['total']}"})
    if amount > REFUND_APPROVAL_LIMIT:
        raise HTTPException(403, detail={"code": "approval_required",
                                         "message": f"Refunds above {REFUND_APPROVAL_LIMIT} need a human agent"})

    refund = {
        "refund_id": f"RF-{next(_refund_ids):05d}",
        "order_id": order["order_id"],
        "amount": amount,
        "reason": body.reason,
        "status": "approved",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    order["refunds"].append(refund)
    return refund


@app.patch("/orders/{order_id}/address")
def update_address(order_id: str, body: AddressUpdate):
    order = _order(order_id)
    if order["status"] != "processing":
        raise HTTPException(409, detail={"code": "address_locked",
                                         "message": f"Order is {order['status']}; address can only change before shipping"})
    order["shipping_address"] = body.address
    return {"order_id": order["order_id"], "shipping_address": body.address}
