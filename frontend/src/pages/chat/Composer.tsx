import { KeyboardEvent, useEffect, useRef, useState } from "react";
import type { IntegrationOption, ScopeOption } from "../../api/types";
import { Icon } from "../../components/Icon";

interface Props {
  scopes: ScopeOption[];
  scope: ScopeOption | null;
  locked: boolean;          // the chat already has messages: the customer cannot change
  disabled: boolean;        // waiting for an answer, or the customer is no longer available
  disabledReason?: string;
  onScope: (s: ScopeOption) => void;
  onSend: (text: string) => void;
  useGeneral: boolean;      // the General Knowledge Base is searched with the customer
  onUseGeneral: (v: boolean) => void;
  integrations: IntegrationOption[];  // the customer's integrations that can be chosen with #
  selected: string[];                 // chosen for this chat
  onIntegrations: (ids: string[]) => void;
  fill?: { text: string; at: number }; // a question to edit (Edit on a question): put in the box, focused
}

const AT = /(^|\s)@([^\s@]*)$/;
const HASH = /(^|\s)#([^\s#]*)$/;
const TYPE_LABEL: Record<string, string> = { ticketing: "Ticketing", edr: "EDR", siem: "SIEM", identity: "Identity" };

export function Composer({ scopes, scope, locked, disabled, disabledReason, onScope, onSend, useGeneral, onUseGeneral,
  integrations, selected, onIntegrations, fill }: Props) {
  const [confirmOff, setConfirmOff] = useState(false);
  const gkbScope = scopes.find((s) => s.is_general);
  // Asking the knowledge base alone: no separate switch for it.
  const showGeneral = !!gkbScope && !!scope && scope.id !== gkbScope.id;
  const [text, setText] = useState("");
  // search: opened with the customer button, filtered in its own small field (0.10.6); else by "@word" in the box.
  const [picker, setPicker] = useState<{ filter: string; search?: boolean } | null>(null);
  const [hi, setHi] = useState(0);
  const ta = useRef<HTMLTextAreaElement>(null);
  const wrap = useRef<HTMLDivElement>(null);
  const pickerBox = useRef<HTMLDivElement>(null);
  const searchBox = useRef<HTMLInputElement>(null);
  const searching = !!picker?.search && !locked;

  const options = picker ? scopes.filter((s) => s.name.toLowerCase().includes(picker.filter.toLowerCase())) : [];
  // # integrations: only in a chat on one customer that has some.
  const oneCustomer = !!scope?.id && !scope.is_general;
  const [hashPicker, setHashPicker] = useState<{ filter: string; typed: boolean } | null>(null);
  const hashOptions = hashPicker
    ? integrations.filter((i) => `${i.name} ${i.product}`.toLowerCase().includes(hashPicker.filter.toLowerCase()))
    : [];
  const chosen = integrations.filter((i) => selected.includes(i.id));
  function toggle(id: string) {
    onIntegrations(selected.includes(id) ? selected.filter((x) => x !== id) : [...selected, id]);
    if (hashPicker?.typed) {
      setText((t) => t.replace(HASH, "$1"));
      setHashPicker(null);
    }
    ta.current?.focus();
  }

  useEffect(() => {
    const el = ta.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 220)}px`;
  }, [text]);

  useEffect(() => { if (!disabled) ta.current?.focus(); }, [disabled]);

  useEffect(() => { if (searching) searchBox.current?.focus(); }, [searching]);

  // A list closes when the focus leaves for somewhere else; moving between the box, the button and the list keeps it.
  function closeUnlessIn(el: HTMLElement | null, also: () => void = () => {}) {
    setTimeout(() => {
      if (el && el.contains(document.activeElement)) return;
      setPicker(null);
      also();
    }, 120);
  }

  function pickerKey(e: KeyboardEvent<HTMLElement>, n: number): boolean {
    if (e.key === "ArrowDown") { e.preventDefault(); setHi((h) => (h + 1) % n); return true; }
    if (e.key === "ArrowUp") { e.preventDefault(); setHi((h) => (h - 1 + n) % n); return true; }
    return false;
  }

  function searchKey(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Escape") { e.preventDefault(); setPicker(null); ta.current?.focus(); return; }
    if (!options.length) return;
    if (pickerKey(e, options.length)) return;
    if (e.key === "Enter" || e.key === "Tab") { e.preventDefault(); choose(options[hi]); }
  }

  useEffect(() => {
    if (!fill) return;
    setText(fill.text);
    requestAnimationFrame(() => {
      const el = ta.current;
      if (!el) return;
      el.focus();
      el.setSelectionRange(el.value.length, el.value.length);
    });
  }, [fill]);

  function change(v: string) {
    setText(v);
    const m = AT.exec(v);
    setPicker(m ? { filter: m[2] } : null);
    const h = oneCustomer && integrations.length ? HASH.exec(v) : null;
    setHashPicker(h ? { filter: h[2], typed: true } : null);
    setHi(0);
  }

  function choose(s: ScopeOption) {
    if (locked) return;
    onScope(s);
    setText((t) => t.replace(AT, "$1"));
    setPicker(null);
    ta.current?.focus();
  }

  // A "#word" being typed to pick an integration is not part of the question; "#12" in a sentence is.
  const question = (t: string) => (hashPicker?.typed ? t.replace(HASH, "$1") : t).replace(AT, "$1").trim();

  function send() {
    const q = question(text);
    if (!q || disabled) return;
    onSend(q);
    setText("");
    setPicker(null);
    setHashPicker(null);
  }

  function key(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (picker && !locked && options.length) {
      if (pickerKey(e, options.length)) return;
      if (e.key === "Enter" || e.key === "Tab") { e.preventDefault(); choose(options[hi]); return; }
    }
    if (hashPicker && hashOptions.length) {
      if (e.key === "ArrowDown") { e.preventDefault(); setHi((h) => (h + 1) % hashOptions.length); return; }
      if (e.key === "ArrowUp") { e.preventDefault(); setHi((h) => (h - 1 + hashOptions.length) % hashOptions.length); return; }
      if (e.key === "Enter" || e.key === "Tab") { e.preventDefault(); toggle(hashOptions[hi % hashOptions.length].id); return; }
    }
    if (hashPicker && e.key === "Escape") { e.preventDefault(); setHashPicker(null); return; }
    if (picker && e.key === "Escape") { e.preventDefault(); setPicker(null); return; }
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); }
  }

  return (
    <div className="composer-wrap" ref={wrap}>
      {picker && (
        <div ref={pickerBox} className={`scope-picker${locked ? " locked" : ""}`} role="listbox" aria-label="Customers">
          {searching && (
            <div className="scope-search">
              <label>
                <Icon name="search" size={13} />
                <input ref={searchBox} type="text" value={picker.filter} placeholder="Search customers…" aria-label="Search customers"
                  autoComplete="off" spellCheck={false}
                  onChange={(e) => { setPicker({ filter: e.target.value, search: true }); setHi(0); }}
                  onKeyDown={searchKey} onBlur={() => closeUnlessIn(pickerBox.current)} />
              </label>
            </div>
          )}
          {locked && (
            <div className="scope-picker-note"><Icon name="lock" size={14} />Customer locked for this chat. Start a new chat to ask about another customer.</div>
          )}
          {options.length === 0 && <div className="muted small" style={{ padding: "8px 12px" }}>No customer matches.</div>}
          {options.map((s, i) => (
            <button key={s.id ?? "all"} type="button" role="option" aria-selected={scope?.id === s.id} disabled={locked}
              className={`${i === hi && !locked ? "hi" : ""}${scope?.id === s.id ? " current" : ""}`}
              onMouseDown={(e) => { e.preventDefault(); choose(s); }}>
              <Icon name={s.id ? "tenants" : "users"} size={14} />{s.name}
              {scope?.id === s.id && <span className="spacer muted small">selected</span>}
            </button>
          ))}
        </div>
      )}
      {hashPicker && (
        <div className="scope-picker" role="listbox" aria-label="Integrations" aria-multiselectable="true">
          <div className="scope-picker-note"><Icon name="hash" size={14} />Live data for this chat, read only. Choose one or more.</div>
          {hashOptions.length === 0 && <div className="muted small" style={{ padding: "8px 12px" }}>No integration matches.</div>}
          {hashOptions.map((it, i) => (
            <button key={it.id} type="button" role="option" aria-selected={selected.includes(it.id)}
              className={`${i === hi % Math.max(hashOptions.length, 1) ? "hi" : ""}${selected.includes(it.id) ? " current" : ""}`}
              onMouseDown={(e) => { e.preventDefault(); toggle(it.id); }}>
              <Icon name={selected.includes(it.id) ? "check" : "link"} size={14} />{it.name}
              <span className="spacer muted small">{it.product} · {TYPE_LABEL[it.type] ?? it.type}</span>
            </button>
          ))}
        </div>
      )}
      <div className={`composer${disabled ? " busy" : ""}`}>
        <textarea ref={ta} rows={1} value={text} aria-label="Question" maxLength={4000}
          placeholder={disabledReason ?? (locked ? (chosen.length ? "Ask a follow-up… type # for integrations" : "Ask a follow-up…")
            : "Ask about a procedure… type @ to choose the customer")}
          disabled={disabled && !!disabledReason}
          onChange={(e) => change(e.target.value)} onKeyDown={key} onBlur={() => closeUnlessIn(wrap.current, () => setHashPicker(null))} />
        <div className="composer-bar">
          <button type="button" className={`scope-chip${locked ? " locked" : ""}`} aria-label={locked ? `Customer: ${scope?.name}, locked` : "Choose customer"}
            title={locked ? "Customer locked for this chat" : "Choose the customer (or type @)"}
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => {
              if (locked) return;
              if (picker) { setPicker(null); ta.current?.focus(); } else { setPicker({ filter: "", search: true }); setHi(0); }
            }}>
            <Icon name={locked ? "lock" : "at"} size={14} />{scope?.name ?? "Choose customer"}
          </button>
          {showGeneral && (
            <span className="gkb-switch">
              <button type="button" className={`scope-chip${useGeneral ? " on" : " off"}`} aria-pressed={useGeneral}
                aria-label={useGeneral ? "General Knowledge Base: on" : "General Knowledge Base: off"}
                title={useGeneral ? "Answers also use the General Knowledge Base" : "The General Knowledge Base is not used in this chat"}
                onClick={() => (useGeneral ? setConfirmOff(!confirmOff) : onUseGeneral(true))}>
                <Icon name={useGeneral ? "check" : "x"} size={14} />Knowledge Base
              </button>
              {confirmOff && (
                <span className="gkb-confirm" role="dialog" aria-label="Turn off the General Knowledge Base">
                  <span className="small">Answers will use only the customer's documents, without the General Knowledge Base.</span>
                  <span className="row" style={{ gap: 6 }}>
                    <button type="button" className="btn btn-sm" onClick={() => setConfirmOff(false)}>Keep it</button>
                    <button type="button" className="btn btn-sm btn-danger" onClick={() => { setConfirmOff(false); onUseGeneral(false); }}>Turn off for this chat</button>
                  </span>
                </span>
              )}
            </span>
          )}
          {oneCustomer && integrations.length > 0 ? (
            <button type="button" className={`scope-chip${chosen.length ? " on" : ""}`} aria-haspopup="listbox"
              aria-label={chosen.length ? `Integrations: ${chosen.map((c) => c.name).join(", ")}` : "Choose integrations"}
              title="Live data from the customer's ticketing, EDR and identity tools (or type #)"
              onClick={() => { setHashPicker(hashPicker ? null : { filter: "", typed: false }); setHi(0); ta.current?.focus(); }}>
              <Icon name="hash" size={14} />
              {chosen.length === 0 ? "Integrations" : chosen.length === 1 ? chosen[0].name : `${chosen.length} integrations`}
            </button>
          ) : (
            <button type="button" className="scope-chip" disabled
              title={oneCustomer ? "No integration is configured for this customer" : "Choose one customer to use its integrations"}>
              <Icon name="hash" size={14} />Integrations
            </button>
          )}
          <span className="spacer muted small composer-hint">Enter to send · Shift+Enter new line</span>
          <button type="button" className="btn btn-primary btn-sm composer-send" aria-label="Send" disabled={disabled || !question(text)} onClick={send}>
            <Icon name="send" />
          </button>
        </div>
      </div>
    </div>
  );
}
