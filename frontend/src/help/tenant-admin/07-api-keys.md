# API keys and the API

**API keys** let another product (a SOAR, a ticketing system, a document sync job) use Mentis on your customers: ask questions and get the same answers as the chat, read the chats it made, list, download and upload documents.

## What a key can do

A key acts for you and never has more than you have:

- **Customers**: only the ones you tick, or **All my customers, also future ones** (only if you have all customers). If you lose a customer, the key loses it at once.
- **Permissions**: only the ones you tick.
  - **Ask questions**: answers with sources and the answer check, as in the chat. Questions also read the General Knowledge Base, unless the customer turned it off.
  - **Read chats**: the chats made with this key, never anyone's chats in the app.
  - **Read documents**: list and download the documents of its customers.
  - **Upload documents**: new documents and new versions. They follow the customer's approval rule, as when you upload them in the app.
- The **General Knowledge Base** appears in the list only if you manage it: tick it for a key that uploads general knowledge.

A key stops working when it expires, when you or a Super Admin revoke it, or when your account is disabled or is no longer a Tenant Admin (its status says **Suspended**).

## Make a key

1. Open **API keys** in the menu and choose **New API key**.
2. Give it a name that says which product uses it ("ServiceNow ITSM").
3. Tick its customers and permissions. Give only what the product needs.
4. Choose how long it lasts (30 days to 1 year; 90 by default).
5. Optionally, **Allowed IPs**: the addresses or networks the product calls from (`10.20.0.0/24`). Calls from elsewhere are refused.
6. **Create key**, then **Copy** it at once: it is shown only this time. Mentis keeps only a fingerprint of it, so a lost key cannot be shown again: revoke it and make a new one.

The list shows each key's customers, permissions, when it was last used (hover for the address), when it expires and its status; **Expires in N days** appears two weeks before. You see the keys whose customers are all yours, including those of other Tenant Admins. Use the bin to **revoke** a key: products using it stop at their next call.

Every key action is in the logs (`api_key.created`, `api_key.revoked`, `api_key.denied`), and so is everything done with a key: its events name the key.

## Calling the API

Base address: `https://<your Mentis>/api/v1`. Send the key in the header `Authorization: Bearer <key>`. Requests and answers are JSON (uploads are multipart). Any refused key gets `401 Invalid API key.`; a permission the key lacks gets `403`; a customer it does not reach gets `404`. A key makes at most 120 calls a minute and its questions count against a chat limit of its own (`429` with `Retry-After` when over).

| Call | Permission | What it does |
| --- | --- | --- |
| `GET /me` | any | The key: name, permissions, expiry, the customers it reaches now |
| `GET /customers` | any | The customers it reaches (with the General Knowledge Base) |
| `POST /chats` | Ask questions | A new question: `{"customer_id": "...", "question": "...", "use_general": true}`; without `customer_id`, every customer of the key |
| `POST /chats/{chat_id}/messages` | Ask questions | A follow-up in the same chat: `{"question": "..."}` |
| `GET /chats/{chat_id}/messages/{message_id}` | Ask or Read chats | One answer (poll it until `status` is not `pending`) |
| `GET /chats` | Read chats | The key's chats, newest first |
| `GET /chats/{chat_id}` | Read chats | One chat with its questions and answers |
| `GET /customers/{customer_id}/documents` | Read documents | The customer's documents, with their active and latest version |
| `GET /customers/{customer_id}/documents/{document_id}` | Read documents | One document and its versions |
| `GET /customers/{customer_id}/documents/versions/{version_id}/original` | Read documents | The original file |
| `POST /customers/{customer_id}/documents` | Upload documents | Multipart `file`, optional `note` and `document_id` (a new version of that document; else the document with the same file name, or a new one) |

An answer takes from a few seconds to a few minutes. Send `Prefer: respond-async` with a question to get `202` at once with the chat and the pending answer, then poll the answer:

```bash
curl -s https://mentis.example.com/api/v1/chats \
  -H "Authorization: Bearer $MENTIS_KEY" -H "Content-Type: application/json" -H "Prefer: respond-async" \
  -d '{"customer_id": "8f0c…", "question": "Who approves isolating a Tier 2 server?"}'
curl -s https://mentis.example.com/api/v1/chats/$CHAT/messages/$ANSWER -H "Authorization: Bearer $MENTIS_KEY"
```

An answer has `status` (`ok`, `not_found`, `declined`, `error`), `content` (Markdown with `[n]` source marks), `citations` (document, version, page, customer), `followups` and `check` (the answer check: its level 2 result and the issues found). Upload a document:

```bash
curl -s https://mentis.example.com/api/v1/customers/$CUSTOMER/documents \
  -H "Authorization: Bearer $MENTIS_KEY" -F "file=@Escalation.docx" -F "note=from SharePoint"
```

Chats made with a key are not in your chat list: read them through the API with the same key.
