# Relay — Pre-flight Checklist (~60–75 min)

Goal: prove every external dependency works **before** writing app code.
Each section ends with a ✅/❌ decision. Fill in the Results table at the bottom as you go.

Placeholders used below:
- `$OR_GW` — OpenRouter gateway URL copied from the connector page (Sprites → Connectors → OpenRouter)
- `$SLACK_GW` — Slack (Bot) gateway URL copied from its connector page
- `$MODEL` — exact model ID from openrouter.ai/models

---

## 0. Accounts (10 min)

- [ ] Fly.io account (fly.io/app/sign-up). Switch to the Free plan ($5/mo usage) if the $1 trial looks tight.
- [ ] OpenRouter account with ~$10 credits (or plan to use managed credits via the connector).
- [ ] **A fresh Slack workspace just for the demo.** Don't use your company workspace.
- [ ] **A second Slack account** in that workspace to play "Rahul" (use a second email). The demo needs 2 humans.
- [ ] Channel `#relay-test` created.

---

## 1. Sprite basics (10 min)

```bash
curl https://sprites.dev/install.sh | bash
sprite login
sprite create relay
sprite console -s relay
```

Inside the Sprite:

```bash
python3 --version                 # need 3.11+
pip install fastembed slack_bolt openai pydantic   # installs cleanly?
python3 -c "from fastembed import TextEmbedding as T; m=T('BAAI/bge-small-en-v1.5'); print(len(list(m.embed(['hello']))[0]))"
# expect: 384. Note how long the model download took and how much RAM was used (free -m).
echo "persist-test $(date)" > ~/persist.txt
```

- [ ] Python 3.11+ ✅/❌
- [ ] fastembed works (384 dims) ✅/❌ → if ❌, fall back to embeddings through the OpenAI connector
- [ ] Later, after the Sprite has slept: `cat ~/persist.txt` still there ✅/❌

---

## 2. OpenRouter connector (10 min)

Dashboard: Sprites → Connectors → Add → **OpenRouter** → give the `relay` Sprite access (name prefix `relay` or the Sprite label).

Inside the Sprite:

```bash
curl -s https://api.sprites.dev/v1/gateway/list      # OpenRouter should appear; copy its URL as $OR_GW

# The gateway URL may map to openrouter.ai or to openrouter.ai/api/v1.
# Try both paths and see which returns 200:
curl -s $OR_GW/api/v1/chat/completions -H 'Content-Type: application/json' \
  -d '{"model":"'$MODEL'","messages":[{"role":"user","content":"Say OK"}]}'
curl -s $OR_GW/v1/chat/completions -H 'Content-Type: application/json' \
  -d '{"model":"'$MODEL'","messages":[{"role":"user","content":"Say OK"}]}'
```

**Python client test.** The OpenAI SDK always sends an Authorization header. Confirm the gateway tolerates it:

```python
from openai import OpenAI

c = OpenAI(base_url="<$OR_GW + working path prefix>", api_key="unused")
r = c.chat.completions.create(model="<MODEL>", messages=[{"role": "user", "content": "Say OK"}])
print(r.choices[0].message.content)
```

**Extraction smoke test.** This is the core skill the whole product depends on:

```python
import json, datetime

now = datetime.datetime.now().astimezone()
prompt = f"""Now is {now:%A %Y-%m-%d %H:%M %Z}. Users: U1=Brahma, U2=Rahul.
Extract tasks/decisions from this Slack message as JSON
{{"items":[{{"kind":"task|decision|fact","content":"","owner_id":null,"due_at":"ISO8601 or null","confidence":0.0}}]}}
Message from U1: "Rahul, can you finish the client proposal by Friday? We need it before the Monday meeting."
"""
r = c.chat.completions.create(
    model="<MODEL>", messages=[{"role": "user", "content": prompt}], response_format={"type": "json_object"}
)
print(json.loads(r.choices[0].message.content))
```

**Tool-calling test.** The Q&A agent depends on it:

```python
tools = [
    {
        "type": "function",
        "function": {
            "name": "list_tasks",
            "description": "List tasks",
            "parameters": {"type": "object", "properties": {"owner": {"type": "string"}}},
        },
    }
]
r = c.chat.completions.create(
    model="<MODEL>", tools=tools, messages=[{"role": "user", "content": "What is Rahul working on?"}]
)
print(r.choices[0].message.tool_calls)
```

