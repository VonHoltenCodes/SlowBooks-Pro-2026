# Working the books with AI agents

Slowbooks is AI-friendly by design: every accounting capability is an
authenticated JSON API, the OpenAPI spec is public, and an MCP endpoint
lets agents discover and call the accounting tools themselves.

Three ways to connect an agent, easiest first:

---

## 1. MCP (Model Context Protocol) — recommended

Any MCP-compatible client (Claude Desktop, Hermes, Zapier MCP, Cursor,
custom agents) can work the books directly.

### Provision an agent token

As an admin (session in the browser):

```bash
curl -b cookies.txt -X POST http://localhost:3001/api/tokens \
  -H "Content-Type: application/json" \
  -d '{"label": "hermes-agent", "role": "readonly"}'
```

Save the returned secret — it is shown once. Role guidance:

- `readonly` — recommended for MCP/analytics agents. Every MCP tool is a
  read-only query, so a readonly token may use all of them (the role gate
  treats `POST /api/mcp` as a read — see `_role_allows` in `app/main.py`);
  the same token can never write through REST. Least privilege wins.
- `bookkeeper` — only if the agent must also write daily books through
  the REST API below (journals, bills, invoices). Remember a bookkeeper
  token's REST access includes those writes, so don't hand one to a
  pure analytics agent.

Tokens can never manage users or other tokens, even when leaked.

### Connect

MCP transport is streamable HTTP at `POST /api/mcp`, JSON-RPC 2.0.
(Examples use the default port 3001 — adjust if your `APP_PORT` differs.)
For clients that take a config (Claude Desktop `claude_desktop_config.json`
style, or an HTTP-MCP-capable harness):

```json
{
  "mcpServers": {
    "slowbooks": {
      "url": "http://localhost:3001/api/mcp",
      "headers": { "Authorization": "Bearer <your token>" }
    }
  }
}
```

### Protocol flow

```bash
# 1. Initialize
curl -s -X POST http://localhost:3001/api/mcp \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{
        "protocolVersion":"2025-06-18",
        "clientInfo":{"name":"my-agent","version":"0.1"}}}'

# 2. Discover tools (16 accounting tools with JSON schemas)
curl -s -X POST http://localhost:3001/api/mcp \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/list"}'

# 3. Call one
curl -s -X POST http://localhost:3001/api/mcp \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{
        "name":"get_pl_summary",
        "arguments":{"start_date":"2026-01-01","end_date":"2026-09-30"}}}'
```

All MCP tools are read-only queries over the ledger (search bills /
invoices / transactions / payments, list customers / vendors / accounts,
balances, P&L, balance sheet, aging, tax and category summaries) and are
declared with `readOnlyHint: true` so clients can auto-approve them.
Writes go through the regular REST API below.

---

## 2. REST API + OpenAPI discovery

The full OpenAPI spec is public at `/openapi.json` (describes the
interface; every operation still enforces auth). Agents should fetch the
spec first and derive endpoints from it — never guess paths.

Same Bearer token works on every `/api/...` route:

```bash
curl -s http://localhost:3001/api/accounts \
  -H "Authorization: Bearer $TOKEN"
```

Creating books entries (the write side MCP does not cover):

- `POST /api/journal` — balanced double-entry journal lines
- `POST /api/bills`, `POST /api/invoices` — with line items
- `GET /api/reports/trial-balance?start_date=...&end_date=...`

Role middleware enforces scope: `bookkeeper` tokens can write daily
books but not admin areas; `readonly` tokens can never write through
REST (their only POST is the read-only MCP endpoint).

---

## 3. Built-in AI insights (provider-side LLM)

The SPA's Settings → AI Insights configures a provider (Grok, Groq,
OpenAI, Anthropic, Gemini, Cloudflare Workers AI). Then:

- `POST /api/analytics/ai-insights {action, ...}` — canned insight runs
  (cash-flow narrative, overdue receivables, expense anomalies…)
- `POST /api/analytics/ai-query?question=...` — free-form Q&A; the LLM
  calls the same 16 accounting tools internally (max 8 tool calls)

This path runs *inside* Slowbooks with your provider API key — best for
non-technical users. Use MCP/REST when the agent is yours.

---

## Operational guidance

- **Least privilege:** one token per agent, labeled by agent. Audit
  attribution stamps `token:<label>` on every row the agent touches.
- **Rate limits:** the AI query endpoints are rate-limited (10/min);
  REST + MCP follow the global limiter.
- **Offline/local:** point the AI provider at a local OpenAI-compatible
  server (e.g. Ollama/LM Studio) — the cloudflare/openai providers accept
  a custom worker/endpoint URL.
- **Safety:** MCP tools are read-only by construction; writes require a
  REST call with a role that allows it, and every write lands in the
  audit log with the token label attached.
