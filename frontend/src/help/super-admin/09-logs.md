# Logs

**Logs** is the single place for everything that happened on the platform. Only Super Admins see it.

## What is recorded

- **Audit** events: who did what. Sign-ins and failed sign-ins, 2FA, users and invitations, tenants, documents and approvals, document downloads (`document.downloaded`, `document.exported`, `documents.exported`), AI provider and settings changes, chat answers, integrations (`integration.called` for every lookup, with integration, operation and object; `integration.created`, `.updated`, `.deleted`, `.tested`; `chat.integrations`; `platform.integrations`), exports and imports.
- **System** events: what the platform did by itself or what went wrong. Document processing, indexing failures, LLM errors (also when the fallback answered: `chat.llm_failover`, warning, with the first model's error), retention purges, the choice of integration lookups (`integration.planned`, with model and tokens).

Each answer writes `chat.retrieved` (how its passages were found: searches, reranker, the passages chosen with their document and scores), `chat.answered` and `chat.checked`. Chat events carry **metadata only**: customer, model, tokens, times, documents and scores. Questions and answers are never written to the logs; integration lookups record which ticket, host, alert or user was read, never search words or results.

**Log reference** (in this guide) lists every action with its meaning and details.

## Find events

- **Period**, **type** (audit or system), **level** (info, warning, error), **tenant** and **action** filters. In the action list, `auth.*` selects a whole group.
- **Search** looks in user, target, action and IP.
- Click a row to see its details.
- **Export CSV** downloads the events matching the filters (up to 100,000 rows). Exports are themselves logged.

## Forward to a SIEM (syslog)

Click **Syslog forwarding**:

1. Turn on **Forward log events** and enter the collector **host** and **port**.
2. Choose **UDP** (514), **TCP** (514) or **TCP + TLS** (6514). With TLS, keep **Verify the collector's certificate** on unless the collector uses a self-signed certificate.
3. Click **Save and send test**. With TCP and TLS a failed connection is reported; UDP gives no confirmation, so check that the collector received the event.

Format: RFC 5424, with TCP framing by octet counting (RFC 6587). Facility *log audit* for audit events and *user* for system events; severity from the level. The structured data `[mentis@32473 kind level actor tenant tenant_name target ip]` (`tenant` is the customer's id, `tenant_name` its name when the event was written) is followed by the full event as JSON:

```
<110>1 2026-11-25T16:12:47.930Z mentis-host mentis - tenant.created [mentis@32473 kind="audit" level="info" actor="alex@example.com" tenant="…" tenant_name="-" target="Acme Bank" ip="10.0.0.5"] {"action":"tenant.created",…}
```

Events are sent in the background: an unreachable collector never slows Mentis down. If it stays down, events are dropped from forwarding (they are still in Logs). **Service status** shows a **Syslog forwarding** line with sent and dropped events and the last error.

## How long events are kept

See **Retention**.
