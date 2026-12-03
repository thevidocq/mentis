import type { IconName } from "../../../components/Icon";

/** The starting forms of a new document (0.9.0): only a first outline, everything stays editable.
 * Every form has the same fields: title, category and content (Markdown, written by the editor). */
export type FormKey = "blank" | "procedure" | "faq" | "checklist" | "contacts" | "table";

export interface DocForm {
  key: FormKey;
  label: string;
  hint: string;
  icon: IconName;
  content: string;
}

export const FORMS: DocForm[] = [
  { key: "blank", label: "Blank", hint: "Free text only", icon: "file", content: "" },
  {
    key: "procedure", label: "Procedure", hint: "Purpose and numbered steps", icon: "listNumbers",
    content: "## Purpose\n\nWhat this procedure is for and when to use it.\n\n## Steps\n\n1. First step.\n2. Second step.\n3. Third step.\n\n## Notes\n\nExceptions, contacts or references.",
  },
  {
    key: "faq", label: "FAQ", hint: "Questions and answers", icon: "help",
    content: "## First question?\n\nThe answer.\n\n## Second question?\n\nThe answer.",
  },
  {
    key: "checklist", label: "Checklist", hint: "Items to check", icon: "checklist",
    content: "## Before you start\n\n- First item to check.\n- Second item to check.\n\n## At the end\n\n- Last item to check.",
  },
  {
    key: "contacts", label: "Contacts", hint: "Names, roles, how to reach them", icon: "users",
    content: "| Name | Role | Phone | E-mail | When |\n| --- | --- | --- | --- | --- |\n| Name Surname | Role | +39 000 000 0000 | name@example.com | Office hours |",
  },
  {
    key: "table", label: "Reference table", hint: "Rows and columns of your own", icon: "table",
    content: "| Column 1 | Column 2 | Column 3 |\n| --- | --- | --- |\n| Value | Value | Value |",
  },
];

export const formOf = (key: string | null | undefined): DocForm => FORMS.find((f) => f.key === key) ?? FORMS[0];
