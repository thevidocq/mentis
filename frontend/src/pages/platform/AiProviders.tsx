import { useEffect, useState } from "react";
import { api, errorText } from "../../api/client";
import type { LlmKind, LlmPreset, LlmProvider } from "../../api/types";
import { Icon } from "../../components/Icon";
import { Modal } from "../../components/Modal";
import { PageHead } from "../../layouts/AdminShell";
import { AddProviderMenu, USES, UseList, type Role } from "./AddProviderMenu";
import { ModelPicker, type ModelOption } from "./ModelPicker";

interface Form {
  id?: string;
  name: string;
  kind: LlmKind;
  base_url: string;
  model: string;
  api_key: string;
  api_key_set: boolean;
  saved_url?: string; // address the stored key belongs to
  reasoning_effort: string;
  max_tokens: string;
  context_window: string;
  price_in: string;
  price_out: string;
  is_default: boolean;
  role: Role;
}

// What each role is called where it appears: the default badge, the test, the default notice.
const ROLE: Record<Role, { card: string; does: string; badge: string; defaultName: string; first: string; useDefault: string; test: string }> = {
  answers: { card: "Answers", does: "Writes the answers in the chat.", badge: "Default", defaultName: "model for answers",
    first: "The first model becomes the default for answers.", useDefault: "Use as the default for all customers", test: "Asks for a one-word reply" },
  checker: { card: "Answer check", does: "Checks every answer against its sources.", badge: "Default checker", defaultName: "checker",
    first: "The first checker becomes the default checker.", useDefault: "Use as the default checker", test: "Checks a sample answer with a planted error" },
  planner: { card: "Search planning", does: "Reads the passages found and searches for what is missing.", badge: "Default planner", defaultName: "search planner",
    first: "The first planner becomes the default search planner.", useDefault: "Use as the default search planner",
    test: "Gives a sample question that needs a second search" },
};

const EMPTY: Form = { name: "", kind: "anthropic", base_url: "", model: "", api_key: "", api_key_set: false, reasoning_effort: "", max_tokens: "", context_window: "", price_in: "", price_out: "", is_default: false, role: "answers" };

const SECTIONS: { role: Role; title: string; text: string; empty: string }[] = [
  { role: "answers", title: "Answers", text: "The default answers for every customer unless the tenant chooses another one; a tenant can also set a fallback used when its LLM fails.",
    empty: "No model yet: the chat cannot answer until you add one." },
  { role: "checker", title: "Answer check", text: "Reads every answer and flags what is not in the sources (level 2). Customers choose in their LLM page what happens then.",
    empty: "No checker: each answer is checked by the same model that wrote it (or by the customer's own LLM), which tends to confirm what it wrote. Add a different model here for an independent check." },
  { role: "planner", title: "Search planning", text: "Reads the passages found and searches again for what they lack, so an answer can join two documents. Optional.",
    empty: "No planner: the model that answers plans the searches (or the customer's own LLM). Add one only to use a different model for this step." },
];

function toForm(p: LlmProvider): Form {
  return { id: p.id, name: p.name, kind: p.kind, base_url: p.base_url, saved_url: p.base_url, model: p.model, api_key: "", api_key_set: p.api_key_set,
    reasoning_effort: p.options.reasoning_effort ?? "", max_tokens: p.options.max_tokens ? String(p.options.max_tokens) : "",
    context_window: p.options.context_window ? String(p.options.context_window) : "",
    price_in: p.options.price_in != null ? String(p.options.price_in) : "", price_out: p.options.price_out != null ? String(p.options.price_out) : "", is_default: p.is_default, role: p.role ?? "answers" };
}

