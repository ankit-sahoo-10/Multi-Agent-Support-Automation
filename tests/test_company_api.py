import pytest
from fastapi.testclient import TestClient

from company_api import main as company

client = TestClient(company.app)


@pytest.fixture(autouse=True)
def fresh_data():
    company.reset()


def first(status, **conds):
    for o in company.ORDERS.values():
        if o["status"] == status and all(cond(o) for cond in conds.values()):
            return o
    pytest.skip(f"no {status} order in seed data")


def test_get_order_and_404():
    assert client.get("/orders/ORD-1001").json()["order_id"] == "ORD-1001"
    r = client.get("/orders/ORD-9999")
    assert r.status_code == 404 and r.json()["detail"]["code"] == "order_not_found"


def test_shipment_only_after_shipping():
    shipped = first("shipped")
    assert client.get(f"/orders/{shipped['order_id']}/shipment").json()["carrier"]
    processing = first("processing")
    assert client.get(f"/orders/{processing['order_id']}/shipment").status_code == 409


def test_refund_rules():
    from datetime import date, timedelta

    recent = lambda o: date.today() - date.fromisoformat(o["delivered_on"]) <= timedelta(days=30)
    small = first("delivered", recent=recent, small=lambda o: o["total"] <= 500)
    r = client.post(f"/orders/{small['order_id']}/refunds", json={"reason": "arrived damaged"})
    assert r.status_code == 201 and r.json()["amount"] == small["total"]
    again = client.post(f"/orders/{small['order_id']}/refunds", json={"reason": "arrived damaged"})
    assert again.json()["detail"]["code"] == "already_refunded"

    big = first("delivered", recent=recent, big=lambda o: o["total"] > 500)
    r = client.post(f"/orders/{big['order_id']}/refunds", json={"reason": "not needed"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "approval_required"

    shipped = first("shipped")
    assert client.post(f"/orders/{shipped['order_id']}/refunds", json={"reason": "late"}).status_code == 409


def test_address_change_only_while_processing():
    processing = first("processing")
    r = client.patch(f"/orders/{processing['order_id']}/address", json={"address": "42 New Street, Ranchi"})
    assert r.status_code == 200
    shipped = first("shipped")
    r = client.patch(f"/orders/{shipped['order_id']}/address", json={"address": "42 New Street, Ranchi"})
    assert r.json()["detail"]["code"] == "address_locked"
