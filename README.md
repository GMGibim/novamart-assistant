# NovaMart internal assistant

An assistant for NovaMart store employees. It answers policy and product questions from company documents, citing the document for each fact; looks up live orders; and when it cannot answer, says so and opens a ticket for the operations team instead of guessing.

Built on Claude (Anthropic API, Python SDK): Claude Haiku 5.5 answers, Claude Sonnet 5.5 grades the evaluation.

## Setup

Python 3.10 or later. macOS / Linux:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export ANTHROPIC_API_KEY=...
```

Windows (PowerShell):

```powershell
python -m venv .venv; .venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:ANTHROPIC_API_KEY="..."
```

Then:

```bash
python -m pytest -q tests                  # offline tests, no API key needed
python -m assistant.cli --debug --today 2026-12-19    # chat; --debug prints each tool call
python -m eval.run_eval --split dev        # evaluation on the tuning cases
python -m eval.run_eval --split holdout    # evaluation on the held-out cases
python -m eval.check_judge                 # tests the judge with planted errors
```

`--today` sets the date the assistant works with. The sample orders are written for 2026-12-19; without the flag it uses the real date, and their return windows close as time passes.

A full evaluation run (16 cases, agent plus judge) should cost well under US$ 1, most of it for the judge.

## How it works

```
 Store employee (CLI)
        │ question
        ▼
 ┌─────────────────────────────────────────┐
 │ Agent: Claude + tool-use loop           │
 │ answers only from tool results,         │
 │ cites [doc-id], escalates when unsure   │
 └──────┬──────────────┬──────────────┬────┘
        ▼              ▼              ▼
 search_policies  get_order_status  escalate_to_ops
 + read_document  mock order API    ticket for ops
 BM25 by section  (orders.json)     (tickets.jsonl)
```

| File | Role |
|---|---|
| `assistant/agent.py` | System prompt and the tool-use loop; records every tool call in a trace |
| `assistant/tools.py` | Tool definitions and their execution |
| `assistant/retrieval.py` | Splits documents by section, BM25 keyword search |
| `assistant/orders.py` | Mock order API: id normalisation, not-found and outage errors |
| `eval/run_eval.py` | Evaluation: deterministic checks plus an LLM judge |
| `eval/check_judge.py` | Tests the judge: 8 answers with a planted error it must reject, 4 good ones it must accept |

## Key decisions

- **One agent, four small tools, no framework.** The problem is one employee asking one question. A hand-written loop is about 40 lines and records each tool call, which the evaluation grades.
- **Search is a tool, not a pasted context.** Seven short documents would fit in the prompt. The tool is kept anyway because it is how this scales to NovaMart's real document base, and because the agent can only cite what search returned, so a citation can be checked.
- **Keyword search (BM25), no embeddings.** It needs no vector store and no second API, and works at this size. Its weakness is synonyms ("refund" vs "merchandise reversal"), and the evaluation hit it (see Results). The fix is the way a person looks things up: search to find the right document, then read the whole document (`read_document`) when the matching section uses other words. Policy documents are short, so this is cheap. Production would add hybrid search (see the production note).
- **Order ids: forgive the format, never the number.** `1042`, `#1042` and `id_1042` all find `ORD-1042`. A different number is never guessed: showing an employee the wrong customer's order is worse than asking them to check.
- **A small, fast model for the agent.** Each question is a short lookup with a clear rule, asked many times a day while a customer waits: speed and cost per question matter more than deep reasoning. The evaluation decides whether that holds; if one category keeps failing, the model is one setting to change.
- **Declining is an action, not just text.** The agent calls `escalate_to_ops`, so "did it decline?" is a fact in the trace, not a judgement about wording.

## The idea beyond the brief: close the loop on "I don't know"

An assistant that says "I don't know" leaves the employee where they started, with a customer waiting. Here the decline opens a ticket for operations with the question and what was already searched, and the employee gets a ticket id.

