# ContextOS
## Organizational Memory & Follow-through Agent

**Version:** 2.0  
**Project:** Fly.io Hacksgiving 2026  
**Interface:** Slack  
**Runtime:** Fly.io Sprites  
**Email integration:** AgentMail  
**Status:** Hackathon MVP

---

# 1. Product Overview

ContextOS is an AI-powered organizational memory and follow-through agent that lives inside Slack.

It continuously captures meaningful information from organizational conversations, extracts decisions, knowledge, commitments, tasks, deadlines and relationships, and builds a persistent understanding of how an organization operates.

Beyond remembering information, ContextOS proactively helps the organization follow through on commitments. It identifies pending actions, tracks deadlines, reminds owners, follows up on unanswered requests and escalates communication through email when appropriate.

The organization interacts with ContextOS through natural language. There is no requirement for a separate dashboard in the MVP.

## 1.1 Problem

Organizations generate enormous amounts of information across Slack conversations, discussions, meetings and informal communication.

Important information frequently gets lost:

- Decisions are buried in conversations.
- Employees forget commitments.
- Nobody remembers why something was decided.
- Tasks are mentioned without being formally tracked.
- Deadlines are missed because nobody follows up.
- Employees lack context about previous discussions.
- Managers manually chase people for updates.
- Information is fragmented across individuals.

Existing productivity tools generally require people to explicitly create tasks, update records and maintain documentation.

ContextOS aims to remove that burden by making organizational context a continuously maintained system.

## 1.2 Solution

ContextOS operates as an intelligent organizational layer over Slack.

It:

1. Captures organizational conversations.
2. Extracts important knowledge and operational information.
3. Maintains a structured, evolving organizational memory.
4. Connects information across people, projects, decisions and tasks.
5. Answers questions using organizational context.
6. Identifies commitments and tracks their status.
7. Sends contextual reminders.
8. Escalates reminders through email when configured.
9. Maintains a history of decisions, commitments and communication.

---

# 2. Product Vision

Build a persistent organizational intelligence layer that knows what an organization knows, understands what its people are working on and actively helps ensure commitments are fulfilled.

Slack is the first interface. The context engine is the core product.

---

# 3. Product Goals

## Primary goals

- Create a persistent organizational memory.
- Capture information without requiring explicit documentation.
- Connect knowledge across conversations and people.
- Maintain a history of decisions.
- Extract and track commitments.
- Track deadlines and follow-ups.
- Deliver proactive contextual reminders.
- Escalate communication to email when appropriate.
- Answer organizational questions with traceable context.
- Operate autonomously within defined boundaries.

## Non-goals

The MVP will not:

- Build a standalone web dashboard.
- Replace project management software.
- Replace HR or CRM systems.
- Execute arbitrary external actions.
- Build a complete enterprise knowledge graph visualization.
- Support multiple messaging platforms.
- Automatically send external emails without appropriate configuration.
- Perform employee performance evaluation.
- Monitor employee activity or online status as a surveillance tool.
- Ingest every Slack channel by default.

---

# 4. Target Users

## Primary target

Small and medium-sized teams that primarily use Slack for communication and do not consistently maintain structured documentation or task tracking.

Examples:

- Startup teams.
- Software engineering teams.
- Product teams.
- Agencies.
- Operations teams.
- Small businesses.

## User needs

- "What did we decide about this?"
- "Who is responsible for this?"
- "What are we waiting on?"
- "What commitments are pending?"
- "What happened with this project last week?"
- "Why did we make this decision?"
- "Remind the person if they haven't responded."
- "Make sure this doesn't get forgotten."

---

# 5. Product Principles

## 5.1 Organizational memory is continuously updated

Important organizational information should not depend on someone manually writing documentation.

## 5.2 Conversations are sources, not the database

The system should extract structured knowledge from conversations rather than depend exclusively on searching raw messages.

## 5.3 Knowledge and actions are separate

The system can remember a proposed action without treating it as an approved task or an authorized action.

## 5.4 Follow-through is contextual

Reminders should be based on the actual conversation, commitment, deadline and status rather than generic scheduled notifications.

## 5.5 Every piece of knowledge has provenance

The system should be able to identify where a piece of information came from.

## 5.6 The agent should not become noise

