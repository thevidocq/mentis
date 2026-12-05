/** A model's name as people know it, from the model id that wrote or checked an answer (0.10.2):
 * "claude-sonnet-5-5" -> "Claude Sonnet 5.5". The name of an AI provider entry is a label an admin
 * types and may not match its model ("Claude Haiku" set to claude-sonnet-5-5), so the chat never
 * shows it. Ids it does not know are shown as they are. */
export function modelName(model?: string | null, fallback?: string | null): string {
  const id = (model ?? "").trim();
  if (!id) return fallback ?? "";
  const base = (id.split("/").pop() ?? id)
    .replace(/^(?:[a-z]+\.)?anthropic\./i, "")  // Bedrock: "anthropic.claude-...", "eu.anthropic.claude-..."
    .replace(/(?:-v\d+(?::\d+)?|@\d+|-\d{8}|-latest)$/i, "");  // version, date or alias suffixes
  const cap = (w: string) => w[0].toUpperCase() + w.slice(1).toLowerCase();
  const now = /^claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?$/i.exec(base);  // claude-sonnet-5-5
  if (now) return `Claude ${cap(now[1])} ${now[2]}${now[3] ? `.${now[3]}` : ""}`;
  const old = /^claude-(\d+)(?:-(\d{1,2}))?-([a-z]+)$/i.exec(base);  // claude-3-5-sonnet
  if (old) return `Claude ${cap(old[3])} ${old[1]}${old[2] ? `.${old[2]}` : ""}`;
  return id;
}
