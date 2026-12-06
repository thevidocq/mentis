# API keys (platform)

Super Admins make **platform keys**, for products that watch or provision Mentis: a monitoring tool that reads **Service status**, a SIEM that pulls the **Logs**, an onboarding script that creates customers. Like Super Admins themselves, platform keys never reach customer documents or chats. Keys for customer content are made by Tenant Admins (see *API keys and the API* in the Tenant Admin guide).

## Make a key

**API keys** › **New API key**: a name, the permissions, how long it lasts (30 days to 1 year) and, optionally, the addresses it may call from. Copy the key when it is shown: it is shown once; Mentis keeps only a fingerprint.

| Permission | Calls |
| --- | --- |
| Read service status | `GET /api/v1/platform/status`: what the Service status page shows |
| Read logs | `GET /api/v1/platform/logs`: the same filters as the Logs page (`kind`, `level`, `tenant_id`, `action`, `q`, `since`, `until`), `limit` up to 500 and `offset` |
| Read customers | `GET /api/v1/platform/customers` |
| Manage customers | the above, `POST /api/v1/platform/customers` (`{"name": "...", "status": "onboarding"}`) and `PATCH /api/v1/platform/customers/{id}` (`name`, `status`: `active`, `onboarding`, `disabled`). Settings and deleting stay in the app |

`GET /api/v1/me` answers for any key. Send the key as `Authorization: Bearer <key>`:

```bash
curl -s "https://mentis.example.com/api/v1/platform/logs?kind=audit&level=warning&limit=100" -H "Authorization: Bearer $MENTIS_KEY"
```

## Every key, for incidents

The page lists every key of the platform, the Tenant Admins' keys too, with who made it, its customers and permissions, when and from where it was last used. You can **revoke** any of them; you cannot make tenant keys. A key whose creator is disabled or changes role is **Suspended** at once.

Refused calls of a known key are logged as `api_key.denied` (warning) with the reason (revoked, expired, suspended, address not allowed); every other refusal answers `401 Invalid API key.` without saying why. Failed attempts count against the per-address limit of the sign-in endpoints; a key makes at most `MENTIS_API_RATE_PER_MINUTE` calls a minute (120).
