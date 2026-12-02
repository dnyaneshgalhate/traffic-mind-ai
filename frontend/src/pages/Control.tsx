import { useMemo } from "react";
import { api } from "../lib/api";
import { useStore } from "../lib/store";
import { APPROACHES, APPROACH_NAME, STAGE_LABEL } from "../lib/types";
import { ControlForm } from "../components/ControlForm";
import { Page } from "../components/Shell";
import { Empty, LampHead, Section, Seg, Stat, Tag } from "../components/ui";

export default function Control() {
  const { state, events, run } = useStore();
  const eng = state?.engine;
  const decisions = useMemo(() => events.filter((e) => e.type === "decision").slice(0, 60), [events]);
  if (!eng) return null;
  const manual = eng.mode === "MANUAL";
  return (
    <Page>
      <Section title="Controller" hint="Adaptive serves the axis with the most measured demand. Fixed timer is the traditional baseline and is also the automatic fallback when no demand data is available."
        aside={<Tag tone={manual ? "warn" : "info"}>{manual ? `Manual: ${eng.manual_target} green` : "Automatic"}</Tag>}>
        <div className="flex flex-wrap items-center gap-6">
          <Seg value={eng.controller as "adaptive" | "fixed"} options={[{ value: "adaptive", label: "Adaptive" }, { value: "fixed", label: "Fixed timer" }]}
            onChange={(v) => run(() => api.post(`/control/controller/${v}`), v === "adaptive" ? "Adaptive control enabled." : "Fixed-timer control enabled.")} />
          <Stat size="sm" label="Current stage" value={STAGE_LABEL[eng.stage] ?? eng.stage} />
          <Stat size="sm" label="Time in stage" value={eng.stage_elapsed.toFixed(0)} unit="s" />
          {eng.min_green_remaining !== null && <Stat size="sm" label="Minimum green left" value={eng.min_green_remaining.toFixed(0)} unit="s" />}
          {eng.max_green_remaining !== null && <Stat size="sm" label="Maximum green left" value={eng.max_green_remaining.toFixed(0)} unit="s" />}
        </div>
        <p className="mt-4 text-ink-100 leading-snug max-w-[80ch]">{eng.explanation}</p>
      </Section>

      <Section title="Manual override" hint="Requests are queued behind the minimum green and always pass through amber and all red. The system never jumps between conflicting greens."
        aside={manual && <button className="btn btn-sm" onClick={() => run(() => api.post("/control/release"), "Automatic control resumed.")}>Release override</button>}>
        <div className="flex flex-wrap gap-3">
          {[["NS", "North and south green"], ["EW", "East and west green"]].map(([p, label]) => (
            <button key={p} className={`btn ${eng.manual_target === p ? "btn-go" : ""}`} disabled={eng.estop || !!eng.emergency}
              onClick={() => run(() => api.post("/control/manual", { phase: p }), `Override requested: ${label.toLowerCase()}.`)}>{label}</button>
          ))}
        </div>
        {(eng.estop || eng.emergency) && <p className="text-[12.5px] text-sig-amber mt-2">{eng.estop ? "Emergency stop is latched." : "An emergency priority sequence is active."} Manual override is unavailable.</p>}
      </Section>

      <Section title="Demand scores" hint="What the controller sees right now for each approach.">
        <table className="tbl">
          <thead><tr><th>Approach</th><th>Signal</th><th>Vehicles</th><th>Queued</th><th>Longest wait</th><th>Since last green</th><th>Score</th></tr></thead>
          <tbody>{APPROACHES.map((a) => {
            const d = eng.demands[a];
            return <tr key={a}><td>{APPROACH_NAME[a]}</td><td><LampHead lamp={eng.signals[a]} size={8} /></td><td className="num text-[17px]">{d.count}</td><td className="num text-[17px]">{d.queue}</td>
              <td>{d.max_wait.toFixed(0)} s</td><td>{eng.since_green[a].toFixed(0)} s</td><td className="num text-[17px] text-tele">{eng.scores[a]}</td></tr>;
          })}</tbody>
        </table>
      </Section>

      <Section title="Timing and weights" hint="Applies to both the adaptive controller and the fixed-timer baseline.">
        <ControlForm />
      </Section>

      <Section title="Decision log" hint="Every phase decision with its reason. Newest first.">
        {decisions.length === 0 ? <Empty title="No decisions yet">Decisions appear as soon as the controller changes a signal.</Empty> : (
          <div className="max-h-[360px] overflow-y-auto">
            <table className="tbl"><thead><tr><th className="w-20">Time</th><th className="w-24">Type</th><th>Reason</th></tr></thead>
              <tbody>{decisions.map((d, i) => <tr key={i}><td className="num text-ink-300">{(d.t ?? 0).toFixed(0)} s</td><td className="text-ink-300">{d.data?.kind}</td><td className="text-ink-100">{d.message}</td></tr>)}</tbody></table>
          </div>
        )}
      </Section>
    </Page>
  );
}
