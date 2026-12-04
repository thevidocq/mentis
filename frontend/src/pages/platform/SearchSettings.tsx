import { FormEvent, useEffect, useState } from "react";
import { api, errorText } from "../../api/client";
import { PLANNER_MODES, type PlannerMode } from "../tenant/TenantLlm";

interface Search { chat_passages: number; reranker_candidates: number; planner_mode: PlannerMode; chat_passages_range: [number, number]; reranker_range: [number, number] }

/** Platform search settings (0.9.9; before, MENTIS_CHAT_PASSAGES and MENTIS_RERANKER_CANDIDATES in .env only). */
export function SearchSettings() {
  const [s, setS] = useState<Search | null>(null);
  const [passages, setPassages] = useState("");
  const [candidates, setCandidates] = useState("");
  const [mode, setMode] = useState<PlannerMode>("automatic");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    api<Search>("/platform/search").then((r) => { setS(r); setPassages(String(r.chat_passages)); setCandidates(String(r.reranker_candidates)); setMode(r.planner_mode ?? "automatic"); })
      .catch((e) => setMsg({ ok: false, text: errorText(e) }));
  }, []);

  if (!s) return msg ? <div className="error">{msg.text}</div> : null;
  const p = Number(passages), c = Number(candidates);
  const below = Number.isInteger(p) && Number.isInteger(c) && c < p;

  async function save(e: FormEvent) {
    e.preventDefault();
    setMsg(null);
    try {
      const r = await api<Search>("/platform/search", { method: "PUT", body: { chat_passages: p, reranker_candidates: c, planner_mode: mode } });
      setS({ ...s!, ...r });
      setMsg({ ok: true, text: "Saved." });
    } catch (err) {
      setMsg({ ok: false, text: errorText(err) });
    }
  }

  return (
    <form className="card" onSubmit={save}>
      <div className="card-head"><h2>Search</h2></div>
      <div className="card-body stack">
        <div className="row" style={{ gap: 16, flexWrap: "wrap" }}>
          <label className="field" style={{ maxWidth: 300 }}>Default passages read per answer
            <input className="input" type="number" min={s.chat_passages_range[0]} max={s.chat_passages_range[1]} value={passages} onChange={(e) => setPassages(e.target.value)} />
            <span className="muted small">{s.chat_passages_range[0]}–{s.chat_passages_range[1]}. Customers can override it in their Settings; always used in "All customers" chats.</span>
          </label>
          <label className="field" style={{ maxWidth: 260 }}>Reranker candidates
            <input className="input" type="number" min={s.reranker_range[0]} max={s.reranker_range[1]} value={candidates} onChange={(e) => setCandidates(e.target.value)} />
            <span className="muted small">The best passages of each question the reranker reads and reorders ({s.reranker_range[0]}–{s.reranker_range[1]}).</span>
          </label>
        </div>
        <label className="field" style={{ maxWidth: 420 }}>Search planning
          <select className="input" value={mode} onChange={(e) => setMode(e.target.value as PlannerMode)}>
            {PLANNER_MODES.map(([m, name]) => <option key={m} value={m}>{name}</option>)}
          </select>
          <span className="muted small">{PLANNER_MODES.find(([m]) => m === mode)?.[2]} Customers can choose their own on their LLM page.</span>
        </label>
        <div className={`notice small${below ? " notice-warn" : ""}`} role="note">
          <strong>Keep the reranker candidates at least as high as the passages read per answer</strong>, here and in each customer's Settings.
          The reranker always reads at least the passages an answer keeps, so a customer reading 40 passages gets 40 reranked ones even with 30 here;
          a higher value lets it choose among more. Each candidate costs reranker time on every question (it runs on the CPU, gives up after
          60 seconds and then the search order is used): raise it a little at a time and watch the answer times.
        </div>
        <div className="row">
          <button className="btn btn-primary">Save</button>
          {msg && <span className={msg.ok ? "muted" : "error"} role="status">{msg.text}</span>}
        </div>
      </div>
    </form>
  );
}
