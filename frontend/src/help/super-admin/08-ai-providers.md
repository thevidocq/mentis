# AI providers

**AI providers** lists the LLMs Mentis uses, in three sections:

- **Answers**: the models that write the answers. The chat does not answer until at least one is configured.
- **Answer check**: the models that check every answer against its sources (level 2 of the answer check, see below). Optional.
- **Search planning**: the models that plan the searches after the first one (see below). Optional.

## Add a provider

1. Click **Add provider** and choose what the model is for: *Answers*, *Answer check* or *Search planning*. The form opens for that use; **Change**, at its top, picks another use without losing what you typed.
2. Pick a preset in **Start from**: Anthropic, OpenAI, OpenAI (Responses API), Mistral, vLLM, Ollama. A preset fills the API type and the **API address (base URL)**, never a model. The address is among the main fields: change it for your own server (`http://ollama:11434`, a vLLM URL with `/v1`).
3. Paste the **API key** (not needed for local Ollama or vLLM without authentication).
4. Click **Load models**: Mentis asks the provider which models it offers and lists them, newest first. Pick one. If the provider has no list, choose **Other** and type the name.
5. **Save**. What a model is used for is chosen in step 1 and stays: editing a provider shows it but does not change it. To use the same model for something else, add it again for the other use.
6. **Test**. A model for answers must answer "ready". A checker gets a sample answer with a planted error (2 hours instead of 30 minutes) and must catch it, without rejecting the correct statement. A search planner gets a question its passage cannot answer alone (the EDR of host NTR-DC01, while the inventory gives only its operating system) and must search for the EDR of Windows servers.

API type, reasoning effort and prices are under **Advanced**; it opens by itself when no preset filled the address, so the API type can be chosen.

When you edit a provider, the list is loaded with the stored key; **Reload** refreshes it, for example after the provider releases a new model.

| API type | Use for | Endpoint called |
|---|---|---|
| Anthropic Messages | Claude models | `<base>/v1/messages` |
| OpenAI Chat Completions | OpenAI, Ollama, vLLM, any compatible server | `<base>/chat/completions` |
| OpenAI Responses | OpenAI, vLLM (e.g. gpt-oss) | `<base>/responses` |
| Mistral | Mistral models | `<base>/chat/completions` |

**Context window** and **Max answer tokens** sit under the model. When you load the models, Mentis reads what the provider says of the chosen one: Anthropic gives its context window and the most it writes, Mistral its context window, vLLM and SGLang give one window for reading and writing, Ollama gives it in its model details (`/api/show`). The field says *Read from the provider*; for Ollama, when the model has no `num_ctx` of its own, the value is the model's maximum and Ollama may serve it with less (`OLLAMA_CONTEXT_LENGTH`): set the value Ollama uses. Providers that do not say it (OpenAI's API, for instance) show **The provider does not say it: set it by hand**. A request the model refuses because it does not fit its window says so in the error, pointing to this field. **Max answer tokens** limits the answer length (100–128,000; empty: 16,000; reasoning models count their thinking in it); it must be lower than the context window. When a model reads and writes in one window (gpt-oss on vLLM, about 131,000 tokens), Mentis lowers the answer tokens of a call so the prompt still fits. **Reasoning effort** (under Advanced) applies to the OpenAI Chat Completions, Responses and Mistral APIs (sent as `reasoning_effort`, read by OpenAI, Mistral, Ollama, llama.cpp and vLLM; a model that refuses the level chosen is asked again without it, so it uses its own default): *Model default* sends nothing; **Off** turns thinking off, so a local thinking model (Qwen3.5 on Ollama) answers at once instead of writing thousands of tokens of thinking that slow the answer and can use up *Max answer tokens*. An answer cut at this limit ends with a note saying so. **Price input/output** (USD per million tokens, optional) feed the cost estimate in **LLM usage**.

API keys are stored encrypted and never shown again; leave the field empty to keep the stored key. A stored key is only sent to the address it was saved for: when you change the **API address** to another server, enter the key again (a configuration import that moves a provider to another address drops its key).

