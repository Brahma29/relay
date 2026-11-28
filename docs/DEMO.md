# Demo runbook (about 3 minutes)

This follows the PRD §17 story: **capture → ask → remind → reply → follow up → escalate → "what's pending?"**.
Relay's demo clock uses absolute jumps, so every step below fires at the same point no matter when you record.

Dates assume you record on **Sat 28 Nov 2026**, so "Friday" is Fri 4 Dec and "Monday's meeting" is Mon 7 Dec.
If you record on another day, run `/relay reminders all` after scene 1 and shift the clock targets to match.

---

## Before recording (off camera, ~10 min)

1. **Two Slack accounts signed in side by side:** *Brahma* (desktop app) and *Rahul* (a browser window or
   incognito). Zoom Slack to about 125%.
2. **Relay is healthy:** DM Relay "hi" and expect an answer. If it doesn't answer, see [Troubleshooting](#troubleshooting).
3. **Clean slate (optional; wipes memory and keeps a backup):**
   ```bash
   scripts/reset_demo.sh relay-2
   ```
4. **Demo channel:** create `#launch`, then `/invite @Relay` and `/relay enable`.
5. **Snapshot the Sprite**, so you can reset in seconds between takes:
   ```bash
   sprite checkpoint create -s relay-2
   sprite checkpoint list -s relay-2     # note the id; restore with: sprite restore -s relay-2 <id>
   ```

---

## Scene 1: Relay captures what matters (≈40 s) · `#launch`

| Who | Type | Expect |
|---|---|---|
| Brahma | `@Rahul can you finish the client proposal for Acme by Friday? We need it before Monday's meeting.` | ✅ reaction (task tracked: owner Rahul, due Fri 4 Dec 17:00) |
| Rahul | `We should use Redis for event delivery.` | 📌 (proposed decision) |
| Brahma | `Actually let's go with Postgres LISTEN/NOTIFY instead, one less thing to run. Decided.` | 📌 (accepted, supersedes Redis) |
| Rahul | `lol this channel is busy today` | nothing. Relay stays quiet |

> 🎙 "Nobody filed a ticket or wrote a doc. Relay picked out the commitment, the owner, the deadline and the
> decision, and ignored the chit-chat."

## Scene 2: Ask with sources (≈40 s) · Brahma DMs Relay

| Ask | Expect |
|---|---|
| `What are we waiting for before Monday's meeting?` | Rahul's Acme proposal, due Fri 4 Dec, with a `[#id]` link to the original message |
| `What did we decide about event delivery, and has it changed?` | Postgres now; Redis was proposed first and superseded; why: one less thing to run |

Optional: `/relay show <task id>` shows the source quote, change log and the **4 scheduled reminders**.

## Scene 3: Follow-through (≈80 s)

| Step | Action | Expect |
|---|---|---|
| 1 | Brahma: `/relay clock 2026-12-03 18:00` | **Rahul** gets a DM: ⏰ *Heads-up: … is due Fri 04 Dec, 17:00. Requested by Brahma in #launch…* |
| 2 | **Rahul** replies to that DM: `I need one more day, I'll finish Saturday morning.` | Relay confirms the new deadline **Sat 5 Dec, 10:00** (the task stays open, reminders reschedule) |
| 3 | Brahma: `/relay clock 2026-12-05 11:00` | Rahul: 📌 *… is due now (Sat 05 Dec, 10:00)* |
| 4 | Brahma: `/relay clock 2026-12-06 11:00` | Rahul: ⚠️ *Follow-up: … isn't marked done yet* |
| 5 | Brahma: `/relay clock 2026-12-07 09:00`, then DMs Relay `What is still pending before the meeting?` | The proposal is still open; Rahul moved it to Saturday morning; the last follow-up was sent Sunday |
| 6 | Brahma: `/relay clock 2026-12-07 10:30` | **Brahma** gets 🔔 *FYI: … owned by Rahul … is still open. Rahul has already been reminded.* |

> 🎙 "The reminders are plain rules, not the LLM deciding. Relay checks the task is still open before every
> message, never sends a reminder twice, and Rahul just replies in plain English."

## Scene 4: Wrap (≈20 s)

- `/relay clock reset`
- Show the README or the architecture: one Fly Sprite, LLM key held in the Sprites gateway, Relay running as a
  Sprite service, CI/CD with automatic rollback, **33/33 evals**.

---

## Between takes

```bash
sprite restore -s relay-2 <checkpoint-id>     # back to the clean pre-demo state in about a second
```
If you don't restore, at least run `/relay clock reset`: the time offset persists and affects everything.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Relay doesn't answer | `sprite exec -s relay-2 -- curl -s localhost:8080/healthz` should show `"ok": true` |
| Not healthy | `sprite exec -s relay-2 -- tail -n 50 ~/relay.log`, then `sprite exec -s relay-2 -- sprite-env services restart relay` |
| Sprite is cold or unreachable | `sprite info -s relay-2`; check the cron-job.org job history; `curl https://relay-2-b63ae.sprites.app/healthz` wakes it |
| A bad deploy | `scripts/deploy.sh --rollback relay-2` |
| No ✅ on the first message | The mentioned person must be in the workspace; run `/relay sync` and post again |
| No reminder after a clock jump | `/relay reminders all` shows the scheduled times; jump past them |
