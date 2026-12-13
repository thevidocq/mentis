# Using the chat

## Ask a question

1. Click **+** (New chat), next to the search box. On a phone, the **+** at the top right does the same.
2. Choose the customer: type `@` and pick it from the list (arrows and Enter work), or click the customer button under the box: a small search field opens on top of the list, ready to type; part of a name is enough ("gar" finds Garda Logistica), the arrows and Enter choose, Esc closes. When you have several customers, **All my customers** (or **All customers**) is the default.
3. Write the question and press **Enter**. **Shift+Enter** starts a new line.

When you scroll up to read earlier answers, a round button with a down arrow appears at the bottom centre of the chat: click it to go back to the latest message.

> The customer is fixed with the first message. After that, typing `@` shows the list in grey: start a new chat to ask about another customer. This keeps answers about different customers from mixing.

With a customer selected, Mentis searches that customer's documentation **plus the General Knowledge Base**: general knowledge shared by all customers (threat-handling procedures, playbooks, best practices). Everyone uses it, nothing to tick. With **All my customers** it searches every active customer assigned to you, plus the knowledge base when every one of them uses it. **General Knowledge Base** at the end of the `@` list asks the knowledge base alone.

## How Mentis finds the passages

Mentis does not read every document for every question. It finds the passages that answer it in four steps:

1. **By meaning**: "who do I call at night" also finds "on-call contacts" and "reperibilità".
2. **By words**: host names, IP addresses, commands and their options, rule and ticket IDs, acronyms (NTR-DC01, 10.20.1.10, `-PurgeType HardDelete`, RDP) are found as written. Rare words count a lot; words found everywhere count little.
3. **Read again with your question**: the best 30 passages are read one by one together with your question, and the ones that really answer come first (the contacts table with a name, before a sentence that only mentions the role).

4. **Looking for what is missing**: an AI model reads the passages found and, when something needed is not there, searches again with the words the passages give, up to 3 times. *Which EDR does NTR-DC01 have?* finds the host in the asset inventory (a Windows Server 2022), then the FAQ that says every Windows server runs Microsoft Defender, which never names NTR-DC01. *Is the customer portal reachable from the internet?* finds the portal (NTR-WEB01, 172.16.30.5), then the firewall rule for 172.16.30.5, which never says "portal". The answer then joins the two and cites both: "NTR-DC01 runs Microsoft Defender, as a Windows server [1, 2]". It can also point a search at the document that should hold the answer, from the list of your customer's documents (names and section headings), and takes one passage per document so different documents are read. The model only chooses what to search, in your customer's documents only; the answer is still written and checked against the sources as usual.
5. **Searching for what the answer says is missing**: when the first draft says the documentation does not cover something ("the documentation does not name the infrastructure on-call"), Mentis searches for exactly that before showing the answer. If it finds it (the contacts document naming the on-call), the answer is written again with it; if the new draft says something else is missing, that is searched for too, at most twice in all; if nothing is found, the sentence stays, and then the documentation really lacks it. Not when your administrator set **Search planning** to Off.

The best passages, 8 unless your Tenant Admin changed it, go to the AI model, which answers only from them, **in the language of your question**. A very short question ("SLA P1?") takes the language of your earlier questions in the chat; the first question of a new chat ("KRBTGT?"), the language of your questions in your other chats.

Tips:

- **Write names and codes exactly** as in the documents (`NTR-FS01`, `rdp-block`, `INC0042`): they are found by their words.
- **One thing per question** gets more precise passages than three things in one.
- **In a chat, a short follow-up** ("And his number?", "And the archive?") is understood with the question before it. If the answer seems to be about something else, ask again with the full name.
- **Not found** although you know the procedure exists: ask with the words the document uses (its title, the role, the host name). If it still is not found, tell your Tenant Admin: in **Test a question** they can see which passages your question finds.

## The Knowledge Base switch

Next to the customer, the **Knowledge Base** chip is on by default (✓). To answer only from the customer's documents, tap it and confirm **Turn off for this chat**: the chip shows crossed out and the following questions of that chat ignore the knowledge base. Tap it again to turn it back on. A new chat always starts with it on. (A customer can also turn the knowledge base off for all its chats in its Settings.)