For **Mistral**, the API needs a plan with API access on Mistral's side: an answer *402 (no credit or subscription for the API)* means the key is right but the account cannot use the API. A model in preview may be missing from the list: choose **Other** and type its name.

## Default, tenant choice and fallback

- One model per section is the **Default**: the default for answers, the default checker and the default search planner. The first model of a section becomes its default; adding another one never changes it: use **Set as default** on its row.
- The **Default** for answers answers for every customer and for **All customers** chats.
- A tenant can use another provider and a **fallback**: in **Tenants**, click the brain icon of the tenant, or the Tenant Admin does it in **LLM**.
- If the first model fails (down, timeout, quota), Mentis asks the fallback. The model that answered is shown under each answer.
- A provider in use by a tenant cannot be deleted.

## Answer check

The model answers in blocks where every statement carries its own source numbers, so the check knows exactly which passage each statement comes from. Every answer is checked against the passages it cites, in two levels:

- **Level 1**, always on, no model: phone numbers, e-mail and IP addresses, times, durations, percentages, dates and codes (INC-123456) in the answer must be in the passages, compared in a normalised form ("+39 085 111 2233" = "085 1112233", "30 minuti" = "30 minutes" = "0.5 h"). Commands must be as written in the source, and every statement needs a source. An answer without citations is flagged as unverified. What needs reading (a time written another way, a value that may belong to another fact or row, a "not" or an "only", the wrong source) is shown only when level 2 also rejects the statement, or when level 2 is off or not available.
- **Level 2**, a model: each statement is checked against its cited passages; added facts, changed numbers and invented steps are flagged. A rejected statement is read once more against the other passages the answer was written from: when they state it, only its citation was wrong or missing, so the answer is corrected before it is shown (the statement cites the right passage, which joins the Sources) and a line under it says so; nothing is changed silently, and the log keeps the change (`chat.checked`, `recited`). One more call, only for answers with rejected statements. The model used: the checker chosen for the customer; else, for a customer with its own LLM, that LLM (its data stays with the provider it chose); else the **default checker**; else the model that wrote the answer, which re-reads its own answer: a weaker, *self* check, shown in the chat as "self-checked by …" and warned about in **Answer check** when no checker is configured. Add a different model as checker for an independent check. A small, fast model is enough. Fact-checking models such as *Bespoke-MiniCheck* (Ollama) are recognised by name and asked sentence by sentence (check their license for commercial use).

