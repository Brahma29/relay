# Relay

**Your organization remembers. Your organization follows through.**

Relay is a Slack bot that turns everyday team conversation into **organizational memory**: decisions (with
history), knowledge, tasks, commitments and deadlines. It answers questions about that memory with links to the
original messages, and it **follows up** on commitments with reminders, without anyone having to write
documentation or file tickets.

Built for **Fly.io Hacksgiving 2026**. It runs on a single **Fly Sprite** and uses **Sprites connectors**,
**services** and **checkpoints**. The product spec is [ContextOS](prd.md).

> 🎥 **Demo:** [watch on Loom](https://www.loom.com/share/3d3c7f5cc5664ad8a2d464253067362b) · 📐 **Tech spec & decision log:** [docs/TECH_SPEC.md](docs/TECH_SPEC.md) ·
> ✅ **Evals:** [33/33](evals/RESULTS.md) · 🎬 **Demo runbook:** [docs/DEMO.md](docs/DEMO.md)

---

## The problem

Decisions get buried in threads. People forget what they promised. Nobody remembers *why* something was decided.
Managers spend their time chasing updates. Existing tools only work if someone writes things down, and nobody does.

## What Relay does

```
#product
  Brahma:  @Rahul can you finish the client proposal for Acme by Friday? We need it before Monday's meeting.
           ✅  ← Relay's reaction: task tracked (owner Rahul · project Acme · due Fri 17:00)
  Priya:   We should use Redis for event delivery.
           📌  ← decision recorded (proposed)
  Brahma:  Actually let's go with Postgres LISTEN/NOTIFY, one less thing to run.
           📌  ← decision recorded (accepted, supersedes the Redis proposal)

DM → Relay
  You:     What are we waiting for before Monday's meeting?
  Relay:   Rahul's Acme client proposal [#1], due Fri 4 Dec 17:00, still open.

Thursday, DM → Rahul
  Relay:   ⏰ Heads-up: Finish the client proposal for Acme [#1] is due Fri 04 Dec, 17:00.
           Requested by Brahma in #product (original message). Reply with done, a new date, or what's blocking you.
  Rahul:   I need one more day, I'll finish Saturday morning.
  Relay:   Updated [#1]: new deadline Sat 5 Dec, 10:00. I'll check in then.
```

| | Feature |
|---|---|
| 🧠 | **Captures memory automatically** from opt-in channels: facts, decisions (proposed, accepted or rejected, with rationale), tasks, commitments, events and deadlines |
| 🔁 | **Updates instead of duplicating**: "one more day" reschedules the existing task; a new decision **supersedes** the old one and keeps the history |
| 🎯 | **Quiet by default**: only confident tasks with a clear owner are tracked (✅); vague ones are stored as *unconfirmed* and never chased |
| 💬 | **Answers with sources**: every answer cites `[#id]` linking to the original Slack message, separates current from past decisions, and admits gaps |
| ✏️ | **Natural-language task management**: "mark it done", "move it to Monday", "remind Rahul tomorrow at 10", "cancel that follow-up", "remember that…" |
| ⏰ | **Follow-through**: reminder DMs before the deadline, at it, and after it, then escalation to the person who asked. All rule-based, deduplicated, and re-checked before sending |
| 🔍 | **Inspectable and correctable**: see the source, decision history, change log and reminder history of any memory; delete anything |

---

## Evaluation

**33/33 scenarios passed in two consecutive runs** against the real model (`claude-haiku-5.5`). Each scenario
starts from an empty database with the clock fixed at a known Wednesday, so "Friday" and "tomorrow" have one right answer.

| Category | What's tested | Passed |
|---|---|---|
| Extraction (18) | Commitments, deadlines with times, owners by name, proposed vs accepted decisions, rationale, supersession, completion, blockers, "one more day", no invented deadlines, small talk ignored, vague ideas not tracked, facts, dedup, events, prompt injection | 18/18 |
| Answering (9) | Cited current decision, why it changed, overdue work, one person's tasks, the PRD demo question, admits missing context, names the source, due this week, who is waiting on me | 9/9 |
| Actions (6) | Mark done, move a deadline, reply to a reminder, schedule a reminder for someone, cancel follow-ups, forget | 6/6 |

Full results: [evals/RESULTS.md](evals/RESULTS.md) · scenarios: [evals/scenarios.py](evals/scenarios.py) ·
run on the Sprite with `python -m evals`. Rules that don't need the LLM (reminder timing, dedup, retries, quiet hours,
history) are covered by the 28 offline tests.

---

## How it works

```
Slack ──Socket Mode──► SlackService ─► event handler / /relay commands
                                            │
              ┌─────────────────────────────┼──────────────────────────────┐
              ▼                             ▼                              ▼
     ExtractionWorker               AssistantService               ReminderScheduler
     (ordered, retried)             (PydanticAI agent,             (every 30s, demo-aware clock)
              │                      10 typed tools)                       │
              ▼                             │                              ▼
     ExtractionService                      │                      ReminderService
     (PydanticAI → typed Extraction)        │                      (policy, status re-check, DM)
              │                             │                              │
              └────► fixed rules ◄──────────┴──────────────────────────────┘
                     (gating · dedup · supersession · dates · audit)
                              │
                     SQLite on the Sprite disk  +  local embeddings (bge-small)
                              │
        LLM: Claude Haiku 5.5 via OpenRouter, through the Sprites connector gateway (no API key on the box)
```