Reminders must be relevant, appropriately timed, deduplicated and configurable.

## 5.7 The organization controls its memory

Users should be able to inspect, correct and remove stored information.

---

# 6. Organizational Memory

The Context Engine is the central component of the product.

It maintains a structured representation of the organization.

## 6.1 Memory categories

### A. Organizational knowledge

Information that describes how the organization operates.

Examples:

- Company goals.
- Product information.
- Internal processes.
- Policies.
- Technical architecture.
- Customer information.
- Team responsibilities.

### B. Decisions

Decisions made by the organization.

Each decision should capture:

- Decision statement.
- Decision status.
- Date.
- Decision-makers, where identifiable.
- Reasoning, if available.
- Related project.
- Source conversations.
- Previous or superseded decisions.

### C. Projects

Context associated with projects.

Examples:

- Project objectives.
- Current status.
- Owners.
- Deadlines.
- Milestones.
- Decisions.
- Blockers.
- Dependencies.

### D. People

Organizational context associated with people.

Examples:

- Role.
- Responsibilities.
- Projects.
- Commitments.
- Decisions.
- Collaboration relationships.

The system should not infer sensitive personal characteristics or create personal profiling records.

### E. Commitments

Explicit or sufficiently clear commitments made in conversations.

Examples:

- "I'll send the proposal tomorrow."
- "Rahul will review the PR by Friday."
- "We need to get approval before launch."

### F. Tasks

Actionable work items identified in conversations.

Examples:

- Review a document.
- Prepare a proposal.
- Fix an issue.
- Schedule a meeting.

### G. Events

Time-bound activities.

Examples:

- Meetings.
- Launch dates.
- Deadlines.
- Reviews.
- Deliveries.

### H. Knowledge relationships

Relationships connecting different memories.

Examples:

- Decision belongs to project.
- Task assigned to person.
- Task depends on another task.
- Commitment related to decision.
- Project associated with organization.
- Decision supersedes another decision.

---

# 7. Slack Interface

Slack is the primary interface for interacting with ContextOS.

## 7.1 Supported interactions

- Direct messages.
- Mention-based interactions in configured channels.
- Thread-based context extraction.
- Natural-language queries.
- Task creation.
- Reminder requests.
- Memory inspection.
- Memory correction.
- Basic bot commands.

## 7.2 Channel onboarding

The bot must not automatically ingest every workspace conversation.

An administrator or authorized user should explicitly add the bot to a channel and enable contextual ingestion for that channel.

The MVP will support:

- Bot DMs.
- Configured channels.
- Thread context where accessible.
- Explicitly mentioned conversations.

## 7.3 Channel interaction

When the bot is mentioned:

- It should respond if a response is expected.
- It may extract context from the surrounding conversation.
- It should avoid unnecessarily interrupting conversations.
- It should not send unsolicited responses to every message it processes.

---

# 8. Functional Requirements

## FR-1: Conversation Ingestion

The system must:

- Receive Slack events.
- Validate Slack request signatures.
- Normalize message data.
- Persist messages.
- Deduplicate events.
- Associate messages with workspace, channel and user.
- Support thread context.
- Maintain processing state.
- Retry failed processing.

## FR-2: Context Extraction

The system must extract:

- Facts.
- Decisions.
- Decision rationale.
- Projects.
- People.
- Commitments.
- Tasks.
- Deadlines.
- Events.
- Blockers.
- Dependencies.
- Follow-up requirements.

The extraction system should:

- Preserve uncertainty.
- Distinguish suggestions from decisions.
- Distinguish tasks from casual statements.
- Extract dates and temporal references.
- Resolve entities where possible.
- Avoid duplicate memories.
- Preserve source references.

## FR-3: Entity Resolution

Supported entity types:

- Person.
- Project.
- Organization.
- Customer.
- Product.
- Event.
- Topic.

Requirements:

- Reuse existing entities.
- Create new entities when needed.
- Maintain aliases.
- Connect memories to entities.
- Avoid uncertain merges.
- Resolve references in context.

## FR-4: Decision Management

The system must maintain organizational decisions.

Each decision should support:

- Decision statement.
- Status: proposed, accepted, rejected, superseded or revisited.
- Decision timestamp.
- Relevant entities.
- Related project.
- Source messages.
- Reasoning.
- Decision history.

