# Mentis

Mentis is a multi-tenant AI assistant for SOC analysts. It answers questions from each customer's own documentation (procedures, escalation matrices, runbooks) and cites its sources on every answer. With `#` it also reads the customer's ticketing, EDR and identity tools (ServiceNow, Jira, CrowdStrike, Microsoft Defender, Trend Vision One, Microsoft Entra ID), read only, and links each ticket, host, alert or user it used.

> Status: `0.11.2`. See [CHANGELOG](CHANGELOG.md) and [release notes](docs/releases/).

![Answer with sources](docs/screenshots/chat-answer.png)

## What it does

- **Chat**: pick the customer with `@` (or ask about all customers). Answers come only from the documents in use. Every statement cites its source (customer, document, version, page), and the chat says "Not found" instead of guessing. Suggested follow-ups, history, feedback. When an answer needs two documents (a host in the inventory, the rule for its kind in the FAQ), a model reads the first passages and searches again for what is missing. Every answer is checked against its sources (values in code, statements by a second model). Answers are written in the background with their real progress shown, so long answers are never cut by a proxy.
- **Integrations (`#`)**: in a chat on one customer, live tickets, devices, alerts and users from its ServiceNow, Jira, CrowdStrike, Microsoft Defender, Trend Vision One or Entra ID, cited like documents with a link to open each record in the product. Read only, enforced by the core; credentials encrypted and bound to their address.
- **One knowledge base per customer**, plus a **General** one shared by all. Tenant isolation is enforced server-side.
- **Documents**: PDF, Word, Excel, PowerPoint, Markdown, text, JSON, CSV/TSV, YAML (e.g. Sigma rules) and pictures (PNG, JPEG), with OCR for scans, screenshots and images. Versions, approval before publishing, a preview of each page and of the text Mentis read, documentation added from a link (web pages, GitHub files) and kept up to date on a schedule, documents written directly in Mentis with an editor (procedures, FAQs, checklists, contacts, tables; drafts, Edit, every version kept), a category for every document, and downloads as original, Markdown or JSON (one document, or all of a customer as a ZIP).
- **AI providers**: Anthropic, OpenAI, Mistral, vLLM (e.g. gpt-oss), Ollama, with the model picked from the list each provider offers. One LLM per customer with automatic fallback; optional separate models to check the answers and to plan the searches. Embeddings run locally (bge-m3), vectors are in Qdrant.
- **Security**: mandatory 2FA, three roles with per-customer access (Super Admin for the platform; Tenant Admins and Users on the customers ticked for them), encrypted secrets, metadata-only logs.
- **Operations**: service status, Logs with CSV export and syslog forwarding to a SIEM, retention, LLM usage and cost per customer, backup/restore scripts, configuration export/import.
- Tenant Admins of one or more customers, with a customer selector.
- Works from a phone: drawer menus, card tables, full-screen chat.
- Light, Medium and Dark themes, plus in-app help for each profile.

## Screenshots

The screenshots use fictional demo data.

| | |
|---|---|
| ![Search planning](docs/screenshots/chat-search-planner.png) An answer that joins two documents, citing both | ![Progress](docs/screenshots/chat-progress.png) The real step shown while the answer is written |
| ![Answer check](docs/screenshots/chat-answer-check.png) What does not match the sources is underlined | ![AI provider for search planning](docs/screenshots/ai-provider-add-planner.png) Models for answers, answer check and search planning |
| ![Customer picker](docs/screenshots/chat-customer-picker.png) `@` chooses the customer | ![Customer locked](docs/screenshots/chat-customer-locked.png) After the first message the customer is locked |
| ![All customers](docs/screenshots/chat-all-customers.png) All customers: one answer per customer | ![Not found](docs/screenshots/chat-not-found.png) Not covered by the documents: no guessing |
| ![Light theme](docs/screenshots/chat-light-theme.png) Follow-ups in the Light theme | ![Help](docs/screenshots/help.png) In-app help for each profile |
| ![Tenants](docs/screenshots/tenants.png) Tenants | ![Users](docs/screenshots/users.png) Users and invitations |
| ![General documentation](docs/screenshots/general-documentation.png) General Knowledge Base, managed by SOC admins | ![OCR preview](docs/screenshots/document-preview-ocr.png) Preview: original next to what Mentis read |
| ![Write a document](docs/screenshots/document-write-editor.png) Write a document in Mentis: title, category, content | ![Starting forms](docs/screenshots/document-write-forms.png) Start from a form: procedure, FAQ, checklist, contacts, table |
| ![Written document versions](docs/screenshots/document-written-versions.png) Edit makes a new version, every version kept | ![Add document](docs/screenshots/documents-add-menu.png) One Add document menu: upload, link, write |
| ![Slide preview](docs/screenshots/document-preview-slide.png) Slides: tables and text in images | ![AI providers](docs/screenshots/ai-providers.png) AI providers |
| ![Add provider](docs/screenshots/ai-provider-add.png) Add a provider from a preset | ![Tenant LLM](docs/screenshots/tenant-llm.png) LLM, fallback, checker and planner for each customer |
| ![LLM usage](docs/screenshots/llm-usage.png) LLM usage and cost per customer | ![Service status](docs/screenshots/service-status.png) Service status |
| ![Logs](docs/screenshots/logs.png) Logs, metadata only for chats | ![Syslog](docs/screenshots/logs-syslog.png) Syslog forwarding to a SIEM |
| ![Retention](docs/screenshots/retention.png) Retention | ![Configuration import](docs/screenshots/configuration-import.png) Configuration import with preview |
| ![Invite with customers](docs/screenshots/users-invite-access.png) Invite: ticked customers, General by default, or all customers | ![Tenant Admin invite](docs/screenshots/tenant-admin-invite.png) A Tenant Admin invites only with its own customers |
| ![User with one customer](docs/screenshots/analyst-one-customer.png) A User sees only its customers | ![LLM chosen by the Super Admin](docs/screenshots/tenant-llm-locked.png) LLM locked by the Super Admin, no costs for Tenant Admins |
| ![Account](docs/screenshots/account.png) Account and themes | |

### On a phone

| | | |
|---|---|---|
| ![Chat](docs/screenshots/mobile-chat.png) | ![History](docs/screenshots/mobile-history.png) | ![Menu](docs/screenshots/mobile-menu.png) |
| ![Users](docs/screenshots/mobile-users.png) | ![Invite with several customers](docs/screenshots/mobile-invite.png) | ![Customer selector with search](docs/screenshots/mobile-customer-selector.png) |
| ![Account](docs/screenshots/mobile-account.png) | ![Knowledge Base switch](docs/screenshots/mobile-knowledge-base.png) | |

## Documentation

- [INSTALL.md](INSTALL.md): installation with Docker Compose, reverse proxy, upgrade.
- [docs/MANUALS.md](docs/MANUALS.md): user and admin manuals (the same pages as the in-app Help).
- [docs/DESIGN.md](docs/DESIGN.md): design, decisions and roadmap.
- [docs/security/pentest-v0.3.2.md](docs/security/pentest-v0.3.2.md): penetration test report; the authorization matrix test (`backend/tests/test_authz_matrix.py`) checks every API route for every role on each run.
