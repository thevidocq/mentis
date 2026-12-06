# Log reference

Every event Mentis writes to **Logs** (and forwards to syslog), what it means and what its details hold. Use it to read an event, filter by action, or build a search in your SIEM.

## How to read an event

Each event has:

- **Time** (UTC), **type** and **level**. The type is *audit* (a person did something) or *system* (Mentis did something by itself, or something failed). The level is *info*, *warning* or *error*.
- **Action**: the event's name, `group.what` (`chat.answered`, `document.failed`). The action filter accepts a group with `*` (`chat.*`).
- **Actor**: the user's e-mail, when a person did it.
- **Tenant**: the customer it concerns, with its name at that time.
- **Target**: what it is about (a chat id, a document name, a user's e-mail).
- **IP**: the address of the request, when there is one.
- **Details**: the fields listed below for each action.

**Never in the logs:** questions, answers, passage text, search words of integrations, passwords, API keys, tokens. Chat events carry metadata only.

### Follow one answer

One question writes up to four events with the same **target** (the chat id), a few seconds apart:

1. `chat.search_planned`: the searches after the first one (when the planner was asked).
2. `chat.retrieved`: how the passages were found.
3. `chat.answered`: which model answered, in how long, with how many sources.
4. `chat.checked`: what the answer check found. In *warn* mode it comes after the answer, when level 2 is done.

`chat.retrieved` and `chat.answered` share the same `message_id`.

## API keys

Since 0.11.0. Every event written while a request is made with an API key (or an answer to a question asked with one is written) has `api_key` in its details: the key's `id`, `name` and `prefix`. Its actor is the key's creator.

| Action | Type, level | Meaning | Details |
| --- | --- | --- | --- |
| `api_key.created` | audit, info | A Tenant Admin or Super Admin made a key (the key itself is never logged) | `api_key`, `kind` (tenant or platform), `scopes`, `all_customers`, `customers`, `allowed_ips`, `expires_at` |
| `api_key.revoked` | audit, info | A key was revoked | `api_key`, `kind` |
| `api_key.denied` | audit, warning | A call with a known key was refused; the caller only got "Invalid API key." | `api_key`, `reason`: revoked, expired, suspended (its creator is disabled or changed role), address not allowed |

## Chat

| Action | Type, level | When | Details |
|---|---|---|---|
| `chat.retrieved` | system, info | The passages for an answer were chosen | See **Retrieval details** below |
| `chat.search_planned` | system, info or warning | The search planner read the first passages and searched for what was missing | `rounds` (model calls, at most 3); `searches` run; `added` passages; `catalog` (documents listed to the planner); `documents` (names of the documents searches were pointed at, since 0.8.1); the planner's `provider`, `provider_id`, `model`, `input_tokens`, `output_tokens`, `latency_ms` (its own time); `ms` (planning and searches); `status` (ok, error); `error` when it failed (the answer went on with the first passages; warning). Never the searches' text: they quote the question |
| `chat.answered` | audit, info | An answer was given (or *Not found*) | `message_id`; `status` (ok, not_found, error); `provider`, `provider_id`, `model`; `latency_ms` (the model's time); `answer_ms` (the time the user waited, search included); `passages` given to the model; `citations` used; `integration_calls`; `language` of the question (it, en…; empty when unsure); `input_tokens`, `output_tokens` |
| `chat.checked` | system, info or warning | The answer check ran | `mode` (off, warn, hide); `level2` (ok, pending, unavailable, off); `issues` shown; `kinds` (value, statement, uncited, no_citations, language…); `found_by` (1, 2); `soft` issues left to level 2; `documented_names` (a name found in the customer's other documents); `from_question` (a value the question gives); `rewritten` (hide mode wrote the answer again); `hidden`; `unchecked` statements; the checker's `provider`, `model`, tokens and `latency_ms`. Warning when an issue is shown |
| `chat.declined` | audit, warning | The AI model declined to answer the question (since 0.10.5): a request to bypass its rules, to obtain credentials... Not a fault of the provider; no other model is asked | `reason` (the provider and its stop reason, "refusal" or "content_filter") |
| `chat.error` | system, error | No answer could be written | `error` (the cause: model, embedding or index unavailable, index being rebuilt; "unexpected error while writing the answer" for a fault, its trace in the container log `mentis.chats`) |
| `chat.llm_failover` | system, warning | The fallback model answered | `answered_by`; `errors` of the first model |
| `chat.feedback` | audit, info | A user rated an answer | `value` (1, -1, empty = cleared) |
| `chat.general_knowledge` | audit, info | The Knowledge Base was turned on or off for a chat | `use_general` |
| `chat.integrations` | audit, info | Integrations (#) chosen for a chat | `integrations` |
| `chat.shared` | audit, info | A share link was created | `days` it lasts |
| `chat.share_viewed` | audit, info | A colleague opened a shared chat | `owner` |
| `chat.share_denied` | audit, warning | A shared chat was refused (no access to its customer, link closed) | |
| `chat.share_revoked` | audit, info | A share link was revoked | |

### Retrieval details (`chat.retrieved`)

How Mentis found the passages of one answer, step by step. All times are milliseconds.

| Field | Meaning |
|---|---|
| `message_id` | The answer (also in `chat.answered`) |
| `queries` | Searches made: 1 for a question; up to 3 for a follow-up (the follow-up, with the previous question, with the start of the previous answer) |
| `tenants`, `tenants_searched` | Customers in scope (Knowledge Base included), and those with documents in use |
| `limit`, `variety`, `min_score` | Passages per answer, variety setting (off, normal, high), similarity threshold of the search by meaning |
| `candidates_per_search` | Passages read by each search (at least the reranker's candidates) |
| `embed_ms` | Time to turn the queries into vectors (embedding service) |
| `by_meaning` | Distinct passages found by meaning (dense vectors) |
| `by_words` | Distinct passages found by words (BM25) |
| `by_both` | Found both ways |
| `fused` | Passages after merging the rankings (Reciprocal Rank Fusion) |
| `search_ms` | Time of the searches in the vector index |
| `reranker.state` | `ok`; `off` (not configured); `not used` (the planner's searches); `failed` (error, timeout or incomplete reply: the search order was kept; the cause is in the container log `mentis.reranker`); `nothing to read` |
| `reranker.read`, `reranker.ms`, `reranker.best` | Passages the reranker read, its time, its three best scores (0-1) |
| `chosen_by` | `rank` (the best ones) or `mmr` (relevant and different from each other, *variety*) |
| `chosen` | Passages chosen |
| `planner` | Whether the search planner ran (since 0.9.19): `mode` (automatic, always, off), `best` (the reranker's best score, null without it), `run` |
| `more` | The search planner: `rounds`, `searches`, `added` passages, `catalog`, `documents` (pointed at), `ms`, `planner_ms`, `planner` and `model`; `error` when it failed |
| `gaps` | The gap search (since 0.10.3): the draft said the documentation lacks something. One entry per round (at most 2 since 0.10.4): `searches` (one per such sentence not searched before, at most 3), `added` passages (the answer was written again when more than 0), `ms` |
| `completed` | Passages added to give a short document whole |
| `live` | Records read from integrations, numbered before the documents |
| `passages` | Passages given to the model |
| `total_ms` | Time of the whole search |
| `greeting` | A greeting: no passage was given to the model |
| `list` | One entry per passage, as numbered in the answer: `n`, `document`, `version`, `page`, `section`, `tenant`, `general` (Knowledge Base), `meaning` (similarity, 0 when found by words only), `words` (found by words), `rerank` (reranker score), `round` (the planner round that added it; empty for the first search), `chunk_id` |

Reading it: a passage the answer should have used but is missing from `list` was not found, by the first search nor by the planner's (`more.searches` 0: the planner found nothing missing) (look at `by_meaning`, `by_words`, `fused`); one in `list` with a low `rerank` was found but judged less relevant. `reranker.read` lower than `fused` means some found passages were never read by the reranker: raise **Reranker candidates** (Embedding page › Search) if the host allows.

## Documents

| Action | Type, level | When | Details |
|---|---|---|---|
| `document.uploaded` | audit, info | A file or a new version was uploaded | `version`, `size`, `sha256` |
| `document.upload_refused` | audit, warning | An upload was refused | `reason` (type, size, duplicate…), `sha256` |
| `document.link_added` | audit, info | A document was added from a web link | `url`, `version`, `check` |
| `document.link_refused` | audit, warning | A link was refused | `reason` |
| `document.link_updated` | audit, info | The link's check setting changed | `check` |
| `document.link_checked` | audit, info | A link was checked by hand | `result`, `error` |
| `document.link_changed` | system or audit, info | The page behind a link changed: a new version | `url`, `version` |
| `document.processed` | system, info | A version was read and indexed | `version`, `pages`, `ocr_pages` (pages read by OCR), `approval` |
| `document.failed` | system, error | A version could not be read or indexed | `version`, `cause`, `error` |
| `document.interrupted` | system, error | Processing stopped (worker restarted) | `version` |
| `document.retry` | audit, info | Processing started again by hand | `version` |
| `document.stopped` | audit, info | Processing stopped by hand | `version` |
| `document.version_approved`, `document.version_rejected`, `document.version_restored` | audit, info | Approval, rejection, or a former version put back in use | the version |
| `document.version_deleted` | audit, warning | One version deleted | `version` |
| `document.deleted` | audit, warning | A document deleted | |
| `document.renamed` | audit, info | A document renamed | `from` |
| `document.written` | audit, info | A document written in Mentis was published (its first version) | `version`, `size`, `category` (never the content) |
| `document.edited` | audit, info | The next version of a written document was published | `version`, `size`, `renamed_from` when the title changed (never the content) |
| `document.draft_saved`, `document.draft_deleted` | audit, info | A draft saved or discarded (target: its title) | `document` when it is the next version of one (never the content) |
| `document.category_changed` | audit, info | A document's category changed | `category` (before, after) |
| `document.downloaded` | audit, info | The original file downloaded | `version` |
| `document.exported` | audit, info | The text read exported | `format`, `version` |
| `documents.exported` | audit, info | Several documents exported | `documents`, `format`, `not_included` |
| `document.test_question` | audit, info | *Test a question* used | `version` |
| `document.test_question_failed` | system, error | *Test a question* failed | `error` |
| `documents.reprocess_requested` | audit, info | *Reprocess all documents* started | |
| `documents.reprocessed` | system, info or warning | Reprocessing finished | `versions`, `failed`, `stale_points` |

## Index and embeddings

| Action | Type, level | When | Details |
|---|---|---|---|
| `index.reindex_requested` | audit, info | *Reindex everything* or *Index the missing documents* started | `missing_only` |
| `index.reindexed` | system, info | The reindex finished | `model`, `versions`, `missing_only` |
| `index.reindex_incomplete` | system, warning or error | Some versions could not be indexed | `missing` (list), `in_use` (error when one of them is in use: answers pause) |
| `index.reindex_failed` | system, error | The reindex stopped | `error` |
| `platform.embedding_updated` | audit, info or warning | The embedding service changed | `url`, `model`, `api_key_changed` |
| `platform.search_updated` | audit | Passages read per answer or reranker candidates changed (Embedding page › Search) | `before`, `after` |

## Integrations

| Action | Type, level | When | Details |
|---|---|---|---|
| `integration.called` | audit, info or error | One lookup in a customer's tool (ticket, host, alert, user) | integration, operation, object (identifiers only, never search words); `ok`, `cause`, `records`, `requests`, `latency_ms` |
| `integration.planned` | system, info | The model chose the lookups for a question | `mode`, `provider`, `model`, `calls`, `rounds`, tokens, `latency_ms` |
| `integration.tools_unavailable` | system, warning | The model could not plan lookups | `provider`, `cause` |
| `integration.created`, `integration.updated`, `integration.deleted` | audit, info | A customer's integration changed | `name`, `plugin`, `changed` |
| `integration.tested` | audit, info or warning | *Test* on an integration | `plugin`, `ok`, `detail` |
| `platform.integrations` | audit, info or warning | Integration types enabled or disabled, private networks allowed | `enabled`, `disabled`, `allow_private` |
| `tenant.integration_mode` | audit, info | How a customer's lookups are chosen | `from`, `to` |

## AI providers

| Action | Type, level | When | Details |
|---|---|---|---|
| `llm.provider_created`, `llm.provider_updated` | audit, info | An AI provider added or changed | `kind`, `model`, `role` |
| `llm.provider_deleted` | audit, warning | An AI provider removed | |
| `llm.provider_default` | audit, info | The default model for a role changed | `role` |
| `tenant.llm_updated` | audit, info | A customer's models or answer check changed | `provider_id`, `fallback_id`, `checker_id`, `answer_check`, `check_max_tokens` |

## Users and sign-in

| Action | Type, level | When | Details |
|---|---|---|---|
| `auth.login.success` | audit, info | Signed in | `mfa` |
| `auth.login.failed` | audit, warning | Wrong e-mail or password | `reason` |
| `auth.login.blocked` | audit, warning | Too many attempts: the account is locked for a while | |
| `auth.logout` | audit, info | Signed out | |
| `auth.mfa.enrolled` | audit, info | Two-factor authentication set up | |
| `auth.mfa.failed` | audit, warning | Wrong 2FA code | `reason` |
| `auth.password.changed`, `auth.password.change_failed` | audit, info / warning | Password changed, or the current one was wrong | |
| `auth.password.reset_requested` | audit, warning | *Forgot password* used | `sent`, `reason` |
| `auth.password.reset` | audit, warning | Password set from a reset link | `by_admin` |
| `auth.mfa.reset_by_operator`, `auth.unlocked_by_operator` | audit, info | 2FA reset or account unlocked from the server command line | |
| `user.invited`, `user.invitation_accepted`, `user.invitation_revoked` | audit, info | Invitations | `role`, `tenants`, `all_tenants`, `email_sent` |
| `user.updated` | audit, info | A user's name, role, customers or state changed | the fields changed |
| `user.deleted` | audit, warning | A user deleted | |
| `user.unlocked`, `user.mfa_reset` | audit, info | Unlocked, or 2FA reset, by an administrator | |
| `user.mfa_required`, `user.mfa_disabled` | audit, info | 2FA made compulsory or optional for a user | |
| `user.password_reset_link` | audit, warning | An administrator created a reset link | `email_sent` |

## Customers and platform

| Action | Type, level | When | Details |
|---|---|---|---|
| `tenant.created`, `tenant.updated` | audit, info | A customer created or changed | the fields changed |
| `tenant.deleted` | audit, warning | A customer deleted | |
| `setup.completed` | audit, info | The first Super Admin was created | `via` |
| `platform.smtp_updated` | audit, info | E-mail settings changed | `fields` (never the password) |
| `platform.smtp_test_ok`, `platform.smtp_test_failed` | audit info / system error | Test e-mail sent, or failed | `error` |
| `platform.syslog_updated` | audit, info | Syslog forwarding changed | `enabled`, `host`, `port`, `protocol` |
| `platform.retention_updated` | audit, info | Retention changed | the new values |
| `retention.purged` | system, warning | Old chats, events, versions and orphan files removed | counts per kind |
| `config.exported` | audit, info | Configuration exported (secrets never included) | |
| `config.imported` | audit, warning | Configuration imported | `changes` |
| `logs.exported` | audit, info | Logs exported to CSV | `rows` |

## Container logs (server)

Technical messages, not in **Logs**: read them on the server with `docker compose logs api worker` (add `-f` to follow). Each line starts with its source:

| Source | What it writes |
|---|---|
| `mentis.retrieval` | One line per search: customers, found by meaning / by words, fused, reranker state, chosen, completed, passages, time (the summary of `chat.retrieved`) |
| `mentis.search` | One line per question the planner read: rounds, searches, passages added, time; why it failed |
| `mentis.reranker` | Why the reranker was not used (timeout, error, incomplete reply) |
| `mentis.embeddings` | Embedding batches retried or split after a timeout |
| `mentis.answer` | Answers cut by the token limit, failed rewrites |
| `mentis.answer_check` | Level 2 per group: statements read, rejected, tokens, time; why a check was unavailable |
| `mentis.llm` | Provider errors and retries |
| `mentis.worker`, `mentis.documents`, `mentis.versions`, `mentis.links` | Document processing, approvals, link checks |
| `mentis.integrations`, `mentis.connectors` | Integration lookups and plugin errors |
| `mentis.retention`, `mentis.maintenance`, `mentis.sweep` | Scheduled clean-up |
| `mentis.syslog` | Forwarding errors |
| `mentis.errors` | Unexpected errors (with the trace) |