## Live data from the customer's tools (#)

In a chat on **one customer**, Mentis can also read the customer's ticketing, EDR and identity tools (ServiceNow, Jira, CrowdStrike, Microsoft Defender, Trend Vision One, Microsoft Entra ID), if its Tenant Admin connected them.

1. Type `#` (or click **Integrations** under the box) and pick one or more of the customer's integrations. The chip shows what is chosen; click it again to change the choice for the next questions.
2. Ask as usual, for example *What is the status of INC0012345?*, *Open alerts on WS-042?* *Is there a procedure for the alert WB-14-20261126-00003?* or *Is mario.rossi@acme.com blocked, and where did he sign in from?*
3. Ticket numbers (INC…, SOC-123), alert ids and similar are looked up directly; for host names, IP addresses and searches the AI model decides which lookups help.

The answer cites the records like documents: their numbers open the **Sources** panel, marked *live*, with **Open in ServiceNow** (or the product) and further links, for example the device or the IP page. The record's id in the answer is a link too, and when the answer does not link a record it cites, an **Open:** line under the answer does. Only links to the records found are clickable: any other address in an answer is shown as plain text.

- Everything is **read only**: Mentis never changes a ticket, a device or an alert.
- Data is read at the moment of the question. Lookups that fail or find nothing are named in a short line in italics under the answer, for example *CrowdStrike (EU) timed out*.
- With **All my customers**, or on the General Knowledge Base alone, there are no integrations: start a chat on one customer.
- Each lookup is in the audit log (which integration and which ticket, host or alert; never the answer).

## Read the answer

- Each answer sits in a light frame. The small line above it says **which customer** it refers to. With All customers, an answer covering several customers names each one.
- Every statement ends with a number like **1**: click it to open the **Sources** panel on the right, on that passage. When several steps in a row come from the same passage, the number is shown once (on their heading, or on the last step). Several sources side by side show as one chip, for example **2–6**.
- The small **Sources** button under the answer says how many documents and sections were used; click it to open the panel. It lists each document (with its version) and the cited sections; click a section to read the exact passage. The customer is shown only when the answer mixes customers or uses the General Knowledge Base. Close it with **×** or **Esc**. On a phone it fills the screen.
- A customer's own procedure wins over the General Knowledge Base; when they differ, the answer says so.
- **Not found**: if the documentation in use does not cover the question, Mentis says so, in your language, and does not guess. Ask your Tenant Admin to add the missing procedure.
- **Declined**: the AI model refused the request, for example one asking it to ignore its rules or to give out passwords or other credentials. It is not a fault: ask about the documentation in your own words. Administrators see these requests in the logs. A greeting gets a short guide to what you can ask, without the *Not found* badge.
- **Not searched: <customer>** under an *All customers* answer: that customer chose its own AI model, and its documentation goes only to that model. Ask in a chat on that customer.
- **While the answer is written** the chat shows what Mentis is doing, step by step: *Reading the customer's tools…* (with `#` integrations), *Searching the documentation…*, *Reading the best passages…*, *Looking for what is missing…*, *Writing the answer…*, *Searching for what the answer says is missing…*, *Checking the answer against the sources…* and, if a first draft did not match, *Writing the answer again…*. After 5 seconds the time passed is shown too. These are the real steps, recorded by the server as they start: a long wait on one step tells you where the time goes (a slow model, a slow reranker). You can leave the page or reload it: the answer goes on and shows when you come back. You can ask the next question once it is there. If Mentis is restarted while writing, the answer says it was interrupted: ask again.
- **Tables in an answer**: the arrow at the top right of a table downloads it as a CSV file (`mentis_<customer>_<date>.csv`) that opens directly in Excel: the text of the table as you see it, without the source numbers. A cell that a spreadsheet would run as a formula starts with an apostrophe, so nothing in it runs. The file is made in your browser.
- Under each of your questions: **Copy** puts it on the clipboard; **Edit** (greyed while an answer is being written) puts it in the box below, to change it and ask again (the earlier answer stays). Next to them, the time you asked (with the day when it was not today).
- At the end of the answer: up to three **suggested questions** under the label *Follow-up:* (one click asks them) and, bottom right, the name of the AI model that wrote it (the model itself, such as *Claude Sonnet 5.5*) with the time you waited for the answer (search included), and the name of the one that checked it. Under the answer: thumbs up / thumbs down buttons to rate it, copy, and the time of the answer. *Self-checked* means the model that wrote the answer also checked it, a weaker check: it happens when the customer's own AI model is chosen and no checker is chosen for the customer (the customer's model comes before the default checker). A Tenant Admin or Super Admin can choose a checker in the customer's AI settings.

