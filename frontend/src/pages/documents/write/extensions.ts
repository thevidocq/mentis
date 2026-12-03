import { Markdown } from "@tiptap/markdown";
import { TableKit } from "@tiptap/extension-table";
import StarterKit from "@tiptap/starter-kit";

/** The editor's document model (TipTap on ProseMirror) and its Markdown, read and written by
 * @tiptap/markdown: what the editor shows is exactly what the document's version holds (0.9.0).
 * Links open only http(s) and mailto addresses; nothing is executed from the content. */
export const EXTENSIONS = [
  StarterKit.configure({
    heading: { levels: [2, 3] },        // the title is the document's level-1 heading
    link: { openOnClick: false, autolink: true, protocols: ["http", "https", "mailto"],
      isAllowedUri: (url: string) => /^(https?:\/\/|mailto:)/i.test(url) },
    underline: false,                   // Markdown has no underline
  }),
  TableKit.configure({ table: { resizable: false } }),
  Markdown,
];
