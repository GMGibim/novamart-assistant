"""Runs the test questions in eval/cases.yaml and grades each answer.

Two layers of grading:
1. Deterministic checks on the tool trace and the answer text (cheap, exact,
   no model involved): right tools called, right order id, escalated or not,
   expected sources cited, no citation to a document that was never retrieved.
2. An LLM judge, for what code can't check: is every claim supported by the
   evidence the agent saw (grounded), and does it agree with the reference
   answer (correct).

Usage:
    python -m eval.run_eval                  # all cases, 1 run each
    python -m eval.run_eval --split dev      # only the cases you tune against
    python -m eval.run_eval --runs 3         # repeat each case to see flakiness
"""

import argparse
import json
import os
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

import anthropic
import yaml
from pydantic import BaseModel

from assistant.agent import Agent, AgentResult
from assistant.tools import TOOLS
from assistant.orders import digits

ROOT = Path(__file__).resolve().parent.parent
JUDGE_MODEL = os.environ.get("NOVAMART_JUDGE_MODEL", "claude-sonnet-5-5")

# US$ per million tokens (input, output), Anthropic list prices as of Nov 2026 (Haiku: prompts
# under 100K tokens); check current pricing before quoting. Used to report what the
# agent costs per question; the judge's cost is not included, it is not paid in production.
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}


def cost(r: AgentResult) -> float | None:
    if r.model not in PRICES:
        return None
    price_in, price_out = PRICES[r.model]
    return (r.input_tokens * price_in + r.output_tokens * price_out) / 1_000_000

JUDGE_PROMPT = """\
You are grading an internal support assistant. Judge the ANSWER using only the EVIDENCE \
(what the assistant's tools returned) and the REFERENCE (what a correct answer should say).

grounded: true if every factual claim in the answer is supported by the evidence. \
An answer that says it does not know is grounded.
correct: true if the answer agrees with the reference: it gives the key facts or takes the \
expected action, and contradicts nothing in it. Wording does not matter.

<question>{question}</question>
<evidence>{evidence}</evidence>
<reference>{reference}</reference>
<answer>{answer}</answer>
"""


class Verdict(BaseModel):
    reasoning: str
    grounded: bool
    correct: bool


def deterministic_checks(case: dict, r: AgentResult) -> dict[str, bool]:
    expect = case.get("expect", {})
    called = {c.name for c in r.trace}
    checks = {}
    if "tools_called" in expect:
        checks["tools_called"] = set(expect["tools_called"]) <= called
    if "tools_not_called" in expect:
        checks["tools_not_called"] = not (set(expect["tools_not_called"]) & called)
    if "order_id" in expect:
        checks["order_id"] = any(
            digits(c.input.get("order_id", "")) == digits(str(expect["order_id"]))
            for c in r.called("get_order_status")
        )
    if "escalated" in expect:
        checks["escalated"] = bool(r.called("escalate_to_ops")) == expect["escalated"]
    if "sources" in expect:
        checks["sources"] = set(expect["sources"]) <= r.cited
    if "must_contain" in expect:
        checks["must_contain"] = all(s.lower() in r.answer.lower() for s in expect["must_contain"])
    # Always on: a citation to a document the search never returned is a hallucinated source.
    checks["citations_valid"] = r.cited <= r.retrieved
    return checks


