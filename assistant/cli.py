"""Chat with the assistant in the terminal: python -m assistant.cli"""

import argparse
from pathlib import Path

from .agent import Agent

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    parser.add_argument("--debug", action="store_true", help="print each tool call")
    args = parser.parse_args()

    agent = Agent(args.data, ROOT / "tickets.jsonl")
    history: list = []
    print("NovaMart assistant. Ask a question (Ctrl+C to quit).\n")
    while True:
        try:
            question = input("you> ").strip()
        except (KeyboardInterrupt, EOFError):
            break
        if not question:
            continue
        result, history = agent.ask(question, history)
        if args.debug:
            for call in result.trace:
                print(f"  [tool] {call.name}({call.input}){' ERROR' if call.is_error else ''}")
        print(f"\nassistant> {result.answer}\n")


if __name__ == "__main__":
    main()