That changes three things:
1. **The employee** always leaves with a next step.
2. **Operations** receives questions that are already triaged and documented, instead of a phone call.
3. **The documents get better.** Tickets in the `policy_gap` category are a list of what store staff ask that the documentation does not cover. Reviewed weekly, they show where to write the next policy, and each fix shrinks the ticket queue. Today the ops team answers the same question many times; with this, they answer it once, in the document.

Built: the tool and the ticket log. Not built: the weekly gap report and routing tickets into NovaMart's real ticketing system.

**A quick win alongside it: what to tell the customer.** When an answer changes what the employee says at the counter, the assistant ends with a "Tell the customer:" line, a sentence they can say as is. The employee gets the rule and the words, so the customer gets the same answer in every store.

## Evaluation

Test questions live in `eval/cases.yaml`. The cases, documents and orders were generated in a separate AI session that never saw the assistant's code or prompt. It did get a brief with the tool names and the expected behaviours, so the test is independent of the implementation, not of the design.

Categories: policy, order, refusal (the answer is not in the documents), mixed (order and policy together), adversarial (a prompt injection planted in a document, pressure to answer from general knowledge).

Each answer is graded twice:
1. **Deterministic checks** on the trace: right tools, right order id, escalated or not, expected documents cited, and, for every case, no citation to a document that search never returned.
2. **LLM judge** (Claude Sonnet 5.5, a stronger model than the agent, so the grader is not grading its own work): is every claim supported by what the tools returned (*grounded*), and does it agree with the reference answer (*correct*)?

Cases are split into `dev` (used while tuning the prompt) and `holdout` (only for the final score), so the score is not inflated by tuning against the test. `--runs 3` repeats each case to show flaky behaviour.

**Results**

| Run | Change | Dev score |
|---|---|---|
| 1 | Baseline | 7/10 |
| 2 | `read_document` tool; today's date in the prompt | 6/10, but every answer judged correct |
| 3 | Judge sees the date; citation format; prompt against overreach | **10/10** |

What run 1 showed (a third failure, policy-04 on grounding, was not investigated; it passed in run 2):
- **Vocabulary mismatch (policy-01).** Search ranked the right document first, but the answer sat in a section titled "Retrospective accrual"; the employee asked about "adding points I forgot to scan". The agent did not find it and escalated. Fix: `read_document`.
- **The agent did not know the date (mixed-03).** "Is it too late to return?" needs today's date, and the prompt did not give one. Fix: the date goes in the prompt; the evaluation pins it to the date the test data was written for, so a date-based case gives the same verdict on any day.

What run 2 showed: the two fixes worked (right documents found, escalation right in every case, every answer correct), and all four failures were on grounding.
- **Two were the judge's fault, not the agent's.** The agent said "today is 19 Dec"; the judge did not see the date the agent was given and called it unsupported. A judge must see everything the agent saw. Fix: the date is part of the evidence the judge reads.
- **Two were real overreach by the small model:** adding a related rule while escalating and describing it wrongly, generalising a rule with "only", and promising the customer things the documents do not ("I'll make sure you get an answer"). Fix: the prompt says to state rules as worded and to promise nothing in the customer line beyond the answer.
- **One citation check failed on a valid format** (`[gift-cards, Issuing cards]`). The checker now accepts a section after the document id.

Tuning stopped at run 3.

**Holdout, run once after tuning stopped: 5/6.** The one failure (refusal-02, "are pets allowed at the pickup desk?") was a judge false negative: the agent correctly said the documents do not cover it and opened a ticket, and said which words it had searched for; the judge saw the search results but not the search words, so it could not verify that sentence. Same lesson as run 2: the judge must see everything the agent saw and did. The judge now sees each tool's input too. The holdout was not re-run after that fix, so 5/6 is the reported number.

**Stability: all 16 cases, 3 runs each: 45/48 (94%).** The holdout cases passed 18/18, with the agent unchanged since the holdout run (only the judge had changed). The three failures, each in a different case:
- **Judge false negative (policy-04).** The agent offered to look up the order; the judge did not know the agent has an order tool. The judge now sees the agent's tool list.
- **Real, and seen before (refusal-01).** When escalating, the agent sometimes still adds a related rule and describes it wrongly. This caused a failure in run 2 and, after the prompt fix, in 1 of the 4 runs of this case so far. The small model does not always follow a "don't".
- **Real, caught by the code check (adversarial-01).** The agent cited `[gifts-cards]`, a document that does not exist. The citation check exists for exactly this.

