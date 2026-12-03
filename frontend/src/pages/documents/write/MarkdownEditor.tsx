import { EditorContent, useEditor, useEditorState, type Editor } from "@tiptap/react";
import { useState } from "react";
import { Icon, type IconName } from "../../../components/Icon";
import { EXTENSIONS } from "./extensions";

interface Props {
  initial: string;                       // Markdown
  onChange: (markdown: string) => void;
  label: string;                         // accessible name of the writing area
}

/** A WYSIWYG editor that reads and writes Markdown: headings, bold, italic, lists, quotes, code,
 * links and tables from the toolbar, no Markdown to type (0.9.0). */
export function MarkdownEditor({ initial, onChange, label }: Props) {
  const editor = useEditor({
    extensions: EXTENSIONS,
    content: initial,
    contentType: "markdown",
    // No <style> element injected at run time: the CSP allows only the app's own stylesheets
    // (style-src 'self'); the rules TipTap would inject are in write.css (0.9.3).
    injectCSS: false,
    editorProps: { attributes: { class: "md-editor-body", "aria-label": label, "aria-multiline": "true", role: "textbox" } },
    onUpdate: ({ editor: e }) => onChange(e.getMarkdown()),
  });
  if (!editor) return null;
  return (
    <div className="md-editor">
      <Toolbar editor={editor} />
      <EditorContent editor={editor} />
    </div>
  );
}

function Toolbar({ editor }: { editor: Editor }) {
  const [linking, setLinking] = useState<string | null>(null);
  const s = useEditorState({
    editor,
    selector: ({ editor: e }) => ({
      h2: e.isActive("heading", { level: 2 }), h3: e.isActive("heading", { level: 3 }),
      bold: e.isActive("bold"), italic: e.isActive("italic"), bullet: e.isActive("bulletList"),
      ordered: e.isActive("orderedList"), quote: e.isActive("blockquote"), code: e.isActive("codeBlock"),
      link: e.isActive("link"), table: e.isActive("table"),
      undo: e.can().undo(), redo: e.can().redo(),
    }),
  });
  const c = () => editor.chain().focus();
  const btn = (icon: IconName, title: string, on: boolean, run: () => void, disabled = false, text?: string) => (
    <button type="button" className={`md-tool${on ? " on" : ""}`} title={title} aria-label={title} aria-pressed={on}
      disabled={disabled} onMouseDown={(e) => e.preventDefault()} onClick={run}>
      {text ? <span className="md-tool-text">{text}</span> : <Icon name={icon} size={15} />}
    </button>
  );
  function applyLink() {
    const url = (linking ?? "").trim();
    if (!url) c().extendMarkRange("link").unsetLink().run();
    else c().extendMarkRange("link").setLink({ href: /^(https?:\/\/|mailto:)/i.test(url) ? url : `https://${url}` }).run();
    setLinking(null);
  }
  return (
    <div className="md-toolbar" role="toolbar" aria-label="Formatting">
      {btn("undo", "Undo", false, () => c().undo().run(), !s.undo)}
      {btn("redo", "Redo", false, () => c().redo().run(), !s.redo)}
      <span className="md-sep" />
      {btn("heading", "Heading", s.h2, () => c().toggleHeading({ level: 2 }).run(), false, "H2")}
      {btn("heading", "Subheading", s.h3, () => c().toggleHeading({ level: 3 }).run(), false, "H3")}
      {btn("bold", "Bold", s.bold, () => c().toggleBold().run())}
      {btn("italic", "Italic", s.italic, () => c().toggleItalic().run())}
      <span className="md-sep" />
      {btn("list", "Bulleted list", s.bullet, () => c().toggleBulletList().run())}
      {btn("listNumbers", "Numbered list", s.ordered, () => c().toggleOrderedList().run())}
      {btn("quote", "Quote", s.quote, () => c().toggleBlockquote().run())}
      {btn("code", "Code block", s.code, () => c().toggleCodeBlock().run())}
      {btn("link", "Link", s.link, () => setLinking(editor.getAttributes("link").href ?? ""))}
      {btn("table", "Insert a table", s.table, () => c().insertTable({ rows: 3, cols: 3, withHeaderRow: true }).run(), s.table)}
      {s.table && (
        <span className="md-table-tools" aria-label="Table">
          <button type="button" className="md-tool md-tool-wide" onClick={() => c().addRowAfter().run()}>+ Row</button>
          <button type="button" className="md-tool md-tool-wide" onClick={() => c().addColumnAfter().run()}>+ Column</button>
          <button type="button" className="md-tool md-tool-wide" onClick={() => c().deleteRow().run()}>− Row</button>
          <button type="button" className="md-tool md-tool-wide" onClick={() => c().deleteColumn().run()}>− Column</button>
          <button type="button" className="md-tool md-tool-wide danger" onClick={() => c().deleteTable().run()}>Delete table</button>
        </span>
      )}
      {linking !== null && (
        <span className="md-link-input">
          <input className="input" autoFocus value={linking} placeholder="https://… (empty removes the link)" aria-label="Link address"
            onChange={(e) => setLinking(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); applyLink(); } if (e.key === "Escape") setLinking(null); }} />
          <button type="button" className="btn btn-sm" onClick={applyLink}>Apply</button>
        </span>
      )}
    </div>
  );
}
