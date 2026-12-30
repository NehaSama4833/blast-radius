import { useState } from "react";
import { postToDiscord, resolve } from "./api";
import type { Result } from "./types";

export default function Verdict({ r, sandbox, onFocus, onResolved, learned }: { r: Result; sandbox: string; onFocus: (s: string) => void; onResolved?: (incident: string) => void; learned?: string[] }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const a = r.actions[0];
  const act = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    try { await fn(); setNote(ok); } catch (e) { setNote(String((e as Error).message)); } finally { setBusy(false); }
  };
  const undetermined = !r.root_cause || r.root_cause === "undetermined";
  const two = r.root_causes?.length === 2 ? r.root_causes : null;
  return (
    <div className={`verdict conf-${undetermined && !two ? "none" : r.confidence}`}>
      <div className="v-h">
        <h3>{two ? <>Two causes: {two.map((s, i) => <span key={s}>{i > 0 && " and "}<a onClick={() => onFocus(s)}>{s}</a></span>)}</> : undetermined ? "Undetermined" : <>Root cause: <a onClick={() => onFocus(r.root_cause!)}>{r.root_cause}</a></>}</h3>
        <span className="badge">{undetermined && !two ? "no confident answer" : `${r.confidence} confidence`}</span>
      </div>
      {!undetermined && !r.alerting.includes(r.root_cause!) && (
        <div className="silent">The culprit never raised an alert of its own. None of the {r.alerting.length} alerting services was the cause.</div>
      )}
      {r.precedent && learned?.includes(r.precedent.incident) && (
        <div className="memory">Remembered: this matches {r.precedent.incident}, which you resolved a moment ago. Memory written to the graph, read back by the History agent.</div>
      )}
      {r.ripple && (
        <div className="ripple">Late alert on {r.ripple.new_alerts.join(", ")}: {r.ripple.retired} finding(s) retired, {r.ripple.kept} kept without re-running{r.ripple.reran.length ? `, re-ran only ${r.ripple.reran.join(", ")}` : ""}.</div>
      )}
      <ul>{r.reasons.map((x, i) => <li key={i}>{x}</li>)}</ul>
      {r.verification && <p className="sim">Simulation: {r.verification.summary}</p>}
      {r.impact && (r.impact.arr > 0 || r.impact.features.length > 0) && <p className="impact">At stake: {r.impact.features.join(", ")} · {r.impact.customers} customers · ${r.impact.arr.toLocaleString()} ARR</p>}
      {r.people && <p className="impact">Page: {r.people.pick.map(p => `${p.name} (${p.awake ? "awake" : "asleep"}, ${p.local_time})`).join(", ")} in {r.people.channel}</p>}
      {r.faithfulness && (() => {
        const v = r.faithfulness.verdict, f = r.faithfulness.findings, flags = [...v.flagged, ...f.flagged];
        return flags.length
          ? <details className="faith bad"><summary>⚠ {flags.length} statement(s) mention a name or number no tool returned</summary><ul>{flags.map((x, i) => <li key={i}>{x}</li>)}</ul></details>
          : <p className="faith ok">✓ Fact-checked: all {v.names + f.names} names and {v.numbers + f.numbers} numbers in this verdict and its findings appear in the tool results the agents read.</p>;
      })()}
      {r.audit && (
        <details className={`audit ${r.audit.verdict}`}>
          <summary>⚖ Auditor {r.audit.verdict === "agree" ? "agrees" : "disagrees"}: {r.audit.checks.filter(c => c.ok).length}/{r.audit.checks.length} checks pass
            <span className="sub"> · a separate agent that reads only the graph</span></summary>
          <ul>{r.audit.checks.map((c, i) => <li key={i}>{c.ok ? "✓" : "✗"} {c.check}: {c.detail}</li>)}</ul>
        </details>
      )}
      <p className="meta">{r.claims.verified} claims checked against the graph, {r.claims.rejected} rejected · {r.duration_s}s</p>
      <div className="btns">
        <button disabled={busy || (undetermined && !two)} onClick={() => act(() => postToDiscord(sandbox, r.investigation), "Posted the drafted message to the channel.")}>Approve &amp; post</button>
        <button disabled={busy || !a} onClick={() => act(() => resolve(sandbox, r.investigation, a.action, 10).then(x => { onResolved?.(String((x as { incident_id?: string }).incident_id ?? "")); return x; }), "Saved to memory as a new incident and lesson. Break the same thing again to watch the agents remember it.")}>Mark resolved</button>
      </div>
      {note && <p className="note">{note}</p>}
      <details><summary>Drafted message</summary><pre>{r.message}</pre></details>
    </div>
  );
}
