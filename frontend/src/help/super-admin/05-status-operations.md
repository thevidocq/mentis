# Service status and operations

## Service status

Shows each service with its state, latency and detail, refreshed every 60 seconds: API, PostgreSQL, MinIO (stored documents), Redis (job queue, with the number of waiting jobs), the ingestion worker, Qdrant (vector index), the embedding service and, when it is on, the **Reranker** (with its model and the passages it reads; **Degraded** when it does not answer, or when it failed on questions of the last hour, with how many: answers go on in the hybrid search order, a little less precise, and *Automatic* search planning then runs the planner on every question). If the worker is **Down**, uploads stay **Queued** until it is back. If embeddings are **Down**, new versions fail with "Indexing failed" and can be retried. Each AI provider has its own line (**LLM: name**): the check lists the provider's models, so it verifies address and API key without spending tokens. **AI provider: Down** means none is configured. When syslog forwarding is on, a **Syslog forwarding** line shows events sent and dropped and the last error. Each active integration of an enabled type has a line too (its **Test**, with a short timeout; the first 25).

## Commands on the server

Run these from the Mentis folder on the server.

Check that everything is up (after install or upgrade):

```
./check.sh
```

Create the first Super Admin, reset a user's 2FA or unlock an account from the command line (the **Users** page has unlock and 2FA reset too):

```
docker compose exec api python -m app.cli create-admin
docker compose exec api python -m app.cli reset-2fa user@example.com
docker compose exec api python -m app.cli unlock user@example.com
```

Upgrade to a new version (take a backup first):

```
./backup.sh
git fetch --tags
git checkout <version-tag>
docker compose up -d --build
./check.sh
```

Database changes are applied automatically when the API starts.

Back up and restore: see **Backup and configuration**.

Follow the ingestion worker (document processing) live:

```
docker compose logs -f worker
```

## Scaling document processing

In `.env` on the server:

- **More documents in parallel**: `MENTIS_WORKER_REPLICAS=3` (each worker processes one document at a time)
- **Faster on large documents**: `MENTIS_WORKER_CPUS=4` and `MENTIS_WORKER_MEMORY=6g` (limits apply to each worker)

Then apply:

```
docker compose up -d
./check.sh
```