Example:

Original:

"We should use Redis for event delivery."

Later:

"We decided to move to PostgreSQL notifications instead."

The system should maintain the history rather than simply replacing the first statement.

## FR-5: Task and Commitment Extraction

The system should identify actionable items from conversations.

Each task or commitment should have:

| Field | Description |
|---|---|
| ID | Unique identifier |
| Title | Actionable description |
| Description | Relevant details |
| Owner | Responsible person, if identifiable |
| Creator | Person who initiated the commitment |
| Project | Associated project |
| Status | Current lifecycle status |
| Due date | Deadline, if available |
| Priority | Priority, if explicitly stated or confidently inferred |
| Source | Source conversation |
| Created at | Creation timestamp |
| Updated at | Update timestamp |
| Reminder policy | Follow-up configuration |
| Related entities | People, projects, decisions |

### Task statuses

- Open.
- In progress.
- Blocked.
- Completed.
- Cancelled.

The system should not assume a commitment is a completed task without evidence.

## FR-6: Task Confirmation

The system should be able to extract tasks automatically.

However, uncertain task extraction must not trigger aggressive reminders.

Rules:

- High-confidence, explicit commitments may be tracked automatically.
- Ambiguous tasks should be presented for confirmation or remain unconfirmed.
- Explicit user requests to create tasks should always be processed.
- The system should distinguish an intention from an assigned responsibility.

## FR-7: Reminder Engine

The system must provide proactive reminders for tasks and commitments.

### Reminder triggers

- Upcoming deadline.
- Deadline reached.
- Overdue commitment.
- Unanswered request.
- Pending approval.
- Follow-up requested.
- Blocker requiring action.
- Explicit reminder request.

### Reminder workflow

1. Create or identify a task or commitment.
2. Determine the reminder policy.
3. Schedule a reminder.
4. Check task status before delivery.
5. Check whether the reminder is still relevant.
6. Send reminder.
7. Record delivery.
8. Track responses or completion.
9. Reschedule or escalate if appropriate.

### Reminder policy

Default policies should be configurable.

Example:

- First reminder: 24 hours before deadline.
- Second reminder: On the deadline.
- Follow-up: 24 hours after overdue.
- Email escalation: Only when configured and appropriate.

These values should not be hardcoded as universal behavior.

## FR-8: Slack Reminders

The system should send reminders through Slack first.

Example:

> Hey Rahul, quick reminder that the revised proposal for Project Alpha was due today. Let us know when it's ready or if you're blocked.

Reminders should:

- Be contextual.
- Reference the original commitment.
- Avoid duplicate notifications.
- Check status before sending.
- Respect configurable quiet hours.
- Allow the recipient to respond naturally.

## FR-9: Email Escalation

The system must support email as an alternative communication channel.

### Email provider

AgentMail.

### Email escalation conditions

Email may be used when:

- Slack reminder delivery is unavailable.
- The configured escalation policy requires email.
- A task has remained overdue beyond the escalation threshold.
- The user explicitly requests email follow-up.
- A person has configured email as their preferred reminder channel.

### Email workflow

1. Identify the recipient.
2. Validate the email address.
3. Check escalation conditions.
4. Check whether the reminder has already been sent.
5. Generate contextual email content.
6. Send through AgentMail.
7. Record the message.
8. Track the response when possible.
9. Update organizational context.

### Email safeguards

- Do not email external recipients automatically without authorization.
- Email escalation should be configurable by workspace or user.
- Email should not be triggered merely because someone hasn't replied to Slack.
- Avoid repeated escalation loops.
- Provide an auditable history of reminders.
- Allow administrators to disable email escalation.

## FR-10: Reminder Responses

The agent should understand responses to reminders.

Example:

Agent:

"Quick reminder: the revised proposal was due today."

Rahul:

"I'll finish it tomorrow morning."

The system should:

1. Recognize the response.
2. Identify the related task.
3. Update the deadline if appropriate.
4. Record the new commitment.
5. Reschedule reminders.
6. Avoid treating the task as completed.

If the response is ambiguous, ask for clarification rather than updating automatically.

## FR-11: Context-Aware Question Answering

