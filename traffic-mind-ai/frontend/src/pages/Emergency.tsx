import { useEffect, useState } from "react";
import { api, ApiError } from "../lib/api";
import { useStore } from "../lib/store";
import { APPROACHES, APPROACH_NAME, STAGE_LABEL, type Approach } from "../lib/types";
import { Page } from "../components/Shell";
import { Empty, fmtDur, fmtTime, Row, Section, Seg, Stat, Tag, NumField } from "../components/ui";

const STEPS: { key: string; label: string; stages: string[] }[] = [
  { key: "detected", label: "Siren confirmed", stages: [] },
  { key: "direction_set", label: "Approach chosen", stages: [] },
  { key: "clear_started", label: "Amber on conflicting greens", stages: ["PRIORITY_CLEAR"] },
  { key: "priority_allred", label: "All red clearance", stages: ["PRIORITY_ALLRED"] },
  { key: "priority_green", label: "Priority green", stages: ["PRIORITY_GREEN"] },
  { key: "priority_end", label: "Amber, then all red", stages: ["RECOVERY_YELLOW", "RECOVERY_ALLRED"] },
  { key: "recovered", label: "Adaptive control resumed", stages: [] },
];

interface Policy { emergency_policy: string; emergency_default_approach: string; emergency_hold: number; emergency_cooldown: number; direction_timeout: number; priority_scope: string }