export function AiProviders() {
  const [items, setItems] = useState<LlmProvider[] | null>(null);
  const [kinds, setKinds] = useState<Record<LlmKind, string>>({} as Record<LlmKind, string>);
  const [presets, setPresets] = useState<LlmPreset[]>([]);
  const [form, setForm] = useState<Form | null>(null);
  const [deleting, setDeleting] = useState<LlmProvider | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [advanced, setAdvanced] = useState(false);
  const [limits, setLimits] = useState<ModelOption | null>(null); // the chosen model as the provider lists it (0.9.10)
  const [limitSource, setLimitSource] = useState<"provider" | "ollama_max" | null>(null); // where the window came from (0.9.12)
  const [changingUse, setChangingUse] = useState(false); // the use of a new model, chosen again in its form (0.11.3)

  const load = () => api<LlmProvider[]>("/llm/providers").then(setItems).catch((e) => setMsg({ ok: false, text: errorText(e) }));
  useEffect(() => {
    load();
    api<{ kinds: Record<LlmKind, string>; presets: LlmPreset[] }>("/llm/kinds").then((r) => { setKinds(r.kinds); setPresets(r.presets); }).catch(() => undefined);
  }, []);

  async function save() {
    if (!form || saving) return;
    setFormError(null);
    const options: Record<string, unknown> = {};
    if (form.reasoning_effort) options.reasoning_effort = form.reasoning_effort;
    if (form.max_tokens) options.max_tokens = Number(form.max_tokens);
    if (form.context_window) options.context_window = Number(form.context_window);
    if (form.price_in !== "") options.price_in = Number(form.price_in);
    if (form.price_out !== "") options.price_out = Number(form.price_out);
    const body: Record<string, unknown> = { name: form.name.trim(), kind: form.kind, base_url: form.base_url.trim(), model: form.model.trim(), options,
      is_default: form.is_default || firstOfRole(form.role, form.id), role: form.role };
    if (form.api_key) body.api_key = form.api_key;
    setSaving(true); // a double click must not add the provider twice
    try {
      await api(form.id ? `/llm/providers/${form.id}` : "/llm/providers", { method: form.id ? "PUT" : "POST", body });
      setForm(null);
      setMsg({ ok: true, text: "Saved." });
      load();
    } catch (e) {
      setFormError(errorText(e));
    } finally {
      setSaving(false);
    }
  }

  async function test(p: LlmProvider) {
    setBusy(p.id);
    setMsg(null);
    try {
      const r = await api<{ ok: boolean; reply?: string; error?: string }>(`/llm/providers/${p.id}/test`, { method: "POST" });
      const ok = p.role === "answers" ? `${p.name} answered: “${r.reply}”.` : `${p.name}: ${r.reply}.`;
      setMsg(r.ok ? { ok: true, text: ok } : { ok: false, text: `${p.name}: ${r.error ?? "the test failed"}.` });
    } catch (e) {
      setMsg({ ok: false, text: errorText(e) });
    } finally {
      setBusy(null);
    }
  }

  async function makeDefault(p: LlmProvider) {
    try {
      await api(`/llm/providers/${p.id}/default`, { method: "POST" });
      setMsg({ ok: true, text: `${p.name} is now the default ${ROLE[p.role ?? "answers"].defaultName}.` });
      load();
    } catch (e) {
      setMsg({ ok: false, text: errorText(e) });
    }
  }

  async function remove() {
    if (!deleting) return;
    try {
      await api(`/llm/providers/${deleting.id}`, { method: "DELETE" });
      setDeleting(null);
      load();
    } catch (e) {
      setDeleting(null);
      setMsg({ ok: false, text: errorText(e) });
    }
  }

  const set = <K extends keyof Form>(k: K, v: Form[K]) => form && setForm({ ...form, [k]: v });
  // The first model of a role is its default; adding another never changes the default by itself.
  const firstOfRole = (role: Role, id?: string) => !(items ?? []).some((i) => (i.role ?? "answers") === role && i.id !== id);
  const open = (f: Form) => { setForm(f); setFormError(null); setAdvanced(!!f.id); setLimits(null); setLimitSource(null); setChangingUse(false); }; // new: a preset fills the address

  return (
    <>
      <PageHead title="AI providers">
        <span className="spacer" />
        {/* First what the model is for, then its form for that use (0.11.3). */}
        <AddProviderMenu onPick={(role) => open({ ...EMPTY, role })} />
      </PageHead>
      <div className="page-body">
        <p className="muted" style={{ margin: 0 }}>
          LLMs used by Mentis: some <strong>write the answers</strong>, one <strong>checks them</strong> against the sources,
          one may <strong>plan the searches</strong> after the first one.
          Documents never leave Mentis except as the passages sent with each question.
        </p>
        {msg && <div className={msg.ok ? "notice" : "error"} role="status">{msg.text}</div>}
        {items && SECTIONS.map((sec) => {
          const rows = items.filter((p) => (p.role ?? "answers") === sec.role);
          return (
            <section key={sec.role} className="provider-section">
              <div className="provider-section-head"><h2>{sec.title}</h2><span className="muted small">{sec.text}</span></div>
              {rows.length === 0 ? <div className="notice muted">{sec.empty}</div> : (
                <div className="table-wrap">
                  <table className="provider-table">
                    <colgroup><col style={{ width: "20%" }} /><col style={{ width: "19%" }} /><col style={{ width: "16%" }} /><col style={{ width: "17%" }} /><col style={{ width: "8%" }} /><col /></colgroup>
                    <thead><tr><th>Name</th><th>Type</th><th>Model</th><th>URL</th><th>Key</th><th /></tr></thead>
                    <tbody>
                      {rows.map((p) => (
                        <tr key={p.id}>
                          <td><strong>{p.name}</strong> {p.is_default && <span className="pill accent">{ROLE[sec.role].badge}</span>}</td>
                          <td className="muted">{kinds[p.kind] ?? p.kind}</td>
                          <td className="mono">{p.model}</td>
                          <td className="mono small">{p.base_url}</td>
                          <td>{p.api_key_set ? <span className="pill ok">Stored</span> : <span className="pill">None</span>}</td>
                          <td>
                            <div className="actions">
                              {!p.is_default && <button className="btn btn-sm" onClick={() => makeDefault(p)}>Set as default</button>}
                              <button className="btn btn-sm" disabled={busy === p.id} onClick={() => test(p)}
                                title={ROLE[sec.role].test}>
                                <Icon name="zap" />{busy === p.id ? "Testing…" : "Test"}
                              </button>
                              <button className="icon-btn" aria-label={`Edit ${p.name}`} onClick={() => open(toForm(p))}><Icon name="pencil" /></button>
                              <button className="icon-btn danger" aria-label={`Delete ${p.name}`} onClick={() => setDeleting(p)}><Icon name="trash" /></button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          );
        })}
      </div>

      {form && (
        <Modal title={form.id ? `Edit ${form.name}` : `Add a model for ${ROLE[form.role].card.toLowerCase()}`} onClose={() => setForm(null)}
          footer={<>
            <button className="btn" onClick={() => setForm(null)}>Cancel</button>
            <button className="btn btn-primary" disabled={saving || !form.name.trim() || !form.base_url.trim() || !form.model.trim()} onClick={save}>Save</button>
          </>}>
          {/* What a model is used for is chosen from Add provider and never changes once saved (0.9.9, 0.11.3):
              a new one can still pick another use here without losing what was typed. */}
          {changingUse && !form.id ? (
            <div className="use-menu use-inline" role="menu" aria-label="What the model is for">
              <UseList current={form.role} onPick={(r) => { set("role", r); setChangingUse(false); }} />
            </div>
          ) : (
            <div className="use-line">
              <span className="use-icon"><Icon name={USES.find((u) => u.role === form.role)!.icon} size={18} /></span>
              <span><strong>{ROLE[form.role].card}</strong> <span className="muted small">· {ROLE[form.role].does}</span>
                {form.id && <span className="muted small"><br />Set when the model was added. For another use, add the model again.</span>}</span>
              {!form.id && <button type="button" className="link-btn" onClick={() => setChangingUse(true)}>Change</button>}
            </div>
          )}
          {!form.id && presets.length > 0 && (
            <label className="field">Start from
              <select className="input" defaultValue="" onChange={(e) => {
                const p = presets[Number(e.target.value)];
                if (p) setForm({ ...form, name: form.name || p.label.replace(/ \(.*\)$/, ""), kind: p.kind, base_url: p.base_url, model: p.model || "",
                  reasoning_effort: p.options.reasoning_effort ?? "", max_tokens: p.options.max_tokens ? String(p.options.max_tokens) : "" });
                setAdvanced(false);
              }}>
                <option value="" disabled>Choose a preset…</option>
                {presets.map((p, i) => <option key={p.label} value={i}>{p.label}</option>)}
              </select>
            </label>
          )}
          <label className="field">Name<input className="input" maxLength={80} value={form.name} onChange={(e) => set("name", e.target.value)} /></label>
          {/* The address of the API is a main setting (0.11.3): a preset fills it, it can always be changed here. */}
          <label className="field">API address (base URL)<input className="input mono" value={form.base_url} onChange={(e) => set("base_url", e.target.value)} placeholder="https://api.anthropic.com" />
            <span className="muted small">Where Mentis calls the model: the provider's API, or your own Ollama or vLLM server (e.g. http://ollama:11434).</span>
          </label>
          <label className="field">API key
            <input className="input" type="password" autoComplete="new-password" value={form.api_key} onChange={(e) => set("api_key", e.target.value)}
              placeholder={form.api_key_set ? "Stored — leave empty to keep" : "Not needed for local Ollama / vLLM"} />
            {form.api_key_set && form.saved_url && form.base_url.replace(/\/+$/, "") !== form.saved_url && !form.api_key && (
              <span className="error small">The URL changed: enter the API key again. A stored key is never sent to a new address.</span>
            )}
          </label>
          <ModelPicker kind={form.kind} baseUrl={form.base_url} apiKey={form.api_key} providerId={form.id} value={form.model} onChange={(v) => set("model", v)}
            onLimits={(m) => {
              setLimits(m);
              setLimitSource(m?.context_window ? "provider" : null);
              // The window the provider gives fills the field (a value typed by hand stays until another model is chosen).
              if (m?.context_window) { setForm((f) => (f ? { ...f, context_window: String(m.context_window) } : f)); return; }
              // Not in the list: Ollama says it in /api/show (0.9.12).
              if (m && form.kind !== "anthropic") {
                api<{ context_window?: number; source?: string }>("/llm/model-limits", { method: "POST",
                  body: { kind: form.kind, base_url: form.base_url.trim(), api_key: form.api_key || undefined, provider_id: form.id, model: m.id } })
                  .then((r) => {
                    if (!r.context_window) return;
                    setLimitSource(r.source === "ollama_max" ? "ollama_max" : "provider");
                    setForm((f) => (f ? { ...f, context_window: String(r.context_window) } : f));
                  }).catch(() => undefined);
              }
            }} />
          <div className="row" style={{ alignItems: "flex-end" }}>
            <label className="field" style={{ flex: 1 }}>Context window (tokens)
              <input className="input" type="number" min={1000} max={2000000} value={form.context_window} placeholder="unknown" onChange={(e) => set("context_window", e.target.value)} />
              {limitSource === "provider" ? <span className="muted small">Read from the provider.</span>
                : limitSource === "ollama_max" ? <span className="notice notice-warn small">The model's maximum, read from Ollama. Ollama may serve it with a smaller context (OLLAMA_CONTEXT_LENGTH or the model's num_ctx): set the value Ollama uses.</span>
                : form.context_window ? <span className="muted small">Set by hand (the provider does not say it).</span>
                : <span className="notice notice-warn small">The provider does not say it: set it by hand.</span>}
            </label>
            <label className="field" style={{ flex: 1 }}>Max answer tokens
              <input className="input" type="number" min={100} max={limits?.max_output ?? 128000} value={form.max_tokens} placeholder="16000 (default)" onChange={(e) => set("max_tokens", e.target.value)} />
              <span className="muted small">{limits?.max_output ? `This model writes up to ${limits.max_output.toLocaleString()}.` : "Empty: 16,000."}</span>
            </label>
          </div>
          <span className="muted small">When a model reads and writes in one window (gpt-oss on vLLM), Mentis lowers the answer tokens of a call so the prompt still fits.</span>
          {form.role === "checker" && (
            <span className="muted small">A small, fast model is enough. Fact-checking models such as Bespoke-MiniCheck (on Ollama) are recognised by name and used sentence by sentence.</span>
          )}
          {form.role === "planner" && (
            <span className="muted small">A fast model that follows instructions well is enough (Claude Haiku, GPT mini). Small local models write vaguer searches.</span>
          )}
          {firstOfRole(form.role, form.id)
            ? <span className="muted small"><Icon name="check" size={13} /> {ROLE[form.role].first}</span>
            : <label className="check"><input type="checkbox" checked={form.is_default} disabled={!!form.id && !!items?.find((i) => i.id === form.id)?.is_default}
                onChange={(e) => set("is_default", e.target.checked)} />{ROLE[form.role].useDefault}
                <span className="muted small"> (replaces the current one)</span></label>}
          <button type="button" className="advanced-toggle" aria-expanded={advanced || !form.base_url.trim()} onClick={() => setAdvanced(!advanced)}>
            <Icon name={advanced || !form.base_url.trim() ? "chevronDown" : "chevronRight"} size={14} />Advanced: API type, reasoning and prices
          </button>
          {(advanced || !form.base_url.trim()) && <>
          <label className="field">API type
            <select className="input" value={form.kind} onChange={(e) => set("kind", e.target.value as LlmKind)}>
              {Object.entries(kinds).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
            </select>
          </label>
          <div className="row" style={{ alignItems: "flex-end" }}>
            <label className="field" style={{ flex: 1 }}>Reasoning effort
              <select className="input" value={form.reasoning_effort} onChange={(e) => set("reasoning_effort", e.target.value)}>
                <option value="">Model default</option><option value="none">Off</option><option value="minimal">Minimal</option><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option>
              </select>
            </label>
          </div>
          <span className="muted small">How much the model reasons before answering. For a local thinking model (Qwen3.5 on Ollama) choose Off: it answers at once instead of spending thousands of tokens thinking. Not sent to Anthropic.</span>
          <div className="row" style={{ alignItems: "flex-end" }}>
            <label className="field" style={{ flex: 1 }}>Price input (USD / 1M tokens)<input className="input" type="number" min={0} step="0.01" value={form.price_in} placeholder="optional" onChange={(e) => set("price_in", e.target.value)} /></label>
            <label className="field" style={{ flex: 1 }}>Price output (USD / 1M tokens)<input className="input" type="number" min={0} step="0.01" value={form.price_out} placeholder="optional" onChange={(e) => set("price_out", e.target.value)} /></label>
          </div>
          <span className="muted small">Prices only feed the cost estimate in LLM usage. Leave empty for internal models.</span>
          </>}
          {formError && <div className="error">{formError}</div>}
        </Modal>
      )}
      {deleting && (
        <Modal title="Delete provider" danger onClose={() => setDeleting(null)}
          footer={<><button className="btn" onClick={() => setDeleting(null)}>Cancel</button><button className="btn btn-danger" onClick={remove}>Delete</button></>}>
          <p style={{ margin: 0 }}>Delete <strong>{deleting.name}</strong>? Tenants using it must choose another model first.</p>
        </Modal>
      )}
    </>
  );
}