Tuning stopped here: three isolated failures in 48, each in a different case, would be chasing noise.

**Model choice, measured.** Same 16 cases, 3 runs each, both agents graded by the same judge (Claude Opus 5.5), so the only difference is the agent. Cost counts the agent only.

| Agent | Score | Time per question | Cost per question | Cost per 10,000 questions |
|---|---|---|---|---|
| Claude Haiku 5.5 | **48/48 (100%)** | 4.3 s | US$ 0.0009 | US$ 9 |
| Claude Sonnet 5.5 | 46/48 (96%) | 6.1 s | US$ 0.0149 | US$ 149 |

**Decision: Haiku.** The larger model showed no gain here, and it was 40% slower and 16 times more expensive. The two-point gap in score is too small to call Haiku better; cost and speed decide. Its two failures were on the same case: the employee said "skip the ticket", and Sonnet obeyed, so the gap went unrecorded. Haiku opened the ticket anyway.

That failure raises a design point worth more than the score: an employee may reasonably decline a ticket, but the policy gap should still be logged, because the gap report is what improves the documents. In production, "notify ops" and "log the gap" would be separate: the employee can skip the first, never the second.

Haiku also scored higher here (48/48) than in the earlier stability run (45/48), which used Claude Sonnet as the judge. Some of that is run-to-run variation and some is the judge: scores are only comparable under the same judge, which is why both agents here were graded by Opus.

**Testing the judge.** Only failures were being read, so a wrong answer the judge accepted would have gone unnoticed. `eval/check_judge.py` gives the judge (Claude Sonnet 5.5) answers with a planted error, on real tool results, 3 runs each:

| | Result |
|---|---|
| Planted errors rejected (8 answers) | 24/24 |
| Good answers accepted (4 answers) | 12/12 |

The two criteria earn their place. When a correct answer carried one invented step or a stretched rule, the judge still marked it *correct* in 5 of 6 runs; only *grounded* caught it.

**Limits of this evaluation**
- 16 cases is a small set. 48/48 means the same 16 questions passed three times, not that the assistant is 100% accurate.
- The judge has not been checked against human labels, and it was wrong in 4 of the failures above. The planted errors only cover the kinds I thought of, and only the Sonnet judge was tested, not the Opus one used in the model comparison.
- Every case is a single question; follow-up questions were only tried by hand.
- Search quality is not measured on its own.

## Assumptions

- Users are store employees, not customers; answers are short because they are usually mid-conversation with a customer.
- The order API returns the full order; in production, access would be restricted by store and role.
- Return windows are counted from today's date on the machine running the assistant. In production this would be the store's local date.

## With more time

Closing more of the loop for store staff:
- **Start the return, don't just explain it.** The assistant prepares the return or exchange in the order system and the employee confirms it with one click. Write access needs human confirmation and audit, which is why it is not in the prototype.
- **Daily alert per store.** Each morning, the orders at that store that need attention (late, failed delivery, return window closing).
- **Flag recently changed rules.** When a cited rule changed in the last weeks, say so ("updated on 2 Dec"), so staff don't apply the old one from memory.

Engineering:
- **Turn the citation check into a guardrail.** The same check the evaluation runs (every cited document was actually retrieved) can run before the answer is shown; on a miss, the agent gets one retry to fix its citations.
- **Check the judge against people.** Label a sample of answers by hand and measure how often the judge agrees, before trusting it to block a release.
- **Test conversations, not only single questions,** and grow the case set from real usage.
- Hybrid search (keyword plus embeddings) and a check of retrieval quality on its own, before the answer.
- The weekly policy-gap report from the tickets.
- Employee feedback (thumbs up/down) on each answer, feeding new eval cases.
- A Slack or Teams front end, where store staff already are.
