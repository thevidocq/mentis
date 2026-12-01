# Users of your customers

## Invite a user

1. Open **Users** and select **Invite user**.
2. Enter name and email and choose the role: **User** (chat only) or **Tenant Admin** (manages the customers).
3. Tick the customers: only yours are listed. Everyone reads the General Knowledge Base, nothing to tick. If you manage it, you can also tick **Can manage the General Knowledge Base** for another SOC admin, also with no customer (a Tenant Admin of the knowledge base only).
4. Select **Send invitation**.

If email is not configured, Mentis shows the link to send yourself. Links work once and expire after 72 hours.

## Manage

**Users** lists the users of the customer chosen in the selector that you can manage: those whose customers are all yours.

- Pencil icon: change name, role, customers, or turn the account off. Changing the customers signs the user out everywhere.
- Envelope icon: **password reset link** for a user who forgot the password (emailed, or shown to copy when email is not configured). The user still needs the authenticator app.
- Open-lock icon (locked accounts only): **unlock** a user locked out by too many failed attempts.
- Key icon (Users): **reset 2FA** when a User lost their phone; they scan a new QR code at next sign-in.
- Closed padlock icon (Users): **password-only sign-in**, without the authenticator; the same icon requires it again. Use it sparingly: anyone who learns the password gets in. Every change is in the audit log.
- Trash icon: delete the user.

You cannot change your own role or customers: ask another Tenant Admin or a Super Admin. Every change is recorded in the logs.

Super Admins are managed by the platform Super Admin; only a Super Admin gives that role. For the authenticator of a Tenant Admin, contact a Super Admin.
