# Relay — Technical Spec

**Product:** ContextOS (Slack bot name: **Relay**) · **Event:** Fly.io Hacksgiving 2026 · **Status:** Context engine live on a Fly Sprite · **Last updated:** 2026-11-28

> Written using the **Monkey First** principle (Astro Teller, Google X): if the goal is a monkey reciting
> Shakespeare on a pedestal, train the monkey first. The pedestal is easy and teaches you nothing. Every
> decision below is tagged 🐒 **monkey** (the hard, uncertain thing the product lives or dies on) or
> 🧱 **pedestal** (necessary, well-understood plumbing we deliberately kept boring).

---

## 1. TL;DR

Relay watches opt-in Slack channels and turns conversation into **structured, cited organizational memory**:
facts, decisions (with history), tasks and commitments (with owners and deadlines). It answers questions about
that memory in Slack. It is one Python process on one Fly Sprite: Slack Socket Mode in, SQLite on the Sprite's
persistent disk, local embeddings, and Claude Haiku 5.5 via OpenRouter through the Sprites connector gateway.

The core rule of the design: **the LLM proposes, deterministic code decides.**

---

## 2. The monkey and the pedestals

### 🐒 The monkey (what makes or breaks Relay)

> **Turn messy, informal Slack chatter into memory that is correct enough to trust, then answer from it
> with sources.**

Concretely, the monkey is five sub-problems, all LLM-shaped and all uncertain at the start:

| # | Monkey sub-problem | Why it's hard |
|---|---|---|
| M1 | **Extraction precision.** "lol nice weather" → nothing; "Rahul, can you finish X by Friday?" → task | Over-extraction makes Relay noise; under-extraction makes it useless |
| M2 | **Updates, not duplicates.** "I need one more day, Saturday morning" must change the *existing* task | LLMs prefer to create new items; duplicates destroy trust |
| M3 | **History, not overwrite.** "Actually, Postgres instead of Redis" must supersede, keeping the old decision | The PRD's "why did we decide X" depends on it |
| M4 | **Time.** "Friday", "EOD", "one more day" → correct timestamps in the team's timezone | Relative dates are the most common extraction error |
| M5 | **Grounded answers.** Answers must come from memory, cite sources, and admit gaps | Hallucinated organizational facts are worse than no answer |

### 🧱 The pedestals (deliberately boring)

Slack plumbing, persistence, deployment, CI/CD, secrets, config, formatting. Each pedestal decision below picks
the option with the **fewest moving parts**, so time goes to the monkey.

### How we trained the monkey first

| Order | What we did | Evidence |
|---|---|---|
| 1 | Before writing any app code, `PREFLIGHT.md` §2 ran the extraction prompt on the PRD demo message against the real model | Owner, date and kind came back correct |
| 2 | Built extraction + deterministic apply *before* any Slack UI polish | `tests/test_extraction.py` |
| 3 | Live smoke test (`scripts/smoke_llm.py`) on the full PRD §17 conversation after every engine change | Caught M4 bugs (17:00 default for "morning"; stale "by Friday" in content) and M2 regression (see D9) |
| 4 | When M2 regressed after the PydanticAI migration, compared all three output modes live instead of guessing | Native output dropped fields; tool output correct in every run → D9 |

---

## 3. Goals and non-goals

**Goals (this build):** PRD P0 context-engine items: Slack ingestion, persistent messages, extraction, memory
storage, entity linking (people), semantic retrieval, context-aware answering, decision extraction and history,
task extraction and storage, deadlines, provenance, deployment on a Fly Sprite.

**Non-goals (this build):** email/AgentMail (dropped 2026-11-28), web dashboard, private channels, multiple
workspaces, entity graph for customers/products/topics, graph visualization. **Reminders** (PRD P0) are next,
not yet built (§9).

---

## 4. Architecture

```
Slack ──Socket Mode──► SlackService ─► SlackEventHandler / RelayCommandHandler
                                            │                      │
                                  ExtractionWorker (1 thread)   SlackFormatter
                                            │
            ┌───────────────── services/ (no Slack imports) ─────────────────┐
            │ ExtractionService ─► PydanticAI Agent (ToolOutput(Extraction))  │
            │ AssistantService  ─► PydanticAI Agent (7 typed tools)           │
            │ RetrievalService  (cosine search + task queries)                │
            └──────────────────────────────┬──────────────────────────────────┘
                     repositories/ (Memory, Message, Channel, People; all writes audited)
                                           │
              core/ Database (SQLite) · Clock (demo offset) · AsyncRunner     ai/ model factory · FastEmbed
```

