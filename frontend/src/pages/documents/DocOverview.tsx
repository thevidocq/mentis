import { type ReactNode, useEffect, useState } from "react";
import { api, errorText } from "../../api/client";

/** The counts the page shows (the endpoint also returns lists the page no longer shows since 0.9.6). */
interface Overview {
  documents: number; in_use: number; needs_attention: number; pages: number; ocr_pages: number; passages: number;
  embedding_model: string; to_check: { low_confidence: number; empty: number; truncated: number };
  questions: { answered: number; not_found: number; errors: number } | null;
}

const n = (x: number) => x.toLocaleString();

/** First view of Documents: what answers can use today (four counts), then the documents (`children`, the list, 0.9.5).
 * The panels below the list (needs attention, content in use, recent activity) were removed in 0.9.6. */
export function DocOverview({ base, scope, refreshKey, children }: { base: string; scope: string; refreshKey: number; children?: ReactNode }) {
  const [o, setO] = useState<Overview | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    // Reloaded on every list refresh: only the latest answer may write, and a success clears an old error.
    let stale = false;
    api<Overview>(`${base}/overview`)
      .then((r) => { if (!stale) { setO(r); setError(null); } })
      .catch((e) => { if (!stale) setError(errorText(e)); });
    return () => { stale = true; };
  }, [base, refreshKey]);

  const q = o?.questions;
  const asked = q ? q.answered + q.not_found + q.errors : 0;

  return (
    <div className="ov-body">
          {error && <div className="error" role="alert">{error}</div>}
          {o && (
            <section className="ov-top" aria-label="Overview">
            <div className="ov-scope muted small">{scope} · what answers can use today</div>
            <div className="ov-kpis">
              <div className="ov-kpi"><div className="ov-n">{n(o.in_use)}</div><div className="ov-l">documents in use</div>
                <div className="ov-s">{n(o.documents)} total{o.needs_attention ? ` · ${o.needs_attention} need attention` : ""}</div></div>
              <div className="ov-kpi"><div className="ov-n">{n(o.pages)}</div><div className="ov-l">pages, sections and slides read</div>
                <div className="ov-s">{o.ocr_pages ? `${n(o.ocr_pages)} read with OCR` : "no OCR needed"}</div></div>
              <div className="ov-kpi"><div className="ov-n">{n(o.passages)}</div><div className="ov-l">passages searchable</div>
                <div className="ov-s">{o.embedding_model}</div></div>
              {q ? (
                <div className="ov-kpi"><div className="ov-n">{n(asked)}</div><div className="ov-l">questions in chats on {scope}, 30 days</div>
                  <div className="ov-s">{asked ? `${n(q.not_found)} not found${q.errors ? ` · ${n(q.errors)} errors` : ""}` : "no questions yet"}</div></div>
              ) : (
                <div className="ov-kpi"><div className="ov-n">{n(o.to_check.low_confidence + o.to_check.empty + o.to_check.truncated)}</div><div className="ov-l">pages to check</div>
                  <div className="ov-s">low OCR, without text or truncated</div></div>
              )}
            </div>
            </section>
          )}

          {children}
    </div>
  );
}