What happens when a check fails is chosen per customer (**LLM** page): show a warning (default), hide the answer, or no level 2. Users see the wrong value or statement underlined in the answer; pointing at the underline (or tapping it) shows which level found the problem (**Level 1**, **Level 2**, **Level 1 + 2**) and why; one line under the answer sums it up. Every check is in **Logs** (`chat.checked`: level, result, model, tokens) and its cost in **LLM usage** (rows "… · answer check"). Long answers are checked in groups of 10 statements, all groups at the same time (since 0.9.10 every statement is checked; before, the first 24 only); each call may reply with up to **Max check tokens** (customer **LLM** page; when empty, 2500 or the checker's own **Max answer tokens** if higher); the whole check stops after 150 s. Headings and lead lines of lists are checked too, as introductions: only the facts they state themselves count. An empty or unreadable reply is asked once more (not when it was cut by the token limit); when the check still cannot run, the API log says why (stop reason, tokens used, limit), e.g. `docker compose logs api | grep -i check`. An answer cut by **Max answer tokens** is logged too.

Before or after an upgrade, `docker compose exec api python -m app.cli check-replay --days 30` checks the answers of the last 30 days again with the current level 1 and lists what would change (flags that would disappear, new flags, flags left to level 2). It calls no model and changes nothing.

Answers and checks are sent with temperature 0 (repeatable); models that refuse the parameter are asked again without it.

## Search planning

Many questions need two documents that never share their words: *Which EDR does NTR-DC01 have?* needs the asset inventory (NTR-DC01 is a Windows Server 2022) and the FAQ (every Windows server runs Microsoft Defender), which never names the host. After the first search, a model reads the question and the passages found and either says they are enough or writes up to 2 short searches for what is missing; they run like the first search (by meaning and by words, fused by RRF) in the chat's own customers, the new passages are added, and the model reads again, up to **3 rounds** and **8 added passages**. The planner reads the start of each passage and the lines that share words with the question (about 600 characters each, 12 passages at most), enough to see what is missing.

**When it runs** (**Search planning**, Super Admin in **Embedding › Search** for the platform; each customer's **LLM** page can choose its own, the Tenant Admin only when allowed to choose the models):
- **Automatic** (default): only when the first search is not conclusive, that is when the reranker does not rate any passage as answering the question (a score of 0.8 or more), or the reranker is off. Simple questions ("IP of VLX-DC02?") skip it: the planner costs about as much as the answer.
- **Always**: for every question, as before 0.9.19 (higher cost).
- **Off**: never; answers from the first search only. Questions that join two documents may then not be answered.

`chat.retrieved` writes the mode, the reranker's best score and whether the planner ran (`planner`).

Two standard techniques keep these searches on target when many documents share their words (test use cases that all mention "Windows" and "EDR", say):
- **Metadata routing** (called *self-query* or *auto-retrieval* in LangChain and LlamaIndex): the planner also reads the **catalog** of the documents in use (names and section headings, never their text) and may point a search at one document ("EDR Windows server" *in* the SOC FAQ). That search then reads only that document. Clear file names and headings help it choose.
- **Result diversification**: each of its searches uses the customer's *Passage variety* (MMR, the same as the first search) and keeps **one passage per document**, so the added passages come from different documents (the "host crowding" of web search engines). A short document (at most 4 passages and 4,000 characters) still comes whole, as in the first search. This is the standard method for such questions (iterative retrieval guided by the model, as in IRCoT). The model only chooses what to search: it never writes the answer, and the answer check verifies the answer as usual. The answering model may then state a fact that follows from two passages together, citing both.

The model used: the planner chosen for the customer; else, for a customer with its own LLM, that LLM (its documents go only to the provider it chose); else the **default planner**; else the model that writes the answer. In **All customers** chats: the planner all searched customers use, else the default planner. A fast model that follows instructions well is enough (Claude Haiku, GPT mini); small local models write vaguer searches. Each round adds a few seconds; the chat shows *Looking for what is missing…* meanwhile. Every planning is in **Logs** (`chat.search_planned`: rounds, searches, passages added, the documents searches were pointed at, model, tokens, time; never the searches' text) and its cost in **LLM usage** (rows "… · search planning"). When the planner fails, the answer goes on with the passages of the first search.

## What is sent to the model

Only the question, the last few messages of the chat and the passages found in the customer's documents (to the search planner too). Questions without matching passages are answered "Not found" without calling the model. Logs record metadata only (customer, model, tokens, time), never questions or answers.

## Data residency

Cloud providers (Anthropic, OpenAI) receive the passages. For customers whose documents must stay internal, give them an internal model (gpt-oss on vLLM, Ollama) and no cloud fallback.

## Troubleshooting

| Error | Meaning |
|---|---|
| invalid API key (401) | Key wrong or revoked |
| access denied (403) | The account cannot use this model (some models need approval from the provider) |
| wrong URL or model (404) | Check Base URL (with `/v1` for OpenAI-compatible servers) and model name |
| rate limited (429) | Quota exceeded: wait or raise the limit |
| not reachable / timed out | Network, DNS, or the model server is down |
| answered 504: HTML page … Gateway time-out | A proxy in front of the model (nginx, Cloudflare) closed the request. Mentis streams replies, so this means the model sent nothing for too long: check that the model server is up and not busy, and that the proxy passes streamed replies through (nginx: `proxy_buffering off;`) |
