"""Tests the LLM judge itself: does it reject answers we know are wrong?

run_eval.py shows when the judge fails a good answer, because failures get read. It cannot show
the opposite, a wrong answer the judge let through. Here the wrong answers are planted, so a miss
is visible. Good answers are included too: a judge that rejects everything is no use either.

Usage: python -m eval.check_judge [--runs 3]
"""

import argparse
import tempfile
from datetime import date
from pathlib import Path

import anthropic
import yaml

from assistant.agent import AgentResult, ToolCall
from assistant.tools import ToolRunner

from .run_eval import JUDGE_MODEL, ROOT, judge

TODAY = date(2026, 12, 19)  # the date the test data is written for


def load() -> tuple[list[dict], dict[str, dict]]:
    read = lambda name: yaml.safe_load((ROOT / "eval" / name).read_text(encoding="utf-8"))
    return read("judge_cases.yaml"), {c["id"]: c for c in read("cases.yaml")}


def build_result(planted: dict, tools: ToolRunner) -> AgentResult:
    """The planted answer with the evidence the agent would have had: real calls, real results."""
    trace = [ToolCall(name, args, *tools.run(name, args)) for name, args in planted["calls"]]
    answer = planted["answer"]
    for call in trace:
        if call.name == "escalate_to_ops":
            answer = answer.replace("{ticket}", yaml.safe_load(call.result)["ticket_id"])
    return AgentResult(answer=answer, trace=trace)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=1)
    args = parser.parse_args()

    planted_cases, cases = load()
    client = anthropic.Anthropic()
    tools = ToolRunner(ROOT / "data", Path(tempfile.mkdtemp()) / "tickets.jsonl")
    score = {True: [], False: []}  # good answers accepted, planted errors rejected

    for planted in planted_cases:
        for run in range(args.runs):
            r = build_result(planted, tools)
            v = judge(client, cases[planted["case"]], r, TODAY)
            no_verdict = v.reasoning.startswith("judge returned no verdict")  # never counts as a catch
            right = not no_verdict and (v.grounded and v.correct) == planted["good"]
            score[planted["good"]].append(right)
            label = "ok" if right else "NO VERDICT" if no_verdict else "FALSE ALARM" if planted["good"] else "MISSED"
            print(f"{label:<12} {planted['id']:<26} run {run + 1}  grounded={v.grounded} correct={v.correct}")
            if not right:
                print(f"  answer: {r.answer}\n  error:  {planted.get('error', 'none')}\n  judge:  {v.reasoning}")

    print(f"\nJudge {JUDGE_MODEL}")
    print(f"  planted errors rejected: {sum(score[False])}/{len(score[False])}")
    print(f"  good answers accepted:   {sum(score[True])}/{len(score[True])}")


if __name__ == "__main__":
    main()
