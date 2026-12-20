"""The three tools the agent can call, and the code that runs them."""

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .orders import OrderAPI, OrderNotFound, OrderServiceUnavailable
from .retrieval import PolicyIndex

TOOLS = [
    {
        "name": "search_policies",
        "description": (
            "Search NovaMart's internal policy and product documents. Returns the most relevant "
            "passages, each with a doc_id to cite. Use for any question about rules, policies, "
            "procedures or products. You may search more than once with different wording."
        ),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "Keywords to search for."}},
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "read_document",
        "description": (
            "Read a whole policy document by its doc_id. Use it when search_policies found the "
            "right document but the passages do not answer the question: policies often use formal "
            "wording, so the answer can be in a section the search did not rank."
        ),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"doc_id": {"type": "string"}},
            "required": ["doc_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_order_status",
        "description": (
            "Look up a customer order in the live order system: status, items, dates. "
            "Pass the order id exactly as the employee gave it; formatting is normalised for you."
        ),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"order_id": {"type": "string"}},
            "required": ["order_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "escalate_to_ops",
        "description": (
            "Open a ticket for the operations team when the documents and the order system do not "
            "answer the question, or the order system is down. Returns a ticket id to give the employee."
        ),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "The employee's question, self-contained."},
                "reason": {"type": "string", "description": "Why it could not be answered: what was searched or looked up, and what was missing."},
                "category": {"type": "string", "enum": ["policy_gap", "order_issue", "system_outage", "other"]},
            },
            "required": ["question", "reason", "category"],
            "additionalProperties": False,
        },
    },
]


class ToolRunner:
    def __init__(self, data_dir: Path, tickets_path: Path):
        self.index = PolicyIndex(data_dir / "docs")
        self.orders = OrderAPI(data_dir / "orders.json")
        self.tickets_path = tickets_path

    def run(self, name: str, args: dict) -> tuple[str, bool]:
        """Returns (result as JSON text, is_error)."""
        try:
            if name == "search_policies":
                return json.dumps(self.index.search(args["query"])), False
            if name == "read_document":
                text = self.index.read(args["doc_id"])
                return (text, False) if text else (f"No document with id '{args['doc_id']}'.", True)
            if name == "get_order_status":
                return json.dumps(self.orders.get_status(args["order_id"])), False
            if name == "escalate_to_ops":
                return json.dumps(self._open_ticket(args)), False
            return f"Unknown tool: {name}", True
        except OrderNotFound:
            return f"No order found for id '{args['order_id']}'. Ask the employee to check the number.", True
        except OrderServiceUnavailable:
            return "The order system is not responding right now.", True

    def _open_ticket(self, args: dict) -> dict:
        ticket = {
            "ticket_id": f"OPS-{uuid.uuid4().hex[:6].upper()}",
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            **args,
        }
        self.tickets_path.parent.mkdir(parents=True, exist_ok=True)
        with self.tickets_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(ticket) + "\n")
        return {"ticket_id": ticket["ticket_id"], "status": "open"}