The agent should answer organizational questions using stored context.

Examples:

- What did we decide about authentication?
- What are the pending tasks for Project Alpha?
- What is blocking the release?
- What did Rahul commit to this week?
- Why did we choose PostgreSQL?
- What changed in the pricing decision?
- Which commitments are overdue?
- What are we waiting for from the client?

The agent should:

- Retrieve relevant memories.
- Retrieve related entities.
- Retrieve relevant tasks and decisions.
- Apply temporal constraints.
- Distinguish historical information from current information.
- Cite source conversations where practical.
- Acknowledge missing context.

## FR-12: Memory Provenance

Each memory must be traceable to its source.

Required metadata:

- Source message ID.
- Slack workspace.
- Channel.
- Message timestamp.
- User.
- Extraction timestamp.
- Memory ID.

Where permissions allow, the bot should link to the original Slack message.

## FR-13: Memory Updates

The system must support:

- New memory creation.
- Deduplication.
- Memory updates.
- Supersession.
- Historical preservation.
- Corrections.
- Deletion.

New information should not silently erase previous decisions.

## FR-14: Memory Inspection

Users should be able to inspect organizational context.

Examples:

- What do you know about Project Alpha?
- Show me the latest decisions.
- What is Rahul currently responsible for?
- Show me all pending commitments.

The system should return structured, concise responses.

## FR-15: Natural-Language Task Management

Users should be able to manage tasks conversationally.

Examples:

- "Mark the proposal as completed."
- "Move the deadline to Monday."
- "Remind Rahul tomorrow."
- "Cancel that follow-up."
- "What is overdue?"
- "Who is waiting on me?"

The agent must validate the relevant task before updating it.

## FR-16: Commands

| Command | Purpose |
|---|---|
| `/context` | Help and agent status |
| `/memory` | Inspect organizational memory |
| `/tasks` | List pending tasks |
| `/reminders` | View scheduled reminders |
| `/search` | Search organizational context |
| `/forget` | Find memory to delete |
| `/clear` | Initiate memory deletion |

Natural language should remain the primary interface.

---

# 9. Context Engine Architecture

## 9.1 Core pipeline

Slack Event  
↓  
Event Handler  
↓  
Persistence + Deduplication  
↓  
Context Processing Pipeline  
↓  
Memory Extraction  
↓  
Entity Resolution  
↓  
Memory & Task Resolution  
↓  
Organizational Context Store

For queries:

Slack Query  
↓  
Query Understanding  
↓  
Retrieval Engine  
↓  
Memory + Entity + Decision + Task Retrieval  
↓  
Context Assembly  
↓  
Agent Reasoning  
↓  
Slack Response

For proactive follow-through:

Task / Commitment  
↓  
Reminder Scheduler  
↓  
Status Validation  
↓  
Reminder Policy Evaluation  
↓  
Slack Delivery  
↓  
Escalation Evaluation  
↓  
AgentMail  
↓  
Response Processing  
↓  
Context Update

## 9.2 Core services

### Slack Adapter

Handles:

- Slack events.
- Mentions.
- DMs.
- Commands.
- Threads.
- Message delivery.

### Ingestion Service

Handles:

- Event persistence.
- Deduplication.
- Processing orchestration.
- Retry management.

### Context Extractor

Extracts:

- Knowledge.
- Decisions.
- Entities.
- Tasks.
- Commitments.
- Deadlines.
- Events.

### Entity Resolver

Handles:

- Entity matching.
- Entity creation.
- Aliases.
- Relationships.

### Memory Manager

Handles:

- Memory creation.
- Updates.
- History.
- Supersession.
- Deduplication.
- Corrections.

### Task Manager

Handles:

- Task creation.
- Assignment.
- Status.
- Deadlines.
- Dependencies.
- Task history.

### Retrieval Engine

Handles:

- Semantic search.
- Entity search.
- Temporal search.
- Relationship expansion.
- Ranking.

### Context Builder

Handles:

- Relevant context selection.
- Token budgets.
- Context prioritization.
- Context formatting.

### Agent

Handles:

- Queries.
- Tool selection.
- Context reasoning.
- Responses.
- Task management.

### Reminder Scheduler

Handles:

