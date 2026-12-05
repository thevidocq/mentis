# Embedding and Qdrant

Mentis turns every chunk of text into a vector with an **embedding model**, and stores the vectors in **Qdrant**, one collection per customer. Questions are matched against these vectors to find the right passages.

## Embedding service

By default the local `embeddings` container runs **BAAI/bge-m3** (multilingual, good for Italian and English) with Hugging Face Text Embeddings Inference. Nothing leaves your server.

Any OpenAI-compatible endpoint works instead:

| Service | Endpoint URL example |
| --- | --- |
| Local TEI (default) | http://embeddings/v1 |
| Ollama | http://ollama:11434/v1 |
| vLLM | http://vllm:8000/v1 |
| Cloud provider | its /v1 URL, with an API key |

> Using a cloud embedding service sends the text of every document to that provider, even if the chat uses a local LLM.

Select **Test connection** after saving: it reports the model and the vector size.

A saved API key is only sent to the address it was saved for: when you change the address, the stored key is removed, so enter it in the same save if the new service needs one. A configuration import that changes the address removes it too. If the server's `.env` sets `MENTIS_EMBEDDING_ALLOWED_URLS`, only those addresses are accepted. A change of address is recorded in **Logs** as a warning, since every document and question goes to the embedding service.

## Changing model: reindex

Vectors from different models cannot be mixed. After changing the model, the page shows **Reindex needed**; from that moment chat answers pause and new uploads fail until **Reindex everything** has succeeded (the questions asked meanwhile count as errors in Usage). Reindexing rebuilds every customer's collection from the text already extracted (documents are not read again) and shows its progress. While it runs, chat answers pause with a message saying so: an answer never comes from a half-built index. A document that cannot be indexed is tried once more; if any still fail, the reindex shows **failed** with their names and answers stay paused until a new **Reindex everything** succeeds (also when the reindex failed while clearing the old index). If the worker stops in the middle of a reindex (a restart, an upgrade), the reindex shows **interrupted** when the worker starts again: start it again. An interrupted **Reprocess all documents** continues by itself where it stopped.

## Reprocess all documents

If a reindex cannot index some documents (usually the embedding service answering too slowly on a busy host), it still finishes: the page lists them and offers **Index the missing documents**, which indexes just those in minutes instead of rebuilding everything. Answers go on if none of them is in use (for example a document waiting for approval); if one is in use, answers stay paused until it is indexed.

The **Reranker** line shows the second stage of the search: a model that reads the best passages of each question (30 unless changed in **Search**, below) together with it and puts the ones that really answer first (for example the contacts table with a name, before a sentence that only mentions the role). If it is off or not answering, answers use the search order without it.

Each customer's collection holds two kinds of vectors: the meaning of every passage (from the embedding model) and its words (BM25 keyword vectors, computed by Mentis). The chat searches both and merges them, so a host name, a command or an ID is found even when its meaning says little. Collections created before 0.7.8 have no keyword vectors: the page says how many, and they are searched by meaning only until you run **Reindex everything** once.

After an upgrade that improves how documents are read (the release note says so), select **Reprocess all documents**: every document in use or waiting is read again from its original file, and its pages, sections and vectors are replaced in place. Documents stay in answers meanwhile, and approvals and versions do not change. A document whose file can no longer be read keeps its previous reading and is listed under the progress. If Qdrant fails just after a document was read again, its old index entries may remain: the page says so, and **Reindex everything** (or the daily cleanup) removes them. It is not offered while a reindex is needed or running. New uploads always go first: while they are processed the progress shows *paused while new uploads are processed*, and reprocessing continues by itself afterwards. Reindex also waits for the uploads already queued.

## Index status

The page shows the model the index was built with, the number of collections and of vectors. Deleting a document or a customer removes its vectors.

## Search

Two numbers used by every customer's search (before 0.9.9 only in `.env`):

- **Default passages read per answer** (3–50, default 8): how many passages the AI reads for a customer that sets none (customers can override it in their **Settings**), and always in "All customers" chats. A passage is about half a page.
- **Reranker candidates** (10–200, default 30): how many of the best passages of each question the reranker reads and reorders before the passages are chosen.
- **Search planning** (Automatic, Always, Off; default Automatic): when the search planner runs (see **AI providers › Search planning**); **Off** also turns off the search for what a draft says is not documented (since 0.10.4). Customers can choose their own on their **LLM** page.

**Keep the reranker candidates at least as high as the passages read per answer**, here and in each customer's Settings (a customer can set up to 50). Mentis makes the reranker read at least as many passages as an answer keeps, so nothing reaches an answer without being reranked; a higher value lets it choose among more. Each candidate costs reranker time on every question: it runs on the host's CPU (`MENTIS_RERANKER_CPUS`), gives up after `MENTIS_RERANKER_TIMEOUT_SECONDS` (60) and then the search order is used. Raise it a little at a time and watch the answer times (`chat.retrieved`, `reranker.ms`). The page warns when the candidates are fewer than the passages.
