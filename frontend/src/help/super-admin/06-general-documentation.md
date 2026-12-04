# General Knowledge Base

The **General Knowledge Base** holds **general knowledge** used in the answers of every customer: how to handle a type of threat, SOC-wide playbooks, best practices, tool guides.

It must contain **no customer context**: no customer names, contacts, systems, escalation chains. Those go in the customer's own documents, which can be more specific and win when the two disagree.

## Who reads it

Everyone: every Tenant Admin and User uses it in the chat, nothing to tick. A customer can turn it off for all its chats (Settings → Include the General Knowledge Base), and a User can turn it off for a single chat with the **Knowledge Base** chip.

## Who manages it

The Super Admin does not upload documents. Tick **Can manage the General Knowledge Base** (Users → edit or invite a Tenant Admin) only for the SOC admins who maintain it. It is off by default; "All customers" does not include it. A Tenant Admin who manages it can give the same permission to other Tenant Admins.

Those admins pick **General Knowledge Base** in the customer selector and use the **Documents** page. **Every new version needs approval** before it is used, because it reaches every customer. With **Approval by another person** (Settings, with the General Knowledge Base selected) the uploader cannot approve their own version: recommended when more than one person manages it. Every upload, approval, deletion and download is recorded in **Logs** with the user's name. The General Knowledge Base has no integrations, so its menu has no **Integrations** page.
