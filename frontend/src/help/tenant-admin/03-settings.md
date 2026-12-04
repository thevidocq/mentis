# Customer settings

Open **Settings**. Changes apply at once.

## Include the General Knowledge Base

On by default. Answers also use the General Knowledge Base (general knowledge shared by all customers, maintained by the SOC). When it and your procedures disagree (escalation, SLA), your procedure wins. Turn it off if answers for your customer must use only your documentation; Users can also turn it off for a single chat. When it is off, **All my customers** chats that include your customer do not use the General Knowledge Base either.

## Approve new document versions before publishing

Off by default. When on, a newly uploaded version stays inactive until you approve it in the preview, so a badly read file never replaces a good one by surprise.

## Approval by another person

Off by default. When on, a version waiting for approval must be approved by someone other than the person who uploaded it (that person can still reject it); for a document read from a link, the person who set the link counts as its uploader. It applies to every version waiting for approval: with **Approve new document versions before publishing** on, always for the General Knowledge Base, and to versions still waiting after that setting was turned off. Approving your own upload while it is off is allowed and recorded in the logs.

## Read hidden Excel sheets

Off by default: sheets hidden in a workbook (often last year's data) are left out of answers, and the document's read warnings name them. Turn it on to include them; a workbook already read changes when you upload the same file again (it becomes a new version, also when it is identical) or after **Reprocess** (Super Admin). The document's pages show a sheet left out as **Hidden sheet**.

## Suggested follow-up questions

On by default. Shows 2–3 clickable questions under each answer, based only on what your documentation can answer.

## Passages read per answer

Empty by default: the platform value (8 unless the operator changed it) applies. For each question Mentis gives the AI the passages of your documentation (and of the General Knowledge Base) closest to the question; this number says how many, from 3 to 50. A passage is about half a page: 20 passages are about 10 pages, 50 about 25.

- **Raise it** (e.g. 15–30) when Users ask several things in one question, ask for summaries, or your procedures are long and split across many sections: with too few passages part of the question may find nothing.
- **Lower it** when answers mix in unrelated procedures.

More passages mean slower and more expensive answers, and longer answers may need a higher **Max answer tokens** (AI providers, Super Admin). The reranker always reads at least this many passages; above the platform's **Reranker candidates** each answer takes a little longer on the reranker (ask the Super Admin to raise it with you). Use **Test a question** on a document to see which passages a question finds.

Passages are found **by meaning and by words** together (hybrid search). The search by meaning finds "who do I call at night" in "on-call contacts"; the search by words finds what has little meaning but identifies one passage: a command flag such as `-PurgeType HardDelete`, a host name, an IP address, a rule or ticket ID, an acronym. Words that appear in many of your passages count little, rare ones count a lot. The two rankings are merged, then a reranker reads the best 30 passages together with the question and puts first the ones that answer it (a contacts table with a name before a sentence that only mentions the role). Nothing to set. **Test a question** shows for each passage whether it was found by meaning, by words, or both.

After the first search, an AI model (the search planner, see **LLM**, where **Search planning** says when it runs: by default only when the first search is not conclusive) reads the passages found and searches again for what is still missing, up to 3 times, in your customer's documents only: the inventory says NTR-DC01 is a Windows server, the FAQ says which EDR every Windows server runs. Up to 8 passages of **other documents of the same customer** can be added this way after the passages read per answer. This joins documents that never use the same words; the planner also reads the list of your customer's documents (names and section headings) and can search inside the one that should hold the answer, so **clear file names and headings** help (`SOC_FAQ.txt` with a heading per question, rather than `doc1.txt`). It works best when the same thing is named the same way in every document (host names, addresses, roles). **Test a question** reads one document, so it does not show these passages.

## Questions that ask several things

**Normal** by default. Decides how Mentis chooses the passages above.

Without it, Mentis takes the passages closest to the whole question. When a question asks two things at once ("how do I handle this CVE, and who is the on-call contact?"), the stronger topic can take every place and the other finds nothing, so the answer says it does not know.

With it, Mentis reads more candidates and picks them one at a time: each passage must be relevant to the question **and** add something the passages already picked do not say. Near-duplicates give way, and the second request gets its passages.

- **Normal**: the right balance for most customers. Questions about one thing get the same answers as before.
- **High**: more room for the second topic; use it if Users often combine requests. On a long procedure a step similar to another may give way to a different passage.
- **Off**: only the passages closest to the whole question, as in earlier versions.

It is an established search technique (*Maximal Marginal Relevance*): deterministic, no extra AI call, nothing to re-index. Splitting a question by its punctuation would be guesswork; this looks only at how similar the passages are. If a second request still finds nothing, ask it on its own or raise **Passages read per answer**.

## Integration lookups

Decides how Mentis chooses what to read in your customer's tools (ticketing, EDR, identity) when a User uses integrations with `#`. Both modes are read only, use only this customer's integrations, check every argument (ticket number, host, user) against its expected format, and record every lookup in the audit log. The answer is written in the same way in both modes, with citations, links to the records and the answer check.

### Standard (default)

Mentis decides the lookups **before reading any customer data**:

1. Identifiers with an unmistakable shape (ticket numbers, issue keys, alert ids) are read directly, without the AI model.
2. One short call to the AI model adds the lookups the question needs, such as a host, a user, open alerts or a search.

**Strengths**: works with every AI model, including internal ones (Ollama, vLLM/gpt-oss); costs one short model call per question; text written inside tickets and alerts can never trigger a lookup.
**Limit**: lookups do not build on each other. If a ticket names a host, Mentis does not read that host's alerts by itself: the User asks a follow-up question (*"and the alerts of that host?"*), which works because the previous answer is part of the conversation.

### Function calling

The AI model works through the lookups step by step: it reads each result and can ask for further lookups, for example the host named in a ticket and then that host's alerts, up to **3 steps and 8 lookups per question**. Identifiers in the question are still read first, without the model.

**Strengths**: one question can follow the thread (ticket → host → alerts → user sign-ins).
**Requirements**: an AI model with function calling: Anthropic and OpenAI models, and vLLM or Ollama models that support it. If the model or provider does not, Mentis uses Standard for that question and records `integration.tools_unavailable` in the logs; the User still gets an answer.
**Cost**: up to three model calls per question, instead of one.
**Risk to accept**: tickets and alerts can contain text written by users or attackers. The model is instructed to treat it as data, but such text can still lead it to an extra lookup: at most another read of **this customer's** data, read only and logged. It can never change anything, reach another customer or another address, or make the answer show a link that is not a record found.

### Who chooses

Function calling depends on the AI model, so it is chosen by whoever chooses the model: you, when the customer uses its own LLM chosen in **LLM**; otherwise a Super Admin. When you cannot change it, the page says why. A change applies to the next questions.

**Recommendation**: keep **Standard** unless Users often need to follow a ticket to its host or user in one question and the customer's model supports function calling.
