# Taking the NovaMart assistant to production

## 1. Platform: Claude, through NovaMart's existing cloud
I assume AWS, so Amazon Bedrock (Vertex AI or Microsoft Foundry otherwise): billing, identity and security review stay inside a contract NovaMart already has. I chose Claude because it is the ecosystem I know best and it met the bar here: Haiku scored 48/48 on my evaluation at about US$ 9 per 10,000 questions; Sonnet scored 46/48 at US$ 149. I did not test Gemini or OpenAI. If NovaMart already runs on Google or Microsoft, I would run the same evaluation on their models before signing.

## 2. Managed or custom: custom agent, managed everything else
- **Custom core.** The value is in NovaMart's own rules: live orders, "never guess, escalate", the policy-gap log. It is a short loop and four tools, exposed as an MCP server so any interface can use them.
- **Not Claude Managed Agents, yet.** It hosts the loop and gives each session a sandbox, which suits long, autonomous work. These are 4-second lookups that need no sandbox, and it is still in beta. I would revisit it for multi-step jobs such as processing a return.
- **Enterprise chat (Claude Enterprise or similar) as an interface only,** if staff already have it. Otherwise, a Slack or Teams bot.

## 3. Real data
- **Documents:** scheduled sync from SharePoint, Confluence or Drive, with owner, version and effective date; hybrid search (keyword plus embeddings) once the collection outgrows keyword search.
- **Orders:** a read-only client for the order system behind the same interface, with short timeouts.
- **Tickets:** NovaMart's ticketing tool, with duplicate detection.

## 4. Security and governance
- **Access:** SSO; the order tool enforces the employee's store and role in code, never in the prompt.
- **Prompt injection:** documents are treated as data, and the tools can only read or open a ticket, so a successful attack can do little. Any write action would need human confirmation.
- **Privacy and audit:** customer data masked in logs; every question, tool call, document version and answer is traceable.

## 5. Quality over time
- **Before release:** the evaluation runs in CI on every prompt, model or document change, and a drop blocks the release. First, I would check the LLM judge against human labels.
- **In production:** escalation rate, invalid citations, tool errors, p95 latency, cost and user feedback, with alerts. A weekly sample is reviewed by operations, and failures become new test cases.
- **Rollout:** silent run on past questions, then 2–3 stores, then by region. Each step has an exit criterion and a one-step rollback of prompt, model and index.