export default function Emergency() {
  const { state, events, run, toast } = useStore();
  const [history, setHistory] = useState<any[]>([]);
  const [pick, setPick] = useState<Approach>("N");
  const [policy, setPolicy] = useState<Policy | null>(null);
  const [orig, setOrig] = useState<Policy | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const lastEv = events.find((e) => e.type === "emergency_recovered" || e.type === "emergency_cancelled")?.ts;
  const load = () => api.get("/emergency/history").then((r) => setHistory(r.history)).catch(() => {});
  useEffect(() => { load(); }, [lastEv]);
  useEffect(() => { api.get("/settings").then((s) => { const p = { ...s.control }; const pick: Policy = { emergency_policy: p.emergency_policy, emergency_default_approach: p.emergency_default_approach, emergency_hold: p.emergency_hold, emergency_cooldown: p.emergency_cooldown, direction_timeout: p.direction_timeout, priority_scope: p.priority_scope }; setPolicy(pick); setOrig(pick); }).catch(() => {}); }, []);
  const eng = state?.engine; const ev = eng?.emergency;
  if (!eng) return null;
  const activeStage = eng.stage;
  const dirty = policy && orig && JSON.stringify(policy) !== JSON.stringify(orig);
  const apply = async () => {
    setErr(null);
    try { const r = await api.put("/settings", { control: policy }); setOrig(policy); toast("Emergency policy saved.", "ok"); void r; }
    catch (e) { setErr(e instanceof ApiError ? e.message : String(e)); }
  };
  return (
    <Page>
      <Section title="Active event" accent={ev ? "#FF4B4B" : undefined}
        hint="Sequence: siren confirmed, approach chosen, amber on conflicting greens, all red, priority green for a set time, amber, all red, then adaptive control resumes. Priority green is never applied before the safe transition has finished.">
        {!ev ? (
          <Empty title="No emergency in progress">Events start automatically when a siren is confirmed, when the simulated emergency scenario sends a vehicle, or when an operator starts one below.</Empty>
        ) : (
          <div>
            <div className="flex flex-wrap gap-8 mb-5">
              <Stat size="sm" label="Event" value={`#${ev.id}`} />
              <Stat size="sm" label="Source" value={ev.origin === "real" ? "Real siren" : ev.origin === "simulated" ? "Simulated" : "Operator"} tone={ev.origin === "real" ? "#FF4B4B" : "#FFB21F"} />
              <Stat size="sm" label="Confidence" value={ev.confidence !== null ? `${(ev.confidence * 100).toFixed(0)}%` : "n/a"} />
              <Stat size="sm" label="Approach" value={ev.approach ? APPROACH_NAME[ev.approach as Approach] : "Unknown"} tone={ev.approach ? "#E4EAF1" : "#FFB21F"} />
              <Stat size="sm" label="How it was decided" value={ev.direction_basis === "scenario" ? "Labelled scenario" : ev.direction_basis === "demo_policy" ? "Demo policy" : ev.direction_basis === "operator" ? "Operator" : "Not decided"} />
              <Stat size="sm" label="Time to priority green" value={ev.response_time_s !== null ? ev.response_time_s.toFixed(1) : "…"} unit={ev.response_time_s !== null ? "s" : ""} />
            </div>
            <ol className="flex flex-col">
              {STEPS.map((s, i) => {
                const reached = s.key === "priority_allred" ? (ev.timeline["clear_started"] !== undefined && (activeStage === "PRIORITY_ALLRED" || ev.timeline["priority_green"] !== undefined)) : ev.timeline[s.key] !== undefined;
                const now = s.stages.includes(activeStage);
                return (
                  <li key={s.key} className="flex items-center gap-3 py-1.5">
                    <span className="w-[10px] h-[10px] rounded-full shrink-0" style={{ background: now ? "#FFB21F" : reached ? "#2EE07F" : "#2E3845", boxShadow: now ? "0 0 10px #FFB21F" : "none" }} />
                    <span className={now ? "text-ink-100 font-semibold" : reached ? "text-ink-200" : "text-ink-500"}>{s.label}</span>
                    {ev.timeline[s.key] !== undefined && <span className="num text-[14px] text-ink-400">+{(ev.timeline[s.key] - ev.detected_at).toFixed(1)} s</span>}
                    {now && eng.stage_remaining !== null && eng.stage_remaining !== undefined && <span className="text-[12px] text-sig-amber">{STAGE_LABEL[activeStage]}, {eng.stage_remaining.toFixed(0)} s left</span>}
                  </li>
                );
              })}
            </ol>
            <div className="flex flex-wrap gap-2 mt-5">
              {ev.status === "AWAITING_DIRECTION" && <>
                {APPROACHES.map((a) => <button key={a} className="btn btn-primary" onClick={() => run(() => api.post("/emergency/direction", { approach: a }))}>Priority for {APPROACH_NAME[a]}</button>)}
                <button className="btn" onClick={() => run(() => api.post("/emergency/cancel"), "Event dismissed as a false alarm.")}>Dismiss as false alarm</button>
              </>}
              {activeStage === "PRIORITY_GREEN" && <button className="btn" onClick={() => run(() => api.post("/emergency/end"), "Priority ended. Recovering.")}>End priority now</button>}
            </div>
          </div>
        )}
      </Section>

      <Section title="Start an emergency manually" hint="For drills and for tabletop demonstrations. The approach you pick is recorded as operator-selected, never as a sensor reading.">
        <div className="flex flex-wrap items-center gap-4">
          <Seg value={pick} options={APPROACHES.map((a) => ({ value: a, label: APPROACH_NAME[a] }))} onChange={setPick} />
          <button className="btn btn-danger" disabled={!!ev || eng.estop} onClick={() => run(() => api.post("/emergency/trigger", { approach: pick }), `Emergency started: priority for ${APPROACH_NAME[pick]}.`)}>Start priority for {APPROACH_NAME[pick]}</button>
          <button className="btn" disabled={!!ev || eng.estop} onClick={() => run(() => api.post("/emergency/trigger", {}), "Emergency started: direction unknown.")}>Start with unknown direction</button>
        </div>
      </Section>

      <Section title="Policy" hint="What the system does when a siren is confirmed but direction is not known.">
        {policy && (
          <div>
            <Row label="When direction is unknown" hint="A single microphone cannot locate a vehicle. Require operator is the safe default.">
              <Seg value={policy.emergency_policy as any} options={[{ value: "require_operator", label: "Ask the operator" }, { value: "default_approach", label: "Use demo approach" }]} onChange={(v) => setPolicy({ ...policy, emergency_policy: v })} />
            </Row>
            {policy.emergency_policy === "default_approach" && (
              <Row label="Demo approach" hint="Explicitly labelled as a demonstration policy in every record.">
                <Seg value={policy.emergency_default_approach as Approach} options={APPROACHES.map((a) => ({ value: a, label: APPROACH_NAME[a] }))} onChange={(v) => setPolicy({ ...policy, emergency_default_approach: v })} />
              </Row>
            )}
            <Row label="Which lights get green" hint="One approach, or both directions of that road.">
              <Seg value={policy.priority_scope as any} options={[{ value: "approach", label: "Only that approach" }, { value: "axis", label: "Both directions" }]} onChange={(v) => setPolicy({ ...policy, priority_scope: v })} />
            </Row>
            <Row label="Priority green hold"><NumField value={policy.emergency_hold} min={3} max={120} unit="s" onChange={(v) => setPolicy({ ...policy, emergency_hold: v })} /></Row>
            <Row label="Wait for direction" hint="After this long without a choice the event is cancelled and no priority is granted."><NumField value={policy.direction_timeout} min={3} max={120} unit="s" onChange={(v) => setPolicy({ ...policy, direction_timeout: v })} /></Row>
            <Row label="Cooldown after an event" hint="Prevents a repeated trigger right after recovery."><NumField value={policy.emergency_cooldown} min={0} max={300} unit="s" onChange={(v) => setPolicy({ ...policy, emergency_cooldown: v })} /></Row>
            {err && <div role="alert" className="text-sig-red text-[13px] mt-2">{err}</div>}
            <div className="flex gap-2 mt-4"><button className="btn btn-primary" disabled={!dirty} onClick={apply}>Save policy</button><button className="btn" disabled={!dirty} onClick={() => setPolicy(orig)}>Discard</button></div>
          </div>
        )}
      </Section>

      <Section title="History" hint="Recorded events, newest first. Response time is from detection to priority green.">
        {history.length === 0 ? <Empty title="No recorded events yet">Completed and cancelled events are stored here and survive restarts.</Empty> : (
          <table className="tbl"><thead><tr><th>When</th><th>Source</th><th>Approach</th><th>Basis</th><th>Confidence</th><th>Response</th><th>Outcome</th></tr></thead>
            <tbody>{history.map((h) => (
              <tr key={h.id}><td>{fmtTime(h.ts)}</td><td>{h.origin}</td><td>{h.approach ?? "none"}</td><td>{h.direction_basis ?? "n/a"}</td>
                <td>{h.confidence !== null && h.confidence !== undefined ? `${(h.confidence * 100).toFixed(0)}%` : "n/a"}</td><td className="num text-[16px]">{fmtDur(h.response_time_s)}</td>
                <td><Tag tone={h.status === "COMPLETED" ? "ok" : "warn"}>{h.status === "COMPLETED" ? "Recovered" : "Cancelled"}</Tag>{h.note && <span className="text-[12px] text-ink-400 ml-2">{h.note}</span>}</td></tr>))}</tbody></table>
        )}
      </Section>
    </Page>
  );
}
