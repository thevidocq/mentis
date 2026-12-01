# Getting started

The Super Admin runs the platform: customers (tenants), users, email, AI providers and service health. The Super Admin does not use the chat and does not manage documents: that is the work of Tenant Admins and Users.

## First steps after installation

The first Super Admin is created on the server with `docker compose exec api python -m app.cli create-admin`. More Super Admins are invited from **Users**.

1. **Email (SMTP)**: configure the mail server and send a test email, so invitations are delivered automatically.
2. **Tenants**: onboard each customer.
3. **Users**: invite the Tenant Admins and the Users, ticking the customers each one sees. Give **Can manage the General Knowledge Base** to at least one Tenant Admin, who will upload the documents shared by all customers.
4. **AI providers**: add at least one LLM (choose the model from the list the provider offers) and test it. Without it the chat cannot answer.
5. **Service status**: check that everything is operational, including the ingestion worker.
6. **Retention** and **Logs → Syslog forwarding**: set how long data is kept and, if you have a SIEM, forward the events.
7. On the server, schedule `./backup.sh` (see **Backup and configuration**).

## The three roles

| Role | Scope | What they do |
| --- | --- | --- |
| Super Admin | Whole platform | Tenants, users, AI providers, platform settings. No chat, no documents |
| Tenant Admin | The ticked customers, or all | Documents, settings, LLM (if allowed) and users of those customers; chat on them |
| User | The ticked customers, or all | Chat consultation (read-only) |

Tenant Admins and Users see only the customers ticked on their account. The **General Knowledge Base** (general knowledge, no customer context) is read by everyone; only Tenant Admins with **Can manage the General Knowledge Base** change it.

> Keep at least two Super Admins, so a lost phone never locks you out of the platform.