## The answer check

A second check compares each answer with its sources. Every statement of an answer comes with its own source number, so the check knows exactly which passage each sentence comes from. A value or statement that may not match is **underlined in yellow** in the answer. Point at the underlined text (or tap it on a phone, or reach it with Tab and press Enter) to see what the check found about it; each underline has its own box. A wrong value is underlined where it is written; a whole statement, or a whole table row (every cell of it), when the problem is the statement:

- **Value not in the sources** (Level 1): a contact, time, code or other value is not in the passage that statement cites (a value found only in another passage, for example a ticket, does not count); when the source leaves no doubt it shows the right value ("the source says 30 minutes").
- **Value of another fact** (Level 1 + 2): the value is in the sources, but for something else (the P1 time given for P2, the lockout threshold given as the number of attempts); the right value is shown.
- **Value of another row** (Level 1 + 2): a cell or a name belongs to another row of the source table (the backup given as primary, the status of the other ticket); the source's value is shown.
- **Command not as in the sources** (Level 1): a command line is not written as in the source: a flag or argument added, dropped or moved, or a command the source says not to run.
- **Name not in the sources** (Level 1): a person's name that no document of the customer gives (another customer's contact, for example).
- **Name from another document** (Level 1 + 2, a grey dotted underline, not a warning): the name is in another document of the customer, but not in the passage the statement cites, and the model did not accept the statement: check that the name belongs there. A line under the answer counts these names. The model is shown where the customer's documentation writes the name, so the customer's own company name, or a person named for the role the passage gives (the CISO), is accepted and nothing is shown.
- **Address not in the sources** (Level 1): the answer gave an address no source has; it was removed (*[link removed]*).
- **Not supported by the sources**: a model re-read the answer and the passage (Level 2), with its reason: for example the statement says the opposite of its passage (*allowed* where it says *forbidden*), drops an *only*, or gives another time. Also (Level 1) a statement from the General Knowledge Base while the customer's own documentation covers the same thing (check the customer's procedure: it wins).
- **No source cited** (Level 1): the statement cites no passage, so nothing could verify it.
- **Written in another language** (Level 1, a line under the answer): the answer is not in the language of your question. It says nothing about the facts; ask again, or ask for the answer in your language.
- **Wrong source cited** (Level 1, 2 or both): the statement is right, but its number points to the wrong passage; **Open passage** opens the one that has it (added to the Sources when the answer did not cite it).
- **Source corrected by the check** (a grey line under the answer): a statement was right but cited the wrong passage, or none; the check found the passage that states it and the answer now cites it. The line says which statement and what it cited before. While the check runs, the number may change on its own.

Customer names and the *General Knowledge Base* show in *italics* in answers: they say where a fact comes from and are never checked as values.

**Open passage ›** in the box opens that passage in **Sources**. **Level 1** means exact checks without a model: values (contacts, codes, commands) and sources; **Level 2** a model that reads the meaning; **Level 1 + 2** both: say which when you report a problem.

What needs reading rather than matching (a time written another way, a value that may belong to another row, a "not" or an "only", the wrong source) is shown only when the model agrees it is wrong, so "quindici minuti" for "15 min" is not flagged. When the model check is off or not available, these are shown anyway: verify them in the sources.

Under the answer, one line sums it up:

- **✓ Matches the sources**: everything shown was checked (text, headings, code blocks and table rows), every statement cites a source, and every value and statement was found in the passages it cites.
- **⚠ N statements may not match the sources: check the marked ones.** (names from another document are counted on a line of their own)
- **Unverified answer**: it cites no source at all (a second line may add *Check not available*: there was nothing to check it against).
- **A first draft did not match the sources and was written again.** (some customers): the answer shown is the second draft, which passed the check.
- While the answer is written, the last step is *Checking the answer against the sources…*: the answer appears only when the check is done, so what you read, copy or share does not change afterwards.
- **Check not available**: the check could not run, or its reply could not be read; verify the sources yourself.
- **N statements were not checked**: a very long answer has more statements than the check reads; verify those in the sources.
- **No line at all**: the answer check is off for this customer; verify the sources yourself.

