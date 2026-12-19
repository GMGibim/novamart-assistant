"""Mock order-status API.

Stands in for NovaMart's order system. It reads data/orders.json, but the agent
only sees the OrderAPI interface, so in production this class is swapped for an
HTTP client with the same two failure modes: not found, and unavailable.

Order ids are normalised before lookup: "1042", "#1042", "id_1042", "ord-1042"
all resolve to the same order. Only the format is forgiven, never the digits:
an order with a different number is never guessed, because showing an employee
the wrong customer's order is worse than asking them to check the number.
"""

import json
import re
from pathlib import Path


class OrderNotFound(Exception):
    pass


class OrderServiceUnavailable(Exception):
    pass


def digits(order_id: str) -> str:
    return "".join(re.findall(r"\d", order_id))


class OrderAPI:
    def __init__(self, orders_path: Path):
        records = json.loads(orders_path.read_text(encoding="utf-8"))
        self.by_digits: dict[str, list[dict]] = {}
        for record in records:
            self.by_digits.setdefault(digits(record["order_id"]), []).append(record)

    def get_status(self, order_id: str) -> dict:
        key = digits(order_id)
        matches = self.by_digits.get(key, []) if key else []
        if len(matches) != 1:
            # Zero matches, or two orders sharing the same digits: both need the employee to check.
            raise OrderNotFound(order_id)
        record = dict(matches[0])
        if record.pop("simulate_outage", False):
            raise OrderServiceUnavailable(order_id)
        return record