Composition root: `app/container.py` builds every service; `app/main.py` only reads settings, builds and starts.
Full map: §11.

---

## 5. Decision log

Format: **Context → Decision → Alternatives → Why → Consequences → Revisit when.**

### 🐒 D1. The LLM proposes, code decides
- **Context:** M1–M3. An LLM writing straight to the database can't be audited, tested or kept consistent.
- **Decision:** The extractor returns a typed `Extraction` (list of `Item`s). `ExtractionService.apply` (plain
  Python) decides what happens: confidence and owner gating, dedup (cosine ≥ 0.93), supersession validity,
  status defaults, and owner validation against the roster.
- **Alternatives:** Let the LLM call write tools directly; let the LLM output SQL.
- **Why:** Testable offline (10 tests in `test_extraction.py`), auditable, and safe against prompt injection
  (the model can only emit the schema).
- **Consequences:** Prompt and apply rules must agree; changes to one need the smoke test.
- **Revisit when:** Never for the core; thresholds are tunable via env (`RELAY_TASK_CONFIDENCE`, `RELAY_DEDUPE_SIMILARITY`).

### 🐒 D2. Confidence gating: `open` vs `unconfirmed`
- **Context:** PRD FR-6: uncertain tasks must not trigger aggressive follow-up.
- **Decision:** A task or commitment is `open` (tracked, ✅ reaction) only if it has a known owner **and**
  confidence ≥ 0.75. Otherwise it is stored as `unconfirmed`: visible in queries, never chased.
- **Alternatives:** Ask for confirmation in-channel (noisy); drop uncertain items (loses information).
- **Why:** Quiet by default (PRD §5.6) without losing information.
- **Consequences:** Owners must be resolvable; this drove D14's "sync @mentioned users" fix.

### 🐒 D3. Supersession chain, never overwrite
- **Context:** M3, PRD FR-4/FR-13.
- **Decision:** A new decision with `supersedes_id` marks the old one `superseded` and links both ways
  (`supersedes_id` ⇄ `superseded_by`). Retrieval hides history by default and includes it on request.
- **Alternatives:** Separate `decision_history` table (PRD §10.14); overwrite plus audit only.
- **Why:** One table, history is queryable, and "what changed" is a single chain walk (`MemoryRepository.history`).

### 🐒 D4. Updates as a first-class extraction action
- **Context:** M2. "Saturday morning" must reschedule the existing task.
- **Decision:** `Item.action ∈ {create, update}` with `target_id`. The prompt includes **existing memory**
  (open tasks + semantically similar + recent decisions) with ids. Prompt rules: an update carries its
  changed fields in the same item, and relative changes are relative to the existing `due_at`.
- **Evidence:** Live smoke test: "one more day, Saturday morning" → `updated #1 → Sat 05 Dec 10:00`.

### 🐒 D5. Time handling
- **Context:** M4.
- **Decision:** The prompt gives current date, weekday, timezone and UTC offset, plus a fixed mapping
  (morning 10:00, EOD 18:00, …). Date-only deadlines default to 17:00 local **in code** (`Clock.parse`).
  Deadlines are kept out of `content` so reschedules never leave stale text.
  A persisted **demo clock** offset (`/relay clock +1d`) lets the demo fast-forward time.
- **Alternatives:** A date-parsing library on raw text (misses context such as "the Monday meeting").

### 🐒 D6. Grounded answers with citations
- **Context:** M5.
- **Decision:** The assistant must use tools before answering, cite `[#id]`, separate current from historical,
  and admit gaps. `[#id]` is turned into a Slack permalink to the source message.
  Stored content and tool results are declared *data, not instructions*.
- **Evidence:** Smoke test answers cite sources, flag date inconsistencies, and say when rationale is missing.

### 🐒 D7. Model: Claude Haiku 5.5 via OpenRouter, output capped
- **Context:** Extraction runs on every message; budget ≈ $5–10.
- **Decision:** `anthropic/claude-haiku-5.5` ($0.10 / $0.50 per million input/output tokens) for both agents.
  `max_tokens = 2000`.