The check reads values the way people write them: "14 November 2026" and "10/14/2026" are 2026-10-14, "un'ora" is 60 minutes, an IPv6 address in its long form is the same address. It also flags, with no AI model involved, a statement with no source ("Reboot the host."). The summary line counts statements, not problems.

For some customers an answer that does not match its sources is not shown at all: you get *Not found* with "did not match the sources" (also for an answer that cites no source). There an answer too long to be checked in full is not shown either, nor one that could not be checked ("could not be checked": the answer check was not available, try again later). In an *All customers* chat the strictest setting of your customers applies. A sentence saying what the documentation does not cover ("The documentation does not cover medium incidents") needs no citation, and is not checked by the model; neither is a heading that only names a topic ("Triage"). A heading or sentence with a value of its own (a time, a number, a contact) is checked like any statement.

Items of a list take the citation of their heading: under "If it is a true positive [2]", each step counts as citing passage 2 and is checked against it. A code block takes the citation of the line above it; a table row without one takes those of the other rows, else of the line above the table. Commands in code blocks and every cell of a table are checked like the text; a problem inside a code block is listed under the answer, since the code is shown exactly as written. An answer from the **General Knowledge Base** is a normal answer, not a warning: the source is shown above it. An answer that reached the AI provider's length limit ends with a note saying it was cut: ask for the rest.

> Always check the source before acting on a contact or a time. Answers come only from the documents, but the documents can be out of date.

## Share a chat

**Share** at the top right of a chat (on a phone, the share icon next to **+**) creates a link to send to a colleague, for example at a shift change.

- The link opens the chat **read-only**, with its sources. Only colleagues **signed in to Mentis** can open it, and only if they see the chat's customer; for an *All customers* chat, every customer it searched (the link closes if you no longer have any customer). It also closes when the chat's customer is disabled, and you cannot share a chat on a customer you no longer have. Answers that used a customer they do not see (or one disabled or deleted) stay hidden, with their questions (and the title becomes *Shared chat* when the first question is one of them). It reopens when the customer is enabled again.
- Copy the link when you create it: for security Mentis does not keep it. **New link** creates another one and the old one stops working; **Revoke link** stops it. A link expires after 30 days, or when the chat is deleted.
- Whoever opens it cannot add questions or see your ratings. Creating, revoking and opening links is in the audit log.

## Hide the chat list

On a computer, the round button with **‹** just right of the chat list, at mid-height, hides the list, so the chat takes the whole width. The same button with **›** on the left edge shows it again. Mentis remembers your choice on that device.

## On a phone

The chat fills the screen. The ☰ button at the top left opens the history; **+** at the top right starts a new chat.

## History

- Past chats are in the left sidebar, grouped by day, with their customer under the title.
- **Search** finds chats by title or by words in the messages (in *All customers* chats too, for the answers you can still read).
- Hover a chat to **rename** it (the new title is kept) or **delete** it.
- The title is your first question.

## When something goes wrong

- **The answer could not be generated**: the AI model or the document search did not respond. Click **Retry**. If it keeps failing, tell your administrator: the technical cause is in the Super Admin's Logs.
- **This customer is no longer available**: the customer was disabled, deleted or removed from your account. Start a new chat.
- **This answer is hidden**: the answer used the documentation of a customer that is no longer assigned to you. Your question stays; the answer, its sources and suggestions do not.
- **This answer was removed**: a document or version it used (cited or only read) was deleted or removed by retention (a document uploaded by mistake, for example), also while the answer was being written, or its customer was deleted. In a shared chat the viewer sees the same note; an exchange that used a deleted customer is left out of the shared chat, with its question. Your question stays; ask again to get an answer from the documents in use.
- **Integrations** is greyed out: the chat is on several customers, or the customer has no integration yet (ask your Tenant Admin).