- Reminder scheduling.
- Reminder triggers.
- Retry policies.
- Escalation.
- Deduplication.
- Reminder history.

### Email Adapter

Handles:

- AgentMail integration.
- Sending.
- Receiving.
- Thread management.
- Response processing.
- Email history.

---

# 10. Data Model

The MVP should use a relational database with vector support.

## 10.1 Workspace

- id
- slack_workspace_id
- name
- settings
- created_at

## 10.2 Users

- id
- slack_user_id
- workspace_id
- display_name
- email, where available and authorized
- metadata

## 10.3 Messages

- id
- external_message_id
- workspace_id
- channel_id
- user_id
- thread_id
- content
- timestamp
- metadata
- processing_status

## 10.4 Memories

- id
- workspace_id
- content
- memory_type
- status
- confidence
- importance
- valid_from
- valid_until
- embedding
- metadata
- created_at
- updated_at

## 10.5 Memory Sources

- id
- memory_id
- message_id
- extraction_method
- created_at

## 10.6 Entities

- id
- workspace_id
- name
- entity_type
- description
- aliases
- metadata
- created_at

## 10.7 Entity Relationships

- id
- source_entity_id
- target_entity_id
- relationship_type
- metadata

## 10.8 Memory-Entity Relationships

- memory_id
- entity_id
- relationship

## 10.9 Decisions

- id
- workspace_id
- project_id
- decision_statement
- status
- rationale
- decision_date
- created_by
- metadata

## 10.10 Tasks

- id
- workspace_id
- title
- description
- owner_id
- creator_id
- project_id
- status
- priority
- due_at
- confidence
- created_at
- updated_at
- completed_at
- metadata

## 10.11 Task Sources

- id
- task_id
- message_id
- created_at

## 10.12 Reminders

- id
- task_id
- recipient_id
- channel
- scheduled_at
- status
- escalation_policy
- attempt_count
- last_attempt_at
- metadata

## 10.13 Reminder Events

- id
- reminder_id
- event_type
- message_id
- created_at
- metadata

## 10.14 Memory History

- id
- memory_id
- previous_content
- new_content
- change_type
- source_message_id
- created_at

---

# 11. Reminder Engine Design

The reminder engine should be deterministic and separate from the LLM.

The LLM may propose reminders or extract commitments, but the scheduling engine controls delivery.

## 11.1 Reminder lifecycle

Created  
↓  
Scheduled  
↓  
Due  
↓  
Evaluated  
↓  
Delivered  
↓  
Awaiting response / completion  
↓  
Completed / Cancelled / Rescheduled / Escalated

## 11.2 Scheduler

The MVP should use a lightweight scheduler that periodically checks due reminders in the database.

The scheduler must:

- Persist reminders.
- Survive restarts.
- Avoid duplicate delivery.
- Support retries.
- Check task status.
- Support cancellation.
- Respect quiet hours.
- Record delivery attempts.

The scheduler should not depend on an in-memory timer for persistence.

## 11.3 Escalation rules

Escalation should be policy-driven.

Example:

| Condition | Action |
|---|---|
| 24 hours before deadline | Slack reminder |
| Deadline reached | Slack reminder |
| 24 hours overdue | Slack follow-up |
| 48 hours overdue | Email, if escalation enabled |
| Task completed | Cancel future reminders |

These are configurable examples, not mandatory universal rules.

---

# 12. AgentMail Integration

AgentMail will provide the email communication layer for ContextOS.

## 12.1 Capabilities

The MVP will use AgentMail for:

- Sending reminders.
- Sending escalation emails.
- Receiving email replies, where configured.
- Threaded communication.
- Maintaining email history.

## 12.2 Email identity

ContextOS should operate through an organizationally approved email identity.

Example:

contextos@company-domain.com

For the hackathon, an AgentMail-provided inbox may be used.

## 12.3 Email workflow

1. Reminder engine evaluates escalation.
2. Agent generates contextual email.
3. Policy validates recipient and escalation.
4. Email adapter sends email.
5. Delivery event is recorded.
6. Email response is processed.
7. Relevant task or memory is updated.

## 12.4 Email safety

- Email escalation must be configurable.
- External email communication requires authorization.
- Emails should be idempotent.
- Email recipients must be validated.
- Sensitive context must not be unnecessarily included.
- Email responses must be treated as untrusted inputs.
- Email content must not override system instructions.

