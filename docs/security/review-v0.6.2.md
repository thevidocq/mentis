# Security and accuracy review v0.6.2

Five parallel reviews of v0.6.2 (ingestion; embedding, index and retrieval; LLM answer path; answer check; authentication, authorization and API surface), each finding reproduced with a runnable proof, plus a triage of the failing test suite. The test environment had no Docker daemon: everything ran in-process (SQLite, in-memory Qdrant, fake embeddings and LLM), and level-2 bypasses were measured with an "oracle" checker that rejects every wrong statement it is shown. Fixed in the next release unless marked otherwise; each fix has a regression test (`tests/test_check_coverage.py`, `test_ingestion_limits.py`, `test_retrieval_review.py`, `test_llm_review.py`).

## Fixed

| ID | Severity | Finding | Fix |
|---|---|---|---|
| C-1 | Critical | **Code blocks were never checked**: commands, IPs and hashes in them reached the analyst with "Matches the sources". | Every code block is a unit at both levels, against its lead line's passages (else the answer's). |
| C-2 | Critical | The check and the chat disagreed on what a code block is: a "~~~" or indented fence was skipped by the check but shown as prose, so cited text with a wrong phone passed. | The check recognises blocks exactly as the chat renders them (three backticks at the start of a line; a table row starts and ends with "\|"). |
| C-3 | High | Table rows never reached level 2; an answer made only of a table got the badge with nothing checked. | Each row is a unit (header row an introduction); "Matches the sources" needs the checker to have read at least one statement. |
| C-4 | High | `#` headings without a citation were dropped by both levels. | Checked like bold headings (values against their items' passages; level 2 as an introduction). |
| C-5 | High | Short uncited orders ("Isolate the domain controllers."), lines ending with ":" that head nothing, bold lines, uncited sentences after a citation and "\| text" without a closing pipe passed unchecked. | Every unit reaches level 2; uncited ones are marked "(no citation)" and pass only if they state no fact; an intro is only a line that really heads items. |
| C-6 | Medium | A level-2 rejection was dropped when any level-1 value matched inside it, even of another statement. | Issues are joined only within the same statement. |
| C-7 | Medium | Verdicts in other shapes ("statement": 2, lists, "S1-S3") were read as "supported". | All these forms are read; a rejection without a readable number makes the check unavailable. |
| C-8 | Medium | The checker read the text with `_`, `*` and backticks removed ("svcbackup" for "svc_backup"). | Only paired Markdown markers are removed; statements are sent as data. |
| C-9 | Medium | Level 1 missed SOC values: phones in 3-3-3 groups (read as amounts), an invented country code, defanged IOCs, near-hash hex runs, SHA-512, MAC, domains, URLs, paths, registry keys, event IDs, ports, counts, "2h30", "fifteen minutes", range bounds, "8 PM". | Extracted and compared (`values.py`); bold no longer splits a number. |
| C-10 | Low | False positives: "90 minutes" or "1.5 hours" against "1 hour 30 minutes"; a phone with bold digits. | Compound durations summed; text read without paired markers. |
| C-11 | High | (Second round.) Paragraph and ">" lines were checked one by one while the chat joins them: "Do not⏎isolate…" passed as two harmless pieces. | Units are built as the chat builds blocks. |
| C-12 | High | (Second round.) Bidi override characters were removed by both checks but kept in the answer: the browser could show "2233" as "3322". | Invisible format characters are removed from the answer itself. |
| C-13 | Medium | (Second round.) One-character units ("- 3", "\| 3 \|") were dropped; a table header and its rows could be judged in different checker calls. | Any unit with a letter or digit is checked; rows carry their column names; an introduction never ends a checker call. |
| C-14 | Medium | (Second round.) In hide mode, statements beyond the 24 checked were shown. | Counted as a failure: rewritten shorter, else hidden. |
| C-15 | Low | (Second round.) "_x_" was checked without its underscores, which the chat shows; "1½ hours", "21h", "9-11 PM", a bare event ID were false positives. | Fixed. |
| D-1 | Medium | (Docs audit.) `MENTIS_PARSE_*`, `MENTIS_OCR_TIMEOUT_SECONDS` and `MENTIS_EMBEDDING_ALLOWED_URLS` set in `.env` never reached the containers. | Passed by `docker-compose.yml`, listed in `.env.example`. |
| V-1..V-8 | Low–Medium | (Independent review of the fixes.) An uncited statement above a code block or table escaped the uncited rule; level-1 false positives on paraphrases (date parts, URL hosts, ranges, "1,000", step numbers) that hide mode would hide; verdict text read for digits; every document id loaded per chat read; SMTP password kept on a security downgrade; approval by another person skipped for scheduled link versions; "ASP.NET/IIS" removed as an address; "8080/8443" not compared. | Fixed, with `tests/test_fix_review.py`. |
| I-1 | High | Chunking was quadratic (code blocks, every YAML document, long runs of spaces) and ran in the worker outside the reader's limits: a 24 KB file held the shared worker 30 s, about 200 KB the whole 30-minute job. | Linear algorithms; chunking runs in the limited child process. |
| I-2 | Low | A job timeout left Tesseract processes running and was reported as "The file could not be read". | The child has its own process group, killed whole; the timeout propagates; OCR per picture limited (`MENTIS_OCR_TIMEOUT_SECONDS`). |
| I-3 | Low | The uploader of a General Knowledge Base version could approve it. | Setting **Approval by another person** (off by default); self-approval logged as a warning. |
| R-1 | Medium | A document deleted while an answer was written stayed in that answer for ever. | Answers are checked on every read against existing documents and versions, and the save re-checks. |
| R-2 | Medium | The background level-2 check wrote over a removed answer, bringing back quotes of it. | The message is read again, locked, and never written once removed. |
| R-3 | Medium | The stored embedding API key (and the SMTP password, and the `.env` embedding key) followed a change of address, in the panel and through an import. | Moving to a new address without a new secret drops the stored one, in the panel and on import. |
| R-4 | Medium | A reindex failing while clearing the index resumed answers from a half-empty index. | Answers stay paused from the first deletion. |
| R-5 | Low | Uncited passages and follow-ups of a deleted document survived in answers. | Answers record every document they read (`read_documents`, migration 0016). |
| R-6 | Low | Model-written chat titles could quote a passage and were never hidden. | Chats are titled with the first question. |
| R-7 | Low | A reprocess whose old points could not be removed reported the wrong state; the dead points took places in searches. | Retried and reported apart; the daily sweep removes points of ready versions whose chunk is gone. |
| R-8 | Low | Embedding answers were not validated (NaN, mixed sizes, duplicate indices, unbounded body). | Validated; 64 MB cap; 8192 dimensions at most. |
| L-1 | Medium | "Nothing found for …" notes carried model-chosen search text (steerable by a ticket) under the answer, past the link filter and the check. | Only pattern-checked identifiers are named. |
| L-2 | Low | Invisible format characters hid passage tags from the neutraliser. | All format characters are removed from untrusted text before the tag check. |
| L-3 | Low | The hide-mode rewrite quoted the rejected draft raw after the question. | Quoted as data, neutralised. |
| L-4 | Low | Unknown addresses survived as text in link labels, in fullwidth, as `https:/x` or `host/path`. | Removed. |
| L-5 | Low | A lone surrogate in the model's reply lost the answer with an error blaming the question. | Replaced before storing. |
| T-1 | Info | 28 tests failed in a fresh environment since 0.4.1 (mock answers already read when built; stale tests; PyYAML 6.0.4 message); one was a real effect: a chunk's own heading embedded twice (0.6.1). | Mocks stream like a real server; heading embedded once (run **Reprocess all documents**). |

## Usage campaign on 0.6.3

Four simulated roles worked in a lab running the real backend (SQLite, Qdrant local mode, real ingestion and OCR, simulated LLMs including one that makes realistic mistakes): about 240 questions, 0 cross-customer leaks; permissions, versions, sharing and deletion behaved as documented. Fixed:

| ID | Severity | Finding |
|---|---|---|
| U-1 | High | A right value given for another fact of the same passage (P2 for P1, the escalation time as the acknowledge time, another person's phone) passed level 1; "2 business days" matched "2 hours". |
| U-2 | High | IOC domains outside a fixed top-level-domain list were never compared. |
| U-3 | High | Hide mode showed answers whose check was not available. |
| U-4 | Medium | A ⚠ broke a table; in a multi-line paragraph it marked another occurrence of the value. |
| U-5 | Medium | Hidden Excel sheets were used in answers (obsolete data shown as verified). |
| U-6 | Medium | Uploading under the old name of a renamed document created a second live document. |
| U-7 | Medium | A partial answer was flagged (hidden in hide mode) for the sentence the prompt requires. |
| U-8 | Medium | Import accepted a checker as answer model; a failed primary model left no log when the fallback answered; renaming a provider lost its costs. |
| U-9 | Low | Deleted-document answers said "hidden"; a shared chat's title revealed a hidden question; model-worded "not found"; greetings sent to the model; OCR page count; duplicate and restore messages; audit names; and documentation mismatches. |

## Usage campaign on 0.6.4

Six simulated agents worked in a fresh lab (every role and every function, the six real integration plugins behind vendor emulators, about 280 questions and 77 new accuracy cases, checkers that accept everything, a word-matching one, a strict one and a dead one). Tenant isolation and read-only integrations held everywhere. With a checker that accepts everything, 21 of 43 new wrong answers were still shown as matching: level 1 now catches 42 of them (the last, an invented closure "today", is level 2's), and none of the correct ones. Fixed:

| ID | Severity | Finding |
|---|---|---|
| W-1 | High | Level 1 missed a value of another fact in the same sentence (10 attempts for 5), a value of another priority (the P1 time given for P2), dates with month names, "un'ora"/"mezz'ora", paths with spaces, a name from another customer, "allowed" for "forbidden", "suspected" for "confirmed", a dropped "only", a command cut short or with swapped arguments, a command the source says not to run, table cells of another row (merged cells too) and prose naming a row with another row's value. It flagged IPv6 in long form, US dates, "do not" for "forbidden", "60 minuti" for "un'ora" and sentences cut at "dott.". |
| W-2 | High | "All customers" chats ignored each customer's check mode and checker, and sent the documentation of a customer with its own AI model to the platform model. |
| W-3 | High | Service status shared one database session between 8 threads: HTTP 500 most of the time with integrations, the API process crashed once. |
| W-4 | High | Entra ID sign-ins were dropped as a duplicate of the user record (the help's own example); Trend Vision One answered "nothing found" for alerts beyond the first page; lists cut at 5 by the plugins said nothing. |
| W-5 | Medium | Approving an old waiting version put older content back over a newer one; a tenant admin could not get hidden sheets read; a PDF library error reached the admin raw. |
| W-6 | Medium | Two admins saving settings at once lost one change; the LLM form overwrote a newer save silently. |
| W-7 | Medium | Hide mode hid an answer with no citations as "check not available" and never rewrote it; the "belongs to another fact" detail was shown as "not in the passage"; the warning count counted issues; marks missed one-character values, multi-line notes and table rows rejected by level 2. |
| W-8 | Medium | A deleted customer's answers were "hidden" instead of "removed"; logs lost the deleted customer's name; chat search missed answers of "All customers" chats; sharing worked for a chat on a customer the owner lost; "All customers" links kept showing a disabled customer. |
| W-9 | Low | No unlock in the panel (the help said there was); a super-admin could reset their own 2FA or demote themselves; invisible right-to-left and zero-width characters in names; misleading 403 texts; the Users page and the usage table ignored the selected customer; a General Knowledge Base manager could not invite another one; the knowledge base accepted customer-only settings; the SMTP sender could not be cleared; private IP addresses were saved for integrations; an import left a moved integration enabled without credentials; switching an integration's sign-in method was impossible from the form; failure notes did not name the integration; host names read as Jira keys added notes; the planner dropped valid lookups after invalid ones; Defender read "cafe" as an IPv6 address; greetings shown as "Not found"; export names; and documentation mismatches. |

Not changed, documented: a sign-in lockout does not end open sessions (ending them would let anyone sign a user out by guessing); answers keep the records of a deleted integration (the records are still in the customer's system); the customer-over-knowledge-base rule is enforced by the prompt and now flagged by level 1, not blocked.

## Accepted

- **The super-admin can read every customer's documents through the embedding service** (point it at an address of their own and reindex). The move now drops the stored key and is logged as a warning; to remove the possibility, pin the addresses in `MENTIS_EMBEDDING_ALLOWED_URLS`. Same trust level as the accepted account takeover of v0.6.1.
- PT-07 (trusted proxies default to private ranges), first-login 2FA enrolment by whoever knows the password: unchanged, documented.

## Held up

Authorization matrix (105 routes × 9 actor classes × cross-tenant ids), 51 IDOR attempts on chats, documents and versions, setup, login and TOTP (replay, brute force, enrolment), sessions, password reset, CSRF, secrets (write-only, not exported), nginx and Compose hardening, backup and restore scripts, SSRF guard (every IPv4/IPv6 form tried), tenant isolation of uploads, storage keys and retrieval, stale or forged index entries, frontend rendering (no XSS; only cited record links clickable), tools-mode guards.

## Not covered

Crafted-file bombs (OOXML zip bombs, XXE, billion laughs, PDF/OCR bombs) were reviewed in the code only; behaviour against server Qdrant and PostgreSQL (advisory locks, strict mode) was not run.