**The core rule: the LLM proposes, plain code decides.**
- The **extractor** reads each message (with roster, recent context and related memories) and returns a
  Pydantic-validated `Extraction`.
- Plain code then decides what actually happens: tracked or unconfirmed, duplicate or new, update or supersede.
- The **assistant** answers through 10 typed tools. Invalid arguments are sent back to the model to fix, never
  written to the database.
- **Reminders** are fully rule-based (PRD §11): the LLM never decides when, or whether, a reminder is sent.

### The AI
| Component | Choice |
|---|---|
| Model | `anthropic/claude-haiku-5.5` via OpenRouter, about 0.05¢ per message |
| Agent framework | [PydanticAI](https://ai.pydantic.dev): typed tools, typed output, offline agent tests |
| Extraction output | `ToolOutput(Extraction)`: native JSON-schema mode dropped optional fields through OpenRouter (see the spec, D9) |
| Embeddings | `BAAI/bge-small-en-v1.5` via fastembed, running locally on the Sprite |
| Search | Brute-force cosine similarity (numpy) over SQLite blobs, plus structured filters |
| Prompt-injection posture | Slack text is wrapped as untrusted data; the extractor can only emit a schema; the tools touch memory only (no shell, files or env) |

### Built on Fly.io Sprites
| Sprites feature | How Relay uses it |
|---|---|
| **Sprite** (persistent Linux VM) | Runs the whole app; SQLite and the model cache live on the persistent disk |
| **Connectors / gateway** | OpenRouter key stored in Fly's gateway, so **no LLM key on the Sprite or in GitHub** |
| **Services** (`sprite-env services`) | Relay runs as a managed service with `--http-port 8080`, auto-started when the Sprite wakes |
| **Sprite URL** (org-private) | `/healthz` endpoint for wake-up and uptime checks |
| **Checkpoints** | `sprite checkpoint create` before demos and risky changes; restore in about a second |

---

## Using Relay in Slack

1. Invite the bot: `/invite @Relay`
2. Opt the channel in: `/relay enable`. Relay never reads channels it wasn't enabled in.
3. Optional: `/relay import 50` to learn from recent history.
4. Talk normally. Ask Relay things in a DM or by @mentioning it.

| Command | Does |
|---|---|
| `/relay enable` · `/relay disable` | Opt this channel in or out |
| `/relay import [N]` | Learn from the last N messages (default 50) |
| `/relay tasks [mine\|overdue\|all\|@person]` | Pending tasks and commitments |
| `/relay decisions` | Latest decisions |
| `/relay reminders [all]` | Upcoming and recently sent reminders |
| `/relay memory [query]` | Search memory (or show latest) |
| `/relay show <id>` | Source quote, decision history, change log, reminder history |
| `/relay forget <id>` | Delete a memory |
| `/relay clock [+1d\|+3h\|2026-12-03 18:00\|reset]` | **Demo clock**: jump time (relative or absolute) to fire reminders |
| `/relay sync` | Refresh the list of people |

**Reactions:** ✅ task tracked · 📌 decision recorded · 🔄 existing item updated · 👀 thinking

### Reminder policy (configurable)
| When | Who | Message |
|---|---|---|
| 24h before the deadline | Owner | ⏰ Heads-up |
| At the deadline | Owner | 📌 Reminder |
| 24h overdue | Owner | ⚠️ Follow-up |
| 48h overdue | Person who asked | 🔔 FYI escalation |

Reminders are recalculated whenever a task changes. Done, cancelled or deleted tasks cancel their reminders.
A reminder is claimed before sending (so it goes out once), the task status is checked again first, stale
reminders after downtime are skipped, and failed sends retry up to 3 times. Replying to a reminder ("done",
"Saturday morning", "blocked on legal") updates the task through the assistant.

---

## Run it yourself

### 1. Slack app
Create an app at <https://api.slack.com/apps> → **From a manifest** → paste [`slack-manifest.yml`](slack-manifest.yml).
Then:
- **Basic Information → App-Level Tokens:** create one with `connections:write` → `xapp-…`
- **Install to Workspace** → Bot User OAuth Token `xoxb-…`

### 2. Sprite + OpenRouter connector
```bash
curl https://sprites.dev/install.sh | bash && sprite login
sprite create --skip-console relay-2
```
In the Fly dashboard: **Sprites → Connectors → OpenRouter**, then allow your Sprite (name prefix or label).
The gateway URL is `https://api.sprites.dev/v1/gateway/openrouter/<connection-id>/v1`.

### 3. Configuration (on the Sprite)
```bash
sprite console -s relay-2
nano ~/.relay.env     # use an editor, so tokens never land in shell history
chmod 600 ~/.relay.env
```
```dotenv
SLACK_BOT_TOKEN=xoxb-...
SLACK_APP_TOKEN=xapp-...
LLM_BASE_URL=https://api.sprites.dev/v1/gateway/openrouter/<connection-id>/v1
LLM_API_KEY=unused
LLM_MODEL=anthropic/claude-haiku-5.5
RELAY_TZ=Asia/Kolkata
```
See [`.env.example`](.env.example). Optional settings:

| Variable | Default | Purpose |
|---|---|---|
| `LLM_MAX_TOKENS` | `2000` | Output cap (OpenRouter reserves credit for it up front) |
| `RELAY_TASK_CONFIDENCE` | `0.75` | Confidence needed to track a task |
| `RELAY_DEDUPE_SIMILARITY` | `0.93` | Cosine threshold for duplicates |
| `RELAY_DEFAULT_DUE_HOUR` | `17` | Time used for date-only deadlines |
| `RELAY_REMINDER_POLICY` | `-24h,0h,+24h` | Reminder offsets relative to the deadline |
| `RELAY_ESCALATE_AFTER_HOURS` | `48` | Escalate to the requester (`0` disables) |
| `RELAY_QUIET_HOURS` | _(off)_ | e.g. `22-8`: no reminders in that local window |
| `RELAY_DB` | `~/relay-data/relay.db` | SQLite path |

### 4. Deploy
```bash
scripts/deploy.sh relay-2              # deploy the current commit
scripts/deploy.sh --rollback relay-2   # switch back to the previous release
```
This is a release-based deploy, the same pattern as Capistrano or Kamal:
1. `git archive` builds one artifact containing exactly the commit.
2. The artifact is uploaded, and [`scripts/remote/release.sh`](scripts/remote/release.sh) runs on the Sprite.
3. That script unpacks it into `~/relay-app/releases/<sha>` and runs `uv sync --frozen`.
4. It switches the `current` symlink in one step and restarts the `relay` Sprite service.
5. It waits for `/healthz` to report Slack connected **on the new commit**.
6. If the new release is unhealthy, it **rolls back automatically** to the previous one.
7. The last 5 releases are kept.

### CI/CD
- **`.github/workflows/ci-cd.yml`:** on every push and PR it runs ruff, the format check and pytest. On `main` it
  then deploys to the Sprite named by the `SPRITE_NAME` repo variable.
- **Keep-alive:** an external uptime monitor ([cron-job.org](https://cron-job.org)) requests the public `/healthz`
  URL every minute. The request wakes the Sprite and auto-starts the service, and a 503 (Slack disconnected) sends an
  alert. The URL serves only `/healthz`, which holds no secrets.
- **Secrets:** GitHub needs only the `SPRITES_TOKEN` secret. Slack tokens stay on the Sprite; the LLM key stays in Fly's gateway.

---

## Development

```bash
uv sync                 # Python 3.13, locked dependencies
uv run pytest           # 28 offline tests: no network, no LLM
uv run ruff check . && uv run ruff format --check .
```
Tests build the real container with a deterministic fake embedder and PydanticAI's `FunctionModel`/`TestModel`.
`scripts/smoke_llm.py` runs the PRD demo conversation against the real model (run it on the Sprite).

```
app/
├── main.py · config.py · domain.py · container.py   entry point, settings, types, factory that wires everything
├── core/          Database (SQLite) · Clock (demo offset) · AsyncRunner · HealthServer
├── ai/            OpenRouter model factory · FastEmbed service
├── repositories/  memories · messages · channels · people · reminders (all writes audited)
├── services/      extraction · retrieval · reminders · assistant/ (agent, typed tools, deps) · prompts
└── slack/         SlackService · events · commands · worker · scheduler · gateway · formatting
```
The context engine (`services/`, `repositories/`) never imports anything from Slack.

---

## Scope and honesty

**Built:**
- Slack ingestion with channel opt-in
- Extraction of facts, decisions, tasks, commitments and events
- Updates, supersession and decision history
- Dedup and provenance
- Semantic plus structured retrieval
- Cited answers
- Natural-language task management
- Rule-based reminders and escalation in Slack
- Audit log
- Fly Sprite deployment with CI/CD and keep-alive

**Deliberately cut (time-boxed hackathon):**
- **Email escalation via AgentMail.** Relay escalates inside Slack instead.
- Private channels.
- An entity graph for customers, products, topics and aliases. People are Slack users; projects are tags.
- Multi-workspace support.
- Edited or deleted Slack messages.

**Known limits:**
- The 33-scenario eval set is small and single-language; real conversations are messier.
- Search is brute-force, fine up to about 50k memories.
- If the Sprite goes cold, Relay can be offline for up to one keep-alive interval (1 minute).

Every decision, with its alternatives and trade-offs, is in [docs/TECH_SPEC.md](docs/TECH_SPEC.md).

---

## Privacy and security

- Relay only reads channels someone explicitly enabled; private channels are not supported.
- Every memory links to its source message; every change, reminder and deletion is in the audit log.
- `/relay forget` deletes memories.
- No LLM key on the Sprite; Slack tokens in a `600` file; no listening ports except the org-private `/healthz`.
- Stored messages are treated as untrusted data and can't override Relay's instructions.
