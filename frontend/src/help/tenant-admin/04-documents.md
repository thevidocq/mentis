# Documents

Upload your customer's procedures, escalation matrices, runbooks and playbooks. Mentis reads them, indexes them and finds the passages that answer Users' questions.

## The page

**Documents** is one page under one bar: the bar has the page title with the number of documents, **All** (download) and **Add document** (upload, link, or write one in Mentis).

- **Overview**, at the top: documents in use, pages read (and how many with OCR), passages searchable, questions asked in chats on this customer in the last 30 days and how many found nothing.
- **The documents**, as a table: name, category, state, version, size and date of the last upload. Search by name, and filter **All**, **In use** or **To review**; when documents have a category, a second filter shows one category (or those without one). Documents being written and not published yet are at the top under *Drafts*; then documents that need you (**Failed**, **To approve**, **Processing**) under *Needs attention*; then *In use*, then *Not in use*. A document written in Mentis has a pencil icon and is listed by its title. The table keeps its place while documents are processed: rows under *Needs attention* keep room for their checkbox, so nothing moves under the pointer when a status changes.
- **Below the table**: what needs attention, with a direct **Retry** or **Review**; content in use by file type, last indexed, oldest in use, pages to check; recent uploads and approvals. Select any line to open that document.

**A document opens on the whole page.** The bar shows where you are (**‹ Documents / category / name**: select **Documents** to go back to the table, which keeps your search and filters) and **‹ 2 of 24 ›** to open the previous or next document in the table's order. Below: its name and state with a line of facts (type, size, pages, how it was read, date), the actions, the **Read from a link** panel for documents added from a link, and four tabs: **Preview**, **Text read**, **Versions**, **Test a question**. Writing or editing a document also takes the whole page.

On a phone the page shows the table only (no overview); tap a document to open it, **‹ Documents** to go back.

## Upload

Select **Add document › Upload files**, or drop files on the table. You can upload several files at once; a single new document opens when it is uploaded.

Accepted: **PDF, DOCX, PPTX, XLSX, Markdown (.md, .markdown), plain text (.txt, read like Markdown), JSON, CSV, TSV, YAML (.yaml, .yml) and pictures (PNG, .jpg, .jpeg)**, up to 50 MB each. Empty files are refused.

- **Markdown** (exports of wikis such as Confluence, Notion, GitHub): one section per top-level heading; must be UTF-8 text.
- **JSON**: a file downloaded from Mentis as JSON (Documents → download → JSON) is read back with its own pages, so documentation moves between customers or installations as it was. Any other JSON (contact lists, escalation matrices exported from a tool) becomes readable text: one section per top-level key or per item, lists of records as tables. It must be valid UTF-8 JSON.
- **CSV / TSV** (contact lists, escalation matrices, shifts exported from Excel or a tool): read as one table, like an Excel sheet. Comma, semicolon, pipe and tab separators are recognised; a file without a consistent separator is read as one column of lines. Save as **CSV UTF-8**; up to 5,000 rows and 500 columns are read. In TSV, quotes are plain text.
- **YAML** (`.yaml`, `.yml`: Sigma rules, SOAR playbooks, configurations): one section per YAML document (separated by `---`), named after its `title`, `name` or `id`; the text is kept exactly as written, so Users can ask what a rule detects. Comments are kept with the document they precede. Must be valid UTF-8 YAML, at most 200,000 values.
- **Pictures** (PNG, JPEG: screenshots of a matrix, photos of a procedure, diagrams with text): read with OCR like a scanned page, with the confidence score; the picture is shown in the preview. At most 50 million pixels (e.g. 7000 × 7000). Check the **Text read** tab: OCR can misread small or blurred text. A picture with no readable text (a photo, a diagram without labels) ends as **Failed**: Mentis answers from text only.

Refused, with the reason shown:

- macro-enabled files (.docm, .xlsm, .pptm) and old formats (.doc, .xls, .ppt): save them in the modern format first
- password-protected or encrypted Office files
- files whose content does not match the extension

A PDF that only restricts printing or copying is accepted and read normally. A PDF that needs a password to open is stored but ends as **Failed** ("The file is password-protected"): remove the password and upload it again.

## Add from link

**Add document › Add from link** adds documentation published on a site: a wiki or documentation page, a Markdown or text file, a PDF, JSON, YAML or CSV, or a file on GitHub (paste the normal GitHub link of the file: Mentis reads its raw version).

1. Paste the **address** (https).
2. Optionally give a **name** (otherwise the page title or the file name).
3. Choose how often to **check for changes**: every 6 hours, every day (default), every week, or only with **Check now**.

Mentis reads the page at once: web pages are converted to text (menus, headers, footers and scripts are left out), then the document is read and indexed like an upload, with the same approval if your customer requires it.