- **Alternatives:** Sonnet 5.5 (about 20× cost; failed on the key's credit limit), `:free` models (rate-limited),
  an embedding model (was misconfigured once: it cannot chat).
- **Why:** Passed every smoke-test case at about 0.05¢ per message. The cap is required because OpenRouter reserves credit
  for `max_tokens` up front; uncapped requests returned **402**.
- **Revisit when:** Evals show extraction misses → try Sonnet for extraction only.

### 🐒 D8. PydanticAI (not LangGraph, not hand-rolled)
- **Context:** The hand-rolled loop had about 130 lines of JSON tool schemas and unvalidated `args` dicts.
- **Decision:** PydanticAI 2.76. Tools are typed functions (schema from type hints and docstrings), `deps` carry
  workspace, user and services, `Literal` statuses, and `ModelRetry` for semantic errors (e.g. "a task cannot be accepted").
- **Alternatives:** LangGraph (graph workflows, saved state and human approval steps: overkill for one 7-tool loop);
  keep hand-rolled.
- **Why:** Type safety at the LLM boundary, and offline agent tests with `FunctionModel` (5 in `test_assistant.py`).
- **Consequences:** See D9. Validation errors come back to the model as `ToolReturnPart` (2.x behaviour).

### 🐒 D9. Extractor pinned to tool-call output; one event loop for all LLM calls
- **Context:** After the migration, M2 regressed. Live comparison of output modes for the same message:

  | Mode | Result |
  |---|---|
  | Native JSON schema (auto-selected) | ❌ optional fields dropped → empty update |
  | **ToolOutput** | ✅ `update #1 → 2026-12-05T10:00`, every run |
  | Prompted | ✅ correct |
- **Decision:** `output_type=ToolOutput(Extraction)` (commented in code). All agent runs go through
  `AsyncRunner`: one background event loop, because `run_sync` starts a separate loop per thread and Slack runs
  handlers on many threads that share one async HTTP client.
- **Lesson:** "Typed" output doesn't mean the provider honours the schema. Verify the monkey live.

### 🧱 D10. Single process on a single Fly Sprite, run as a Sprite service
- **Decision:** One Python process: Slack adapter, extraction worker, reminder scheduler, retry loop, embeddings,
  agents. It runs as a **Sprite service** (`sprite-env services`, name `relay`, `--http-port 8080`) with a stdlib
  `/healthz` endpoint. An **external uptime monitor** (cron-job.org, every 1 min) requests the
  public `/healthz` URL, which wakes the Sprite and auto-starts the service, and alerts on a 503.
- **Alternatives:** API service + worker + queue (Redis), Fly Machines; tmux (used initially).
- **Why:** PRD §13.1 ("deployable in a single Sprite"). The Sprite gives a persistent disk, checkpoints and a private URL.
- **Correction (2026-11-28):** We first assumed the Socket Mode WebSocket would keep the Sprite awake and ran Relay
  in tmux. The Sprite (`relay`) went **cold** and could not be woken (its host timed out), and tmux has no autostart,
  so Relay was offline. Fix: a new Sprite `relay-2`, Relay as a managed service that auto-starts on HTTP wake, the
  keep-alive cron, and a deploy health check against `/healthz`.
- **Second correction (2026-11-28):** The keep-alive first ran as a GitHub Actions `schedule` (every 5 min). GitHub
  never fired it (scheduled runs are best-effort and often skipped on new repos), so `relay-2` also went cold. We
  replaced it with cron-job.org hitting the now-public `/healthz` URL every minute. Making the URL public is safe
  because port 8080 serves only `/healthz` (status, bot user id, revision, start time) and 404s everything else.
  The alternative, putting an org token in a third-party header, would hand out control of the whole Sprites org.
- **Consequences:** A cold Sprite costs at most one cron interval of downtime. Slack events sent while Relay is
  disconnected may be missed (Socket Mode doesn't queue indefinitely).

### 🧱 D11. Own Slack app in Socket Mode (not the Fly Slack Bot connector)
- **Decision:** Our own app named **Relay** (manifest in `PREFLIGHT.md`), Socket Mode, slash command `/relay`.
- **Alternatives:** Fly *Slack (Bot)* connector (Fly's app: can't be named Relay, no `/relay`, events go to Fly);
  *Slack (User)* connector (acts as you, sees everything; violates PRD §7.2); Events API (needs a public URL
  and signature checking).
- **Why:** Instant events, our name and command, no public endpoint, nothing to verify.

### 🧱 D12. OpenRouter through the Sprites connector gateway
- **Decision:** `OpenRouterProvider(base_url=https://api.sprites.dev/v1/gateway/openrouter/<id>/v1)`.
  Note: `/v1`, not `/api/v1` (404).
- **Why:** The API key lives in Fly's gateway; **no LLM key exists on the Sprite or in GitHub.**

### 🧱 D13. SQLite + brute-force cosine + local embeddings
- **Decision:** SQLite (WAL) on the Sprite disk. Embeddings: `fastembed` `BAAI/bge-small-en-v1.5` (384-d,
  about 70 MB, local). Similarity: numpy dot product over normalised vectors loaded per query.
- **Alternatives:** sqlite-vec (extension install), Pinecone/Neon/Supabase connectors (extra service),
  OpenAI embeddings via connector (cost and dependency).
- **Why:** Zero setup and zero cost; fast enough below about 50k memories.
- **Revisit when:** Memory count grows past about 50k, or search latency exceeds about 200 ms → sqlite-vec.

### 🧱 D14. Data model: 6 tables, one `memories` table
- **Decision:** `channels`, `users`, `messages`, `memories`, `audit_log`, `settings`. Facts, decisions,
  tasks, commitments and events share `memories` with a `kind` column. People = Slack users; projects = a
  normalized text tag (the LLM is shown existing names to reuse).
- **Alternatives:** The PRD's 14 tables including entities and relationship tables.
- **Why:** Same behaviour for the demo at a fraction of the code. Every memory has `source_message_id` (provenance).
- **Consequences:** No customer/product/topic entities, aliases or relationship graph (PRD FR-3 partial).
  Unknown users are synced on demand, including every `<@mention>` (fix for the "no owner → no ✅" bug).

### 🧱 D15. Ordered extraction: one worker thread + retry sweep
- **Decision:** `ExtractionWorker` uses a single-thread pool, so each message sees memories created by earlier
  ones (dedup and supersession stay correct). Failures stay unprocessed; a sweep retries every 120 s, up to 3 attempts.
  Dedup of Slack resends: `UNIQUE(workspace_id, channel_id, ts)`.

### 🧱 D16. Service classes + one factory (no DI framework)
- **Decision:** Plain classes with constructor injection; `container.py` is the only place that wires them.
  Layers: `core` → `repositories` → `services` → `slack`. The engine never imports Slack.
- **Alternatives:** Module-level functions and globals (previous version); a DI framework.
- **Why:** Testable without patching (tests build the real container with a fake embedder and
  `TestModel`/`FunctionModel`); a second chat app could reuse the engine.

### 🧱 D17. Tooling and delivery
- **Decision:** `uv` (`pyproject.toml` + `uv.lock`, Python 3.13, the same versions everywhere), ruff, pytest.
  GitHub Actions: lint → format → shellcheck → tests → deploy (main only, one deploy at a time).
  **Release-based deploys** (Capistrano/Kamal pattern):
  1. `git archive <sha>` builds one artifact.
  2. The artifact is uploaded and `scripts/remote/release.sh` runs on the Sprite.
  3. That script unpacks to `releases/<sha>`, runs `uv sync --frozen`, switches the `current` symlink in one step
     and restarts the Sprite service.
  4. `/healthz` must report Slack connected on that exact revision, otherwise the script
     **rolls back automatically**. `deploy.sh --rollback` switches back manually. 5 releases are kept.
  - *History:* the first script uploaded files one by one and changed code in place. One failed upload left
    a half-written app, which led to this rewrite.
- **Secrets:** GitHub holds only `SPRITES_TOKEN`. Slack tokens live in `~/.relay.env` (600) on the Sprite.
  The LLM key lives only in the Fly gateway.

### 🧱 D18. Scope cuts
| Cut | Reason |
|---|---|
| Email / AgentMail | Product decision 2026-11-28: context engine first |
| Private channels | Privacy (PRD §14.2); needs extra scopes |
| Edits/deletes of Slack messages | MVP ignores `message_changed` |
| Thread replies on `/relay import` | Costs one API call per thread |
| Entity graph | §8; not needed for the demo story |

---

## 6. Security model

| Threat | Mitigation |
|---|---|
| Prompt injection in Slack messages | Messages are wrapped as untrusted `<message>`/`<context>` data; the extractor can only emit the `Extraction` schema; the assistant's tools touch memory only (no shell, files or env) |
| Agent changing the wrong item | Typed tool args, kind/status validation (`ModelRetry`), "ask if ambiguous" instruction, full audit log |
| Key exposure | LLM key never on the box (gateway); Slack tokens in a 600 file; logs contain no tokens (verified) |
| Network exposure | No listening ports; Sprite URL auth = `sprite` (org-private) |
| Over-collection | Channel opt-in only (`/relay enable`), public channels only, soft delete (`/relay forget`) |
| Trust boundary | Anyone with `sprite exec` (org members, `SPRITES_TOKEN` holders) can read `~/.relay.env`; checkpoints include it |

**Open cleanup:** `~/.relay.env.bak` and 2 history lines containing tokens on the Sprite (from setup); to delete.

---

## 7. Testing strategy

| Layer | What | Where |
|---|---|---|
| Deterministic engine | Dedup, gating, reschedule, supersession and history, retrieval filters, overdue via demo clock, schema rejects bad status | `tests/test_extraction.py` (10) |
| Agent wiring | Tool results → citations, invalid args returned to model, kind/status rule, create/forget, unknown person | `tests/test_assistant.py` (5, scripted `FunctionModel`) |
| The monkey, live | Full PRD §17 conversation + 3 questions against the real model through the gateway | `scripts/smoke_llm.py` (manual, about 1¢) |
| CI | ruff, format, pytest on every push/PR | `.github/workflows/ci-cd.yml` |
| The monkey, scored | 33 scenarios (18 extraction, 9 answering, 6 actions) against the real model, clock fixed at a known Wednesday. **33/33 in two consecutive runs** | `evals/` → `evals/RESULTS.md` |

---

## 8. Risks and known gaps

| Risk / gap | Impact | Mitigation / plan |
|---|---|---|
| Eval set is small (33) and single-language | Real-world precision is unknown | Grow the set with real transcripts; track pass rate per model |
| Sprite goes cold or its host fails | Bot silent until woken | Sprite service + `/healthz` + 1-min external keep-alive (D10). If a host is stuck, create a new Sprite and point `SPRITE_NAME` at it (happened once: `relay` → `relay-2`) |
| Bad release | Relay down or misbehaving | Automatic rollback on a failed health check; `scripts/deploy.sh --rollback` for releases that are healthy but wrong (tested both) |
| Low OpenRouter credit | Calls fail mid-demo | Top up about $5 |
| Entity graph absent | Multi-hop and customer/product questions weaker | Post-hackathon |
| Weekend-relative dates | "Friday" on a Saturday = next week; looks odd in the demo | Record the demo on a weekday or use `/relay clock` |
| Shallow health check | LLM/DB failures not caught at deploy | Add an LLM ping on startup |

---

## 9. What's next (in Monkey First order)

1. 🐒 **Evals** (about 1.5 h): 20–30 PRD §15.4 scenarios against the real model, with a scored pass rate. Measures the monkey.
2. 🐒 **Reminder engine** (about 2–3 h, PRD P0): `reminders` table, policy (due −24h / due / +24h), deterministic
   scheduler on `Clock`, status check before sending, Slack DM, reply → existing update path (D4).
   The monkey here is *timing and status correctness*; delivery is a pedestal.
3. 🧱 Demo seed script + Sprite checkpoint, README, recording.

---

## 10. Configuration

| Env var | Default | Purpose |
|---|---|---|
| `SLACK_BOT_TOKEN` / `SLACK_APP_TOKEN` | — | Slack app (required) |
| `LLM_BASE_URL` / `LLM_MODEL` | — | Gateway URL (`…/v1`) and model id (required) |
| `LLM_MAX_TOKENS` | 2000 | Output cap (avoids 402) |
| `RELAY_TZ` | UTC | Workspace timezone (`Asia/Kolkata` in prod) |
| `RELAY_DB` | `~/relay-data/relay.db` | SQLite path |
| `RELAY_TASK_CONFIDENCE` | 0.75 | Threshold for `open` vs `unconfirmed` |
| `RELAY_DEDUPE_SIMILARITY` | 0.93 | Cosine threshold for duplicates |
| `RELAY_DEFAULT_DUE_HOUR` | 17 | Time for date-only deadlines |

---

## 11. System map

**Learning from a message:**
`message event → ensure_people → MessageRepository.store (dedup) → ExtractionWorker → build_prompt (roster,
projects, existing memory, context) → Agent (ToolOutput) → apply (update | supersede | dedup | create with
gating) → audit → reaction ✅/📌/🔄`

**Answering:**
`DM/mention → store → 👀 → AssistantService (instructions + history) → tool loop (≤ 8 requests, typed args) →
linkify [#id] → post (stored as bot)`

**Data model:**
```
channels(ws, channel_id) · users(ws, user_id)
messages(id, UNIQUE ws+channel+ts, source, permalink, processed_at, attempts, error)
memories(id, kind, content, status, owner_id, creator_id, project, due_at, rationale, confidence,
         supersedes_id ⇄ superseded_by, source_message_id → messages, embedding, deleted_at)
audit_log(actor, action, target, before, after, source_message_id) · settings(key, value)
```

**Delivery:** `push main → lint, format, test → sprite auth → deploy.sh → uv sync --frozen → restart → health check`