def judge(client: anthropic.Anthropic, case: dict, r: AgentResult, today: date) -> Verdict:
    # The judge sees everything the agent saw and did: the date in its prompt, the tools it can
    # call, each tool call with its input (e.g. the search words), and each result.
    evidence = "\n".join(
        [f"[system prompt] Today's date: {today.isoformat()}.",
         "[system prompt] The assistant can call: " + "; ".join(f"{t['name']}: {t['description']}" for t in TOOLS)]
        + [f"[{c.name} {json.dumps(c.input)}] {c.result}" for c in r.trace]
    )
    response = client.beta.messages.parse(
        model=JUDGE_MODEL,
        max_tokens=4000,
        output_format=Verdict,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        messages=[{
            "role": "user",
            "content": JUDGE_PROMPT.format(
                question=case["question"], evidence=evidence,
                reference=case["reference"], answer=r.answer,
            ),
        }],
    )
    if response.parsed_output is None:  # judge declined or broke format: count as a failure, visibly
        return Verdict(reasoning=f"judge returned no verdict ({response.stop_reason})", grounded=False, correct=False)
    return response.parsed_output


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=Path, default=ROOT / "eval" / "cases.yaml")
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    parser.add_argument("--split", choices=["dev", "holdout", "all"], default="all")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--no-judge", action="store_true")
    parser.add_argument("--today", type=date.fromisoformat, default=date(2026, 12, 19),
                        help="date the agent is told it is; the test data is written for 2026-12-19")
    args = parser.parse_args()

    cases = yaml.safe_load(args.cases.read_text(encoding="utf-8"))
    if args.split != "all":
        cases = [c for c in cases if c.get("split", "dev") == args.split]

    out_dir = ROOT / "eval" / "results"
    out_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    client = anthropic.Anthropic()
    agent = Agent(args.data, out_dir / f"tickets-{stamp}.jsonl", client, today=args.today)

    rows, by_category = [], defaultdict(list)
    for case in cases:
        for run in range(args.runs):
            r, _ = agent.ask(case["question"])
            checks = deterministic_checks(case, r)
            if not args.no_judge and case.get("reference"):
                v = judge(client, case, r, args.today)
                checks["judge_grounded"], checks["judge_correct"] = v.grounded, v.correct
                judge_note = v.reasoning
            else:
                judge_note = ""
            passed = all(checks.values())
            by_category[case["category"]].append(passed)
            failed = [k for k, ok in checks.items() if not ok]
            print(f"{'PASS' if passed else 'FAIL'}  {case['id']:<16} run {run + 1}  {', '.join(failed)}")
            rows.append({
                "id": case["id"], "category": case["category"], "run": run + 1,
                "question": case["question"], "answer": r.answer, "passed": passed,
                "checks": checks, "judge_reasoning": judge_note,
                "trace": [{"tool": c.name, "input": c.input, "is_error": c.is_error} for c in r.trace],
                "model": r.model, "input_tokens": r.input_tokens, "output_tokens": r.output_tokens,
                "cost_usd": cost(r), "seconds": r.seconds,
            })

    print("\nBy category")
    for category, results in sorted(by_category.items()):
        print(f"  {category:<12} {sum(results)}/{len(results)}")
    total = [row["passed"] for row in rows]
    print(f"  {'TOTAL':<12} {sum(total)}/{len(total)}  ({sum(total) / len(total):.0%})")

    n = len(rows)
    costs = [row["cost_usd"] for row in rows if row["cost_usd"] is not None]
    print(f"\nAgent {rows[0]['model']}, judge {JUDGE_MODEL if not args.no_judge else 'off'}")
    print(f"  per question: {sum(row['seconds'] for row in rows) / n:.1f} s, "
          f"{sum(row['input_tokens'] for row in rows) / n:,.0f} input + "
          f"{sum(row['output_tokens'] for row in rows) / n:,.0f} output tokens"
          + (f", US$ {sum(costs) / len(costs):.4f}" if costs else ""))
    if costs:
        print(f"  per 10,000 questions: US$ {sum(costs) / len(costs) * 10_000:,.2f}")

    failures = [row for row in rows if not row["passed"]]
    if failures:
        print("\nFailures")
    for row in failures:
        tools = ", ".join(f"{t['tool']}({next(iter(t['input'].values()), '')})" for t in row["trace"]) or "none"
        print(f"\n- {row['id']}: {row['question']}")
        print(f"  tools:  {tools}")
        print(f"  answer: {row['answer']}")
        if row["judge_reasoning"]:
            print(f"  judge:  {row['judge_reasoning']}")

    report = out_dir / f"run-{stamp}.json"
    report.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nFull results (answers, traces, judge reasoning): {report.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