The document shows **from link** next to its name and, above the tabs, the **Read from a link** panel: the address, **Check for changes** (change it there at any time), **Last check** with its result, **Next check** (not shown while the last check failed), and **Check now**.

- **The page changed**: a new version is created (note *Page changed*), approved like an upload when approval is on.
- **No change**: only *Last check* is updated; no new version.
- **The page cannot be read** (removed, moved, error, sign-in required): the version in use stays, the panel shows the reason in red and the document appears in **Needs attention** (*Link not read*) until a check succeeds.

What cannot be read: pages that need a sign-in, and pages that show their text only through JavaScript (single-page apps). Only public **https://** addresses are read, never private networks (documents are shared with all the customer's users). Pages larger than 20 MB, or the upload limit if lower, are refused; a very long page is read up to a size limit and says so at its end. A linked document gets its versions from the page only: **Upload a new version** is not offered. Deleting the document stops the checks.

## Write a document in Mentis

**Add document › Write a new document** writes a document here, without a file. It works like any other document: versions, approval, preview, Test a question, downloads, restore.

1. Choose a **form** to start from: **Blank**, **Procedure** (purpose and numbered steps), **FAQ** (questions and answers), **Checklist**, **Contacts** (a table of names, roles, phones) or **Reference table**. The form only gives a first outline: you can change everything.
2. Give it a **title** (it is the document's name, unique for the customer) and, if you like, a **category** (pick one already used or type a new one).
3. Write the **content**. The toolbar formats it: headings (H2, H3), bold, italic, bulleted and numbered lists (Tab indents an item), quote, code block, link (http, https or mailto: other kinds of link keep only their text, for safety), table (with buttons to add or remove rows and columns while you are in it), undo and redo. What you see is what Mentis reads.
4. If you select something else (another document, **Documents** in the bar, a menu, another customer) with changes not saved, Mentis asks **Leave without saving?** first: **Keep writing** goes back to the editor. **Save draft** keeps it for later: it is listed under *Drafts* and is **never used in answers**. **Discard draft** deletes it.
5. **Publish v1** creates the document. It is read and indexed like an upload of a Markdown file, and approved first if your customer requires approval.

To change it later, open it and select **Edit** (or **⋯ › Edit**). The editor opens with the version in use; the version in use stays until you **Publish** the next one (v2, v3…), with an optional **What changed** note shown in Versions. A change to the title renames the document. Every earlier version stays in **Versions**, where you can view, download or restore it: restoring makes it the version in use again, and the history is never lost. If you **Save draft** while editing, the document shows **Continue draft** instead of **Edit** until you publish or discard it. Publishing content identical to the version in use is refused (*Nothing has changed*).

A document written in Mentis changes only with **Edit**: uploading a file with the same name is refused, and **Upload a new version** is not offered. Uploaded documents and documents from a link are not edited here: their content comes from their file or page.

## Category

Any document can have a category (uploaded, from a link or written): select the category next to its name (**Add a category** when it has none), or **⋯ › Category**. Pick one already used for this customer or type a new one; leave it empty for none. The list can then show one category at a time.

## Actions

At the top of the document, under its name, one line sums up the version on screen: type and size, pages or sections, how it was read (native text or OCR), when it was uploaded, written or read from its link, and its note. Next to the name: **from link** or **written in Mentis**, and the category. Then:

- **Edit** (documents written in Mentis): write the next version; **Continue draft** when one is saved.
- **Approve vN** / **Reject**: when the latest version waits for approval.
- **Retry vN**: when the latest version failed (fix the cause first, e.g. the embedding service).
- **Stop vN**: while the latest version is queued or being processed, if you changed your mind. It stops within a few seconds and shows **Stopped**; what it had read is dropped and the version in use does not change. **Retry** processes it again, or delete it.
- Download icon: a menu with the formats of the version on screen: **Original** (the file as uploaded), **Markdown** (the text Mentis read, page by page, with a header: customer, version, file, date, SHA-256) and **JSON** (the same text plus the passages as indexed, with page and section: to import the documentation into another system). Markdown and JSON are available once the version has been read.
- **⋯**: **Upload a new version** (a file as the next version of **this** document, whatever its file name, same file type; not for documents read from a link or written in Mentis), **Rename** (for a written document: **Edit**, where the title is its name), **Category**, **Versions and restore**, **Delete document**.

Warnings about how the file was read (for example *only the first 5,000 rows were read*) appear under the header. When you view an older version, a note next to the tabs takes you back to the version in use.

## Download all

**All** (download icon) in the bar downloads a ZIP with every document **in use** of the customer, in the format you pick: originals, Markdown or JSON. A `manifest.json` in the ZIP lists the files, their versions and how many documents were left out (waiting for approval, not read yet, or failed). Each ZIP is limited to 300 MB of content in every format (set by the administrator), and one ZIP is prepared at a time: if another one is being prepared, try again in a minute. Every download is in the audit log.

## Versions

Uploading a file with the **same name** as an existing document (or with **Upload a new version** in ⋯) adds a new version. Only one version is **in use** at a time; older ones stay available.

| State | Meaning |
| --- | --- |
| Queued / Processing | Mentis is reading and indexing the file |
| Active | The version answers use |
| Waiting approval | Read, waiting for you to approve it |
| Archived | An older version, not in use |
| Rejected | You rejected it |
| Failed | Could not be read or indexed; the error is shown. Use **Retry** after fixing the cause |
| Stopped | Stopped by an administrator while queued or processing. **Retry** or delete it |

A failed or rejected version never replaces the one in use.

**Identical files are refused**, whatever their name and type: Mentis compares the content (SHA-256 of the file) with every document and version of the customer and says which one it matches: *identical to Escalation.pdf v2* (already uploaded under another name), *identical to the active version*, *waiting for approval* (approve or reject that one), or an older version (restore it from **Versions** instead of uploading it again). Versions that could not be read or were rejected do not count: you can upload the same file again. With **Read hidden Excel sheets** on, a workbook read with hidden sheets left out does not count either, so uploading it again reads them. Another customer may hold the same file. A file saved again by its program (for example a Word document reopened and saved) usually has a different fingerprint even with the same text, so it is accepted as a new version.

A document can be deleted even while it is being processed: the deletion is immediate and the worker stops at its next step.

If the worker stops in the middle of a document (restart, crash, timeout), the version becomes **Failed** with "Processing was interrupted" within about half an hour: use **Retry**. A version left **Queued** because its job was lost is queued again automatically.

The **Versions** tab lists them all: **View** one in the preview, download it, **Make active** an older one, approve, reject or retry. A version still waiting while a **newer** one is in use cannot be approved (it would put older content back): it shows *Newer version in use*; reject it, and upload it again if its content is still needed.

## Preview and Text read: check what Mentis read

**Preview** shows each page as in the original (PDF) or the picture itself (PNG, JPEG); for the other formats, which have no page image, it shows the text read. **Text read** always shows the extracted text, with headings and tables, and how it was read: native text or **OCR** with its confidence, and the tables found. Move between pages, sections (Word and Markdown at top-level headings, JSON per key or item, YAML per document), slides, sheets or tables (CSV) with **‹ ›**.

Warnings next to the page number need a look:

- **Low OCR confidence**: a poor scan; the text may contain errors
- **No text**: nothing could be read (blank page or unreadable image)
- **Merged cells** (Excel): check that values landed in the right columns
- **Truncated**: only the first part was read (very large sheets or documents)

Text inside images in slides (screenshots, diagrams) is read with OCR and shown as "Text in image".

## Test a question

In **Test a question**, type a question a User would ask (for example "who is the on-call contact for high severity?") and select **Find passages**. Mentis shows the passages of the version on screen it would use, with the page and how they were found: **meaning** with the similarity in percent, **words** when they contain words of the question (a host name, a command, an ID), or both. When the reranker is on, **relevance** comes first: how well the passage answers the question, read together with it; the passages are in that order. Select the page button to open it in the preview.

- Use it before approving a new version, to check that the important answers are found.
- If nothing relevant comes back, the text may be poorly read (check the warnings) or the answer is not in the document.
- It works on pending versions too; Users only ever get answers from the version in use.

## Approval before publishing

If **Approve new document versions before publishing** is on in **Settings**, new versions wait in **Waiting approval** and the document shows under *Needs attention*. Check it in **Preview** and **Test a question**, then choose **Approve** or **Reject** at the top. With **Approval by another person** on, the person who uploaded the version can reject it but not approve it.

**Several at once:** under *Needs attention* each version waiting for approval has a checkbox, and **Select all to approve (N)** ticks them all (only the documents the search shows). Then **Approve N** or **Reject N**. Each version follows the same rules as one at a time and has its own entry in the logs; one that cannot be done (your own upload with *Approval by another person*, a newer version already in use) is named with the reason above the list, and the others go ahead. Up to 200 at a time.

The same for **failed** versions: **Select all failed (N)**, then **Retry N** (processed again) or **Delete N** (after a confirmation). Deleting a failed version removes its document only when it has no other version: a document in use keeps its version in use.

If the embedding service or Qdrant does not answer for a moment (restarting, busy), processing tries again a few times, for about a minute, before a version is marked **Failed**.

## Rename and delete

From **⋯**:

- **Rename**: later uploads with the new name become new versions of it.
- **Delete document**: deletes the document with all its versions, stored files and its draft, if any. Answers stop using it.

> Tip: prefer native PDFs and Office files over scans. Scans are read with OCR and can contain errors; check them in Text read.
