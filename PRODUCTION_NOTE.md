# Taking the NovaMart assistant to production

## 1. Platform

**Claude, contracted through NovaMart's existing cloud.** Assumed AWS, so Amazon Bedrock; Vertex AI or Microsoft Foundry if NovaMart runs on Google Cloud or Azure. Billing, identity and data residency then stay inside a contract and a security review NovaMart already has, which is usually the slowest part of an enterprise rollout. Claude because it does what this assistant depends on: calling tools reliably and saying "I don't know" instead of guessing, which the evaluation measures directly.

The prototype calls the Anthropic API directly so anyone can run it with one key; moving to Bedrock changes the client class, not the agent. If NovaMart has no cloud contract, the direct API is the faster path. The model choice is made by running this evaluation set on the candidates: Claude Haiku scored 48/48 against Claude Sonnet's 46/48, at 4.3 s and about US$ 9 per 10,000 questions, against 6.1 s and US$ 149.

## 2. Managed enterprise product or custom build

Neither alone. A managed product (Claude Enterprise, Gemini Enterprise, ChatGPT Enterprise) gives a chat interface, SSO and document connectors on day one, but NovaMart's value is in what is specific to them: the live order lookup, the rule "never guess, escalate", and the escalation into ops. Those need their own code either way.

So: **build the tools as an MCP server** (search, order lookup, escalation), owned by NovaMart, and plug it into whichever interface staff use. Start in the enterprise chat product if NovaMart already pays for one; move to a Slack or Teams bot if store staff do not use it. The tools, their access rules and the evaluation stay the same whichever interface wins, and switching model vendor later changes one layer, not the system.

## 3. Connecting real data

- **Documents:** sync from where policies live today (SharePoint, Confluence or Drive) on a schedule; index by section with the owner and last-updated date, so answers can say how current a rule is. Replace keyword search with hybrid search (keyword plus embeddings).
- **Orders:** replace the mock with a read-only client for the order management system, behind the same interface. Timeouts and outages are already handled as a distinct case.
- **Tickets:** route `escalate_to_ops` into the existing ticketing tool (Zendesk, Jira Service Management, ServiceNow) instead of a file.

## 4. Security and governance

- **Identity:** SSO; every question carries the employee's id, store and role.
- **Least privilege:** the order tool uses the employee's permissions, so a store sees its own orders; it is read-only. Any future action (issuing a refund) requires a human confirmation.
- **Personal data:** customer data stays in tool results, is masked in logs, and is not used for training (enterprise data terms, zero data retention where available).
- **Prompt injection:** documents and tool results are treated as data; the system prompt says so, and the evaluation includes a planted injection.
- **Audit:** every question, tool call and answer is logged with the document versions used; retention follows NovaMart's policy.
- **Ownership:** each policy document has an owner who receives the gap tickets for it.

## 5. Quality over time

- **Before each release:** the evaluation set runs as a regression test (deterministic checks plus LLM judge); a drop blocks the release.
- **In production, watched weekly:** escalation rate by category, employee feedback, answers with no citation, tool error rate, latency and cost per question.
- **Closing the loop:** a sample of real conversations is reviewed each week; failures become new eval cases, and policy-gap tickets become new or corrected documents.
- **Rollout:** pilot with a few stores and the ops team reviewing answers, then expand by region once the escalation and error rates hold.
