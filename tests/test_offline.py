"""Checks that need no API key: search, order lookup, and the agent loop with a scripted model."""

from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from assistant.agent import Agent
from assistant.orders import OrderAPI, OrderNotFound, OrderServiceUnavailable
from assistant.retrieval import PolicyIndex

FIX = Path(__file__).parent / "fixtures"


def test_search_finds_section():
    hits = PolicyIndex(FIX / "docs").search("return opened electronics")
    assert hits[0]["doc_id"] == "sample-returns" and hits[0]["section"] == "Electronics"


def test_search_returns_nothing_for_unrelated_words():
    assert PolicyIndex(FIX / "docs").search("salary bonus") == []


@pytest.mark.parametrize("given", ["ORD-1042", "1042", "#1042", "id_1042", "ord 1042"])
def test_order_id_formats(given):
    assert OrderAPI(FIX / "orders.json").get_status(given)["order_id"] == "ORD-1042"


def test_order_wrong_number_is_not_guessed():
    with pytest.raises(OrderNotFound):
        OrderAPI(FIX / "orders.json").get_status("1043")


def test_order_outage():
    with pytest.raises(OrderServiceUnavailable):
        OrderAPI(FIX / "orders.json").get_status("2001")


class ScriptedClient:
    """Replays canned model responses so the loop can be tested offline."""

    def __init__(self, responses):
        self.messages = NS(create=lambda **kw: responses.pop(0))


def test_loop_runs_tool_then_answers(tmp_path):
    responses = [
        NS(stop_reason="tool_use", usage=NS(input_tokens=100, output_tokens=20),
           content=[NS(type="tool_use", id="t1", name="search_policies", input={"query": "electronics return"})]),
        NS(stop_reason="end_turn", usage=NS(input_tokens=300, output_tokens=40),
           content=[NS(type="text", text="15 days if opened [sample-returns].")]),
    ]
    data = tmp_path / "data"
    data.mkdir()
    (data / "docs").symlink_to(FIX / "docs")
    (data / "orders.json").symlink_to(FIX / "orders.json")
    agent = Agent(data, tmp_path / "tickets.jsonl", client=ScriptedClient(responses))
    result, _ = agent.ask("How long to return opened electronics?")
    assert [c.name for c in result.trace] == ["search_policies"]
    assert result.cited == {"sample-returns"} <= result.retrieved
    assert (result.input_tokens, result.output_tokens) == (400, 60)  # summed over both calls


def test_read_document_returns_all_sections():
    text = PolicyIndex(FIX / "docs").read("sample-returns")
    assert "## Standard returns" in text and "## Electronics" in text
    assert PolicyIndex(FIX / "docs").read("no-such-doc") is None


def test_agent_is_told_the_date(tmp_path):
    from datetime import date

    data = tmp_path / "data"
    data.mkdir()
    (data / "docs").symlink_to(FIX / "docs")
    (data / "orders.json").symlink_to(FIX / "orders.json")
    agent = Agent(data, tmp_path / "t.jsonl", client=ScriptedClient([]), today=date(2026, 12, 19))
    assert "Today's date: 2026-12-19." in agent.system


def test_planted_judge_cases_carry_real_evidence(tmp_path):
    from assistant.tools import ToolRunner
    from eval.check_judge import ROOT, build_result, load

    planted_cases, cases = load()
    tools = ToolRunner(ROOT / "data", tmp_path / "t.jsonl")
    assert {p["good"] for p in planted_cases} == {True, False}
    for planted in planted_cases:
        assert planted["case"] in cases
        r = build_result(planted, tools)
        assert not any(c.is_error for c in r.trace) and "{ticket}" not in r.answer
        assert r.cited <= r.retrieved  # a wrong source would be caught by code, not by the judge