- [ ] Gateway works with curl ✅/❌ (note the working path)
- [ ] OpenAI SDK works through the gateway ✅/❌ → if ❌, use `httpx` directly
- [ ] JSON mode returns valid JSON, owner=U2, due_at = this Friday ✅/❌
- [ ] Tool calls returned ✅/❌ → if ❌, pick a different model
- [ ] (Optional) `$OR_GW/.../embeddings` works ✅/❌. Doesn't matter if fastembed works.

---

## 3. Slack (Bot) connector (15 min, strict timebox)

Dashboard: Connectors → **Slack (Bot)** → authorize into the demo workspace → give the `relay` Sprite access.

```bash
# -i shows the X-OAuth-Scopes header, which tells you which scopes you actually have
curl -si -X POST $SLACK_GW/auth.test | grep -iE 'x-oauth-scopes|"ok"|"user"|"bot_id"'
curl -s  -X POST $SLACK_GW/users.list | head -c 600
curl -s  -X POST $SLACK_GW/conversations.list -d 'types=public_channel' | head -c 600
```

In Slack, `/invite @<bot>` into `#relay-test`, post a message, then:

```bash
curl -s -X POST $SLACK_GW/conversations.history -d 'channel=<C_ID>&limit=5'
curl -s -X POST $SLACK_GW/chat.postMessage -d 'channel=<C_ID>&text=hello from Relay'
curl -s -X POST $SLACK_GW/reactions.add -d 'channel=<C_ID>&timestamp=<ts>&name=white_check_mark'
curl -s -X POST $SLACK_GW/chat.getPermalink -d 'channel=<C_ID>&message_ts=<ts>'
```

Questions to answer:

- [ ] **What is the bot's name in Slack?** If it's Fly's app name and you can't rename it to "Relay", that's a strong reason to use your own app.
- [ ] Scopes include `channels:history`, `chat:write`, `reactions:write`, `users:read`, `users:read.email`, `im:history`, `im:write`? ✅/❌
- [ ] **Does the connector deliver incoming events (messages, mentions, slash commands) to the Sprite?** Check the connector page and docs for "events", "webhook" or "socket". ✅/❌
- [ ] Does `conversations.history` get rate-limited if called every ~10s? ✅/❌

**Decision:**
- Events supported and the bot is named Relay → use the connector for everything and skip section 4.
- Otherwise → **do section 4** (your own app). Optionally keep the connector for outgoing calls only.

---

## 4. Your own Slack app "Relay" (15 min) — the likely path

api.slack.com/apps → **Create New App → From a manifest** → pick the demo workspace → paste:

```yaml
display_information:
  name: Relay
  description: Your team's memory. Remembers decisions, tracks commitments.
features:
  bot_user:
    display_name: Relay
    always_online: true
  app_home:
    messages_tab_enabled: true
    messages_tab_read_only_enabled: false
  slash_commands:
    - command: /relay
      description: Relay help, enable channel, tasks, memory
      usage_hint: "[help|enable|disable|tasks|memory|forget]"
      should_escape: false
oauth_config:
  scopes:
    bot:
      - app_mentions:read
      - channels:history
      - channels:read
      - chat:write
      - commands
      - im:history
      - im:read
      - im:write
      - reactions:write
      - users:read
      - users:read.email
settings:
  event_subscriptions:
    bot_events:
      - app_mention
      - message.channels
      - message.im
  interactivity:
    is_enabled: true
  socket_mode_enabled: true
  org_deploy_enabled: false
  token_rotation_enabled: false
```

The manifest is also in [`slack-manifest.yml`](slack-manifest.yml). Then:
1. **Basic Information → App-Level Tokens** → generate one with scope `connections:write`. That's `SLACK_APP_TOKEN` (`xapp-…`).
2. **Install to Workspace** → copy the Bot User OAuth Token. That's `SLACK_BOT_TOKEN` (`xoxb-…`).
3. Optional: upload an icon under Basic Information → Display Information.

On the Sprite, create the env file **with an editor**, so tokens never end up in shell history:

