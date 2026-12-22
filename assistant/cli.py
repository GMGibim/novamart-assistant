"""Chat with the assistant in the terminal: python -m assistant.cli"""

import argparse
from datetime import date
from pathlib import Path

import anthropic

from .agent import Agent

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    parser.add_argument("--debug", action="store_true", help="print each tool call")
    parser.add_argument("--today", type=date.fromisoformat,
                        help="date the assistant works with (default: the real date); the sample orders fit 2026-12-19")
    args = parser.parse_args()

    agent = Agent(args.data, ROOT / "tickets.jsonl", today=args.today)
    history: list = []
    print("NovaMart assistant. Ask a question (Ctrl+C to quit).\n")
    while True:
        try:
            question = input("you> ").strip()
        except (KeyboardInterrupt, EOFError):
            break
        if not question:
            continue
        try:
            result, history = agent.ask(question, history)
        except anthropic.APIError as error:  # the SDK has already retried what is worth retrying
            print(f"\nassistant> I can't answer right now ({type(error).__name__}). Please try again.\n")
            continue
        if args.debug:
            for call in result.trace:
                print(f"  [tool] {call.name}({call.input}){' ERROR' if call.is_error else ''}")
        print(f"\nassistant> {result.answer}\n")


if __name__ == "__main__":
    main()