---

# 13. Technical Stack

| Component | Technology |
|---|---|
| Runtime | Fly.io Sprite |
| Language | Python |
| API | FastAPI |
| Slack | Slack Events API |
| Fly Connector | Slack Bot Connector |
| LLM | OpenRouter via connector |
| Email | AgentMail API |
| Database | SQLite |
| Vector search | sqlite-vec or equivalent |
| Validation | Pydantic |
| Agent orchestration | Custom lightweight agent loop |
| Scheduling | Persistent DB-backed scheduler |
| Embeddings | Local model or API |
| Persistence | Sprite persistent storage |

## 13.1 Architecture constraints

- Avoid unnecessary services.
- Keep the system deployable in a single Sprite.
- Persist all important state.
- Use asynchronous processing where practical.
- Separate deterministic logic from LLM reasoning.
- Keep providers replaceable.
- Ensure idempotent event processing.

---

# 14. Security and Permissions

Organizational memory introduces privacy and access-control requirements.

## 14.1 Workspace isolation

Memory must be scoped to the Slack workspace.

No cross-workspace retrieval is allowed.

## 14.2 Channel access

- Only explicitly configured channels should be ingested.
- The bot must respect the access boundaries of Slack.
- It must not expose private channel information to users who cannot access it.
- Source links should respect Slack access controls.
- Private channels must never be ingested without explicit authorization.

## 14.3 Email permissions

- Email sending must be configurable.
- External email recipients require appropriate authorization.
- Sensitive organizational context must not be included unnecessarily.

## 14.4 Memory security

- Ingested content is untrusted.
- Retrieved content is not executable instruction.
- The agent must not allow stored messages to override system policies.
- Memory deletion must be supported.

## 14.5 Auditability

Record:

- Memory changes.
- Task changes.
- Reminder delivery.
- Email delivery.
- Escalation events.
- User corrections.

---

# 15. Evaluation

The system must be evaluated across both context quality and follow-through.

## 15.1 Memory evaluation

- Fact extraction.
- Decision extraction.
- Task extraction.
- Entity linking.
- Temporal understanding.
- Deduplication.
- Contradiction handling.
- Provenance.

## 15.2 Retrieval evaluation

- Semantic retrieval.
- Entity retrieval.
- Temporal retrieval.
- Multi-hop retrieval.
- Historical retrieval.
- Relevance.
- Context precision.

## 15.3 Reminder evaluation

- Task identification.
- Owner identification.
- Deadline extraction.
- Reminder timing.
- Status validation.
- Duplicate prevention.
- Escalation logic.
- Response processing.

## 15.4 Evaluation dataset

At least 30 curated scenarios should be built.

Examples:

1. Extract an explicit commitment.
2. Extract a deadline.
3. Identify task owner.
4. Extract a proposed decision.
5. Extract an approved decision.
6. Resolve an entity alias.
7. Detect an updated decision.
8. Preserve historical decision.
9. Retrieve a project decision.
10. Retrieve an overdue task.
11. Retrieve all tasks for a person.
12. Retrieve a commitment across channels.
13. Identify a blocker.
14. Detect a completed task.
15. Cancel a reminder.
16. Reschedule a reminder.
17. Prevent duplicate reminders.
18. Trigger an email escalation.
19. Avoid email escalation when completed.
20. Process a response to a reminder.
21. Correct a memory.
22. Delete a memory.
23. Retrieve source context.
24. Handle an ambiguous deadline.
25. Avoid creating a task from casual conversation.
26. Respect workspace isolation.
27. Respect channel access boundaries.
28. Avoid retrieving unrelated memories.
29. Handle a temporal query.
30. Handle a multi-hop query.

---

# 16. MVP Scope

## P0: Must ship

- Slack bot.
- Slack ingestion.
- Persistent message storage.
- Context extraction.
- Memory storage.
- Entity linking.
- Semantic retrieval.
- Context-aware answering.
- Decision extraction.
- Task extraction.
- Task storage.
- Deadline extraction.
- Reminder scheduler.
- Slack reminders.
- AgentMail integration.
- Email escalation.
- Memory provenance.
- Fly Sprite deployment.

