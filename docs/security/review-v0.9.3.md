# Security review v0.9.3

A pass before a penetration test, focused on what changed since the last review (documents written in Mentis, 0.9.0–0.9.2) and on the dependencies. Every fix has a test; the end-to-end suite now runs under the production security headers, so a Content-Security-Policy violation fails it.

## Fixed

| ID | Severity | Finding | Fix |
|---|---|---|---|
| S-1 | High | **react-router 6** (all of 6.x, no patched 6 release): open redirect through `<Link>`/`useNavigate` with a backslash or a tab, constructor injection in error deserialization. | react-router-dom **7.18.7** (`BrowserRouter` API unchanged); `npm audit`: 0 vulnerabilities. |
| S-2 | Medium | Build and test tools with advisories (vite 5: path traversal in the dev server; vitest 2/tinypool: code execution through the UI server and worker options; esbuild: dev server readable by any site). Not in the production image, but reported by any scanner of the repository. | vite 8.4, vitest 5.1, @vitejs/plugin-react 6.3, jsdom 31; lock file regenerated, so indirect packages are current too. |
| S-3 | Medium | **Content-Security-Policy violations in production**: the editor (TipTap) injected a `<style>` element, blocked by `style-src 'self'` and reported in the console on every editor opening. | `injectCSS: false`; its rules are in the app's stylesheet (`write/write.css`). The policy is unchanged, no `unsafe-inline`. |
| S-4 | Medium | **Links with a dangerous scheme survived in written documents**: the editor refused them as links but kept the Markdown text (`[x](javascript:…)`, `data:`, `vbscript:`, `file:`), so a downloaded `.md` opened in another tool could make it a link again. Mentis itself never made them links (http/https allowlist in the chat and preview). | Server-side allowlist (`written_docs.strip_unsafe_links`, OWASP): only `http`, `https`, `mailto`, relative links and anchors keep their link; others keep their text. The URL is read as a browser reads it (HTML entities decoded, spaces and control characters inside the scheme ignored), labels with nested brackets and destinations with balanced parentheses (CommonMark) included, repeated until nothing changes. Applied to drafts and published versions. |
| S-5 | Low | Drafts had no bound: an administrator's script could fill the database with stored text never used anywhere. | At most 200 drafts per customer (409 beyond). |
| S-6 | Low | Dependency floors were older than the versions in use, and the Docker layer that installs Python packages is cached until the list changes: an installation built before an advisory kept the vulnerable versions. | Floors raised to the current versions (pip-audit clean); the changed list makes the next build reinstall every package. |
| S-7 | Low | (Found by the new end-to-end checks.) After closing the editor, the documents page moved once the list had reloaded, undoing a move the person made meanwhile (a draft opened at once was closed again). Same pattern after an upload and after Add from link. | A move after awaiting happens only if nothing moved since (`documents/moves.ts`). |
| T-1 | — | The end-to-end tests ran against a preview without the production headers, so CSP problems could only show in production. | The Vite preview serves the headers read from `security-headers.conf` (one source); the tests fail on any CSP report and no longer evaluate strings in the page. |

## Checked, nothing to change

- **Tenant isolation of the new endpoints**: drafts, written content, categories and Edit resolve the tenant first and filter every query by it; a draft of one customer is 404 under another (test), and the authorization matrix covers every new route for every role.
- **Stored XSS in written documents**: raw HTML in Markdown (`<script>`, `<img onerror>`, `<iframe>`, `<svg onload>`) is dropped by the editor's schema; the preview and the chat render text through React and link only allowlisted http(s) addresses; no `dangerouslySetInnerHTML`, `eval` or `new Function` in the frontend.
- **Logs**: writing, editing, drafts and categories are audited without the content (test).
- **Python dependencies** (base, worker, docling, dev): `pip-audit` clean on a fresh resolution.

## Remaining, by design or out of scope

- Uploaded Markdown files are stored as uploaded (a file is the customer's own document); Mentis never renders their raw HTML or non-http links.
- Administrators can publish many versions, each processed by the worker; publishing is limited to Tenant Admins of that customer and audited.
