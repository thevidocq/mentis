# Users and invitations

## Invite a user

1. Open **Users** and select **Invite user**.
2. Enter name and email, then choose the role:
    - **Analyst**: chat on the ticked customers
    - **Tenant admin**: manages the ticked customers (documents, settings, users) and chats on them
    - **Super-admin**: platform management only (no chat, no documents)
3. For analysts and tenant admins, choose the customers:
    - tick one or more customers. Everyone reads the **General Knowledge Base** in the chat: nothing to tick for that.
    - for a tenant admin of the SOC, tick **Can manage the General Knowledge Base** to let it upload and approve the general knowledge (off by default).
    - or tick **All customers, including future ones**: the user sees every customer, also those created later.
4. Select **Send invitation**.

If SMTP is configured, the user receives an email. Otherwise Mentis shows the link: copy it and send it yourself. Links work once and expire after 72 hours. Inviting the same email again replaces the pending invitation.

## Status column

- **Active**: signed in at least once with 2FA
- **2FA not set up**: has a password but has not completed the first sign-in
- **Password only**: signs in without the authenticator (set by an administrator)
- **Locked**: too many failed attempts (unlocks after 15 minutes, or with the unlock icon). Sessions already open keep working: a lockout stops new sign-ins, so a stranger guessing passwords cannot sign the user out
- **Disabled**: cannot sign in

## Edit, disable, delete

- Pencil icon: change name, role, customers, or turn the account off. Disabling, changing the role or the customers signs the user out everywhere. Past answers that used a customer the user no longer has are hidden in its chats.
- Envelope icon: **password reset link** for a user who forgot the password. It is emailed when SMTP works, otherwise shown to copy and send yourself; it works once for 24 hours, and the user still needs the authenticator app.
- Open-lock icon (locked accounts only): **unlock** before the 15 minutes are over. A password reset link unlocks the account too.
- Key icon: **reset 2FA** when a user lost their phone. Not on your own row: ask another super-admin.
- Closed padlock icon: **password-only sign-in** for an analyst or a tenant admin (for example a service account or someone without a smartphone). The authenticator is removed and the user is signed out; the same icon requires it again (set up at next sign-in). Never for super-admins. A role change brings the authenticator back. Every change is in the audit log (`user.mfa_disabled`, `user.mfa_required`).
- Trash icon: delete the user.

The last active super-admin cannot be disabled, demoted or deleted, and nobody can delete themselves, disable themselves or change their own role.

## Who manages whom

Tenant admins also invite and edit tenant admins and analysts, but only with customers they have themselves. A tenant admin with **All customers** can give all customers. A tenant admin who manages the General Knowledge Base can invite another one for it alone. Tenant admins never see or change super-admins, nor users who have customers they do not have. Everything is recorded in **Logs**.

## Users with several customers

In the tenant area a **customer selector** at the top of the menu chooses which customer the pages show. In the chat, `@` lists only the user's customers, plus **All my customers**.

When a customer is deleted, its users lose it; a user left with no customer (tenant admin or analyst) is deleted.

## Pending invitations

Listed under the users. Use the trash icon to revoke one.
