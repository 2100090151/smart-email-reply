# System design

## What it must do

- Many users, each with their own Gmail and Outlook mailboxes and their own documents
- Draft replies from the user's documents, and flag what the documents don't cover
- Never send without a person's approval
- Never handle an email twice, send an approved reply twice by itself, or show one user's data to another

## Architecture

```mermaid
flowchart LR
  U[Browser: React] -->|session cookie| API[FastAPI]
  API --> DB[(Postgres or SQLite)]
  W[Mailbox worker] --> DB
  W --> A[LangGraph agent]
  API -->|approve, rewrite, discard| A
  A --> CP[(Agent checkpoints)]
  A --> R[Document search]
  R --> DB
  A --> LLM[AI model]
  W -->|read| M[Gmail API / Microsoft Graph]
  A -->|send after approval| M
```

It is one deployable service with clear module borders. That suits a first release, and the worker can be split out later without rewriting it.

## The agent

```mermaid
stateDiagram-v2
  [*] --> triage
  triage --> [*]: no reply needed
  triage --> retrieve
  retrieve --> grade
  grade --> retrieve: not enough, new query (max 3 searches)
  grade --> draft
  draft --> check
  check --> draft: unsupported claims (1 repair)
  check --> review
  review --> draft: user asks for a change
  review --> send: user approves
  review --> [*]: user discards
  send --> review: sending failed
  send --> [*]
```

| Step | What it decides |
|---|---|
| triage | Does a person expect an answer? What should be searched first? |
| retrieve | Finds the best 4 passages from this user's documents |
| grade | Drops irrelevant passages. Decides whether to search again with different words |
| draft | Writes the reply in the user's tone and the sender's language |
| check | Lists claims the passages don't support and questions left open |
| review | `interrupt()` saves the state and stops until the user decides |
| send | Plain code, no AI. Sends exactly the approved text |

**Why it is agentic RAG:** ordinary RAG searches once and answers with whatever it finds. Here the model judges its own search results, searches again when they fall short, and checks its own draft.

**Why LangGraph:** the approval can come days later and after a restart. A checkpointer stores the paused run, and `Command(resume=...)` continues it.

## Email states

`queued > processing > needs_review > sending > sent`, plus `skipped`, `discarded` and `failed`.

Each change is one conditional `UPDATE ... WHERE status = ...`. If two clicks or two workers race, only one succeeds.

## Data model

| Table | Purpose | Key rule |
|---|---|---|
| usage | AI drafts per user per day | one row per user and day |
| users | Account, tone, signature | unique Google ID |
| mailboxes | Connected inboxes, encrypted tokens | unique per user, provider and address |
| documents, chunks | Knowledge base | always filtered by user_id |
| emails | Incoming email, draft, sources, agent steps | unique (mailbox, provider ID) |

Checkpoints are deleted when a reply is sent, skipped or discarded, so email text isn't kept twice.

## Search

Documents are split by paragraph into passages. The score is 70% meaning (embeddings) and 30% keyword overlap, or keywords only when no embedding model is set. Scoring runs in memory for each user, which is simple and fine for hundreds of passages each.

## Security

| Risk | Protection |
|---|---|
| An email tells the AI to do something | The model has no tools and can't choose the recipient. Email text is marked as untrusted. A person approves the reply |
| Reply-To points somewhere unexpected | The review screen shows the real recipient and warns when it differs |
| Stolen database | Mailbox tokens are encrypted. Email text and documents are not, so use disk encryption too |
| Forged sign-in | OAuth state, PKCE, signed SameSite cookies |
| Cross-user access | Every query filters by user_id, covered by a test |
| Reply loops | No-reply addresses, automatic messages and mailing lists are skipped before the AI runs |
| Leaving | Disconnect or delete account removes the data and withdraws Gmail permission. Outlook users can also remove the app in their Microsoft account |

## When things fail

| Failure | Result |
|---|---|
| Mail service refuses a reply | Draft returns to review with the user's edits |
| Connection drops while sending | The app can't know whether it was sent, so it asks the user to check Sent. It never retries alone |
| Permission expires | The mailbox stops and the user is asked to reconnect |
| AI model fails | The email is marked failed, with a Try again button |
| App restarts | Drafting restarts. Interrupted sends are flagged, never repeated |

## Scaling

| When | Change |
|---|---|
| More than one web server | Run web servers with `RUN_WORKER=false` and one worker process with it on. "Check for new email" then waits for the next timer round |
| Hundreds of mailboxes | Replace polling with Gmail push (Pub/Sub) and Microsoft Graph subscriptions, feeding a queue |
| Thousands of passages per user | Move embeddings to a pgvector column with an HNSW index |
| Rising AI cost | Lower `DAILY_DRAFTS_PER_USER` or `AI_EFFORT`. Skipped mail already costs nothing |

## Not included yet

- Attachments, and earlier messages that aren't quoted in the email
- Billing and an admin page
- Privacy policy and home pages, which Google needs for verification
- Database migrations (add Alembic before the first schema change in production)
- Automatic deletion of old emails