```bash
nano ~/.relay.env        # SLACK_BOT_TOKEN=xoxb-…  and  SLACK_APP_TOKEN=xapp-…  (don't swap them)
chmod 600 ~/.relay.env
```

`~/bolt_test.py`:

```python
import os
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

app = App(token=os.environ["SLACK_BOT_TOKEN"])


@app.event("message")
def on_message(event, say):
    print(
        "MSG",
        event.get("channel_type"),
        event.get("subtype"),
        event.get("user"),
        event.get("thread_ts"),
        event.get("text"),
        flush=True,
    )
    if event.get("channel_type") == "im" and not event.get("bot_id") and not event.get("subtype"):
        say(f"Relay here 👋 you said: {event.get('text')}")


@app.event("app_mention")
def on_mention(event, say):
    say(text="I'm listening.", thread_ts=event["ts"])


@app.command("/relay")
def on_cmd(ack, respond, command):
    ack()
    respond(f"/relay {command.get('text', '')} → ok (channel {command['channel_id']})")


SocketModeHandler(app, os.environ["SLACK_APP_TOKEN"]).start()
```

```bash
set -a; . ~/.relay.env; set +a; python3 ~/bolt_test.py
```

Test in Slack:
- [ ] DM Relay → it echoes ✅/❌
- [ ] `/invite @Relay` in `#relay-test`, post a normal message → `MSG channel …` printed (ingestion works) ✅/❌
- [ ] `@Relay hi` → replies in a thread ✅/❌
- [ ] Reply inside a thread → `thread_ts` is printed ✅/❌
- [ ] Edit a message → see `subtype=message_changed`. Note this; we'll ignore edits for the MVP.
- [ ] `/relay enable` → response shows the channel ID ✅/❌
- [ ] Message from the "Rahul" account in the channel → arrives with Rahul's user ID ✅/❌

---

## 5. Keeping Relay running on the Sprite (10 min) — the most important test

The bot must keep running after you close the console, and must come back after the Sprite sleeps.

- [ ] Check the Sprites docs for how to run a **persistent service / autostart** process (search for "services" in docs.fly.io/sprites, or run `sprite-env --help` inside the Sprite). Use that if it exists.
- [ ] Otherwise start the bot with `nohup python3 ~/bolt_test.py > ~/bot.log 2>&1 &` or inside `tmux`, then **exit the console**.
- [ ] Wait 10+ minutes without touching anything. DM Relay. Does it still answer? ✅/❌
  - Socket Mode keeps a TCP connection open, which should keep the Sprite awake. This test confirms it.
- [ ] If it went to sleep: does the process survive sleep and wake, or does it need restarting? Note what happens.

**If the bot doesn't survive:** switch to Events API mode. Slack sends events to the Sprite's public URL (port 8080), which wakes the Sprite. Bolt checks Slack's request signature for you. Same handlers, different adapter.

---

## 6. Checkpoint (2 min)

- [ ] Find the checkpoint command (`sprite-env --help` or the docs). Create a checkpoint and list it. You'll use this to snapshot the seeded demo state.

---

## Results

| Check | Result | Notes |
|---|---|---|
| Python 3.11+ / pip | | |
| fastembed (384 dims) | | |
| Disk survives sleep | | |
| OpenRouter gateway (curl) | | working path: |
| OpenAI SDK via gateway | | |
| JSON extraction correct | | model: |
| Tool calling | | |
| Slack Bot connector: incoming events? | | |
| Slack Bot connector: bot name | | |
| Own Relay app: DM / mention / channel / slash | | |
| Bot survives console exit + 10 min idle | | |
| Checkpoint works | | |

## Go / No-go

| If… | Then… |
|---|---|
| All ✅ with own app + OpenRouter connector | Start building: Socket Mode bot, OpenRouter via gateway, fastembed, SQLite |
| OpenRouter gateway ❌ | Put the OpenRouter key directly in `~/.relay.env` and move on. Don't burn time. |
| Bot doesn't survive idle | Events API on port 8080 instead of Socket Mode |
| Extraction quality poor | Try a stronger model now, before writing the pipeline |
| fastembed ❌ | Embeddings via the OpenAI connector, or OpenRouter if it passes them through |
