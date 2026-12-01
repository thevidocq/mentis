# Your role as tenant admin

You administer the customers ticked on your account (or all of them, if you have **All customers**): their documentation, integrations, settings, LLM and users. You do not see the other customers of the platform.

## Several customers

If you administer more than one customer, the **customer selector** at the top of the menu chooses which one Documents, LLM, Users and Settings show. Tap it and type in **Search customers…** to find one among many; the General Knowledge Base (if you manage it) is always first, then the customers you used last. Your choice is remembered on this device. On a phone, open the menu with the ☰ button.

## What you can do today

- **Documents**: upload procedures, escalation matrices and runbooks (PDF, Word, Excel, PowerPoint, Markdown, text, JSON, CSV, YAML, pictures), manage versions and check what Mentis read in the preview, and test questions against it.
- **Users**: invite and manage tenant admins and analysts of your customers. A user or invitation with no customer (General Knowledge Base only) is managed by a super-admin or by a tenant admin of all customers, so you always give at least one of your customers; only a tenant admin who manages the General Knowledge Base for another one is the exception.
- **Settings**: decide how answers use your documentation.
- **LLM**: choose which AI model answers for your customer, and a fallback (when the super-admin allows it).
- **Integrations**: connect the customer's ticketing, EDR and identity tools (ServiceNow, Jira, CrowdStrike, Microsoft Defender, Trend Vision One, Microsoft Entra ID), read only; analysts use them in the chat with `#`.
- **General Knowledge Base**: if you can manage it, pick it in the customer selector to upload general knowledge (no customer context); every new version needs approval. Everyone reads it in the chat anyway.
- **Chat**: test the answers analysts get about your customers. `@` lists your customers; **All my customers** searches all of them.

Analysts ask questions about your customer in the chat and get answers with citations from the documents in use. Keep them current: an outdated contact in a document is an outdated answer.

## Coming next

- **SIEM integrations** (Microsoft Sentinel, Splunk).