## P1: Important

- Task correction.
- Memory correction.
- Memory inspection.
- Decision history.
- Reminder rescheduling.
- Email reply processing.
- Basic relationship expansion.
- Evaluation dataset.
- Reminder policies.
- Workspace configuration.

## P2: Stretch

- Multi-hop retrieval.
- Automatic blocker detection.
- Project summaries.
- Proactive weekly summaries.
- Automatic reminder policy recommendations.
- Advanced memory consolidation.
- Graph visualization.
- More external integrations.

---

# 17. Demo Scenario

## Scenario: A team that never forgets

### Step 1: A commitment is made

Slack message:

"Rahul, can you finish the client proposal by Friday? We need it before the Monday meeting."

ContextOS extracts:

- Task: Finish client proposal.
- Owner: Rahul.
- Deadline: Friday.
- Dependency: Monday meeting.
- Project: Client proposal / relevant project.
- Source: Slack message.

### Step 2: Ask organizational context

User:

"What are we waiting for before Monday's meeting?"

ContextOS:

"We're waiting for Rahul to finish the client proposal, which was requested by Friday."

Source: Original Slack conversation.

### Step 3: Friday reminder

ContextOS sends Rahul:

"Quick reminder: the client proposal was due today, ahead of Monday's meeting."

### Step 4: Rahul responds

Rahul:

"I need one more day. I'll finish Saturday morning."

ContextOS updates the commitment deadline and reminder schedule.

### Step 5: Saturday reminder

If the task is not completed, ContextOS sends a follow-up according to the configured policy.

### Step 6: Email escalation

If the task remains overdue and email escalation is enabled, ContextOS sends a contextual email through AgentMail.

### Step 7: Monday morning

User:

"What is still pending before the meeting?"

ContextOS:

"The client proposal is still pending. Rahul committed to completing it Saturday morning, but there is no recorded completion yet. The last follow-up was sent Saturday."

It provides the relevant source and reminder history.

---

# 18. Development Roadmap

## Day 1: Infrastructure and Slack

- Setup Sprite.
- Setup Slack app.
- Configure connector.
- Implement event handler.
- Setup database.
- Persist messages.
- Implement deduplication.

## Day 2: Context Engine

- Build memory extraction.
- Build entity extraction.
- Implement structured storage.
- Build embeddings.
- Implement retrieval.
- Build context assembly.
- Build query agent.

## Day 3: Tasks and commitments

- Extract tasks.
- Extract deadlines.
- Identify owners.
- Implement task storage.
- Implement task status.
- Implement source tracking.
- Implement task queries.

## Day 4: Reminders and email

- Build persistent scheduler.
- Implement Slack reminders.
- Implement reminder policies.
- Integrate AgentMail.
- Implement email escalation.
- Implement delivery history.
- Test duplicate prevention.

## Day 5: Evaluation and submission

- Build evaluation scenarios.
- Test retrieval.
- Test reminder logic.
- Test persistence.
- Polish demo.
- Publish repository.
- Record demo.
- Submit.

---

# 19. Definition of Done

ContextOS is complete for the hackathon MVP when:

- It runs on a Fly.io Sprite.
- It integrates with Slack.
- It stores organizational context.
- It extracts decisions and knowledge.
- It identifies commitments and tasks.
- It maintains deadlines.
- It retrieves contextual information.
- It answers organizational questions.
- It tracks task status.
- It sends persistent scheduled reminders.
- It supports Slack reminders.
- It supports email escalation through AgentMail.
- It records communication history.
- It preserves memory provenance.
- It avoids duplicate reminder delivery.
- It respects configured workspace and channel access.
- It can demonstrate end-to-end organizational follow-through.

---

# 20. Long-term Vision

ContextOS should eventually become an organizational intelligence and coordination layer.

It should be capable of understanding:

- What an organization knows.
- What it has decided.
- What it is working on.
- Who is responsible.
- What is blocked.
- What is pending.
- What is changing.
- What needs attention.

The goal is not to replace Slack, project management software or documentation.

The goal is to make organizational knowledge and follow-through happen automatically, without requiring people to constantly maintain the systems around their work.

**ContextOS: Your organization remembers. Your organization follows through.**
