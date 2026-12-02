import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { useStore } from "../lib/store";
import { Page } from "../components/Shell";
import { Row, Section, Seg, Stat, Tag } from "../components/ui";
import { Link } from "react-router-dom";

export default function Sim() {
  const { state, run } = useStore();
  const [sc, setSc] = useState<{ id: string; label: string; description: string; emergency: { t: number; approach: string }[] }[]>([]);
  useEffect(() => { api.get("/sim/scenarios").then(setSc).catch(() => {}); }, []);
  if (!state) return null;
  const s = state.sim, m = state.modes, sum = s.summary;
  const set = (patch: object, msg?: string) => run(() => api.put("/settings", patch), msg);
  return (
    <Page>
      <Section title="Scenario" hint="Demand is generated deterministically: the same scenario produces exactly the same traffic every time." aside={<Tag tone="warn">Simulated traffic</Tag>}>
        <ul role="radiogroup" className="flex flex-col">
          {sc.map((x) => { const on = x.id === s.scenario; return (
            <li key={x.id}><button role="radio" aria-checked={on} onClick={() => set({ scenario: x.id }, `Scenario: ${x.label}.`)}
              className={`w-full text-left grid grid-cols-[18px_1fr] gap-3 py-3 px-3 border-b border-ink-800 transition-colors ${on ? "bg-tele-faint/50" : "hover:bg-ink-850"}`}>
              <span className="mt-1 w-[12px] h-[12px] border" style={{ borderColor: on ? "#38D0F2" : "#445063", background: on ? "#38D0F2" : "transparent", clipPath: "polygon(50% 0,100% 50%,50% 100%,0 50%)" }} />
              <span><span className="text-ink-100 font-semibold">{x.label}</span><span className="block text-[13px] text-ink-400 mt-0.5">{x.description}</span>
                {x.emergency.length > 0 && <span className="block text-[12.5px] text-sig-amber mt-1">Emergency vehicles: {x.emergency.map((e) => `from ${e.approach} at ${e.t}s`).join(", ")}</span>}</span></button></li>); })}
        </ul>
      </Section>

      <Section title="Run" hint="Speed only applies while signals are virtual. With an Arduino or a camera the system always runs in real time so the hardware and the timers stay honest.">
        <div className="flex flex-wrap items-center gap-6">
          <Seg value={String(m.input_source === "simulation" && m.output_mode === "virtual" ? s.requested_speed : 1) as any} disabled={m.input_source !== "simulation" || m.output_mode !== "virtual"}
            options={["0.5", "1", "2", "5", "10"].map((v) => ({ value: v, label: `${v}×` }))} onChange={(v) => set({ sim_speed: Number(v) })} />
          <div className="flex gap-2">
            {s.paused ? <button className="btn btn-primary" onClick={() => run(() => api.post("/sim/resume"))}>Resume</button> : <button className="btn" onClick={() => run(() => api.post("/sim/pause"))}>Pause</button>}
            <button className="btn" onClick={() => run(() => api.post("/sim/restart"), "Simulation restarted.")}>Restart scenario</button>
          </div>
          <Tag tone={s.paused ? "warn" : "ok"}>{s.paused ? "Paused" : `Running at ${s.speed}×`}</Tag>
        </div>
        {sum && m.input_source === "simulation" && (
          <div className="flex flex-wrap gap-x-10 gap-y-4 mt-6">
            <Stat size="sm" label="Simulated time" value={s.t.toFixed(0)} unit="s" /><Stat size="sm" label="Average wait" value={sum.avg_wait_s} unit="s" /><Stat size="sm" label="Longest wait" value={sum.max_wait_s} unit="s" />
            <Stat size="sm" label="Average queue" value={sum.avg_queue} /><Stat size="sm" label="Through" value={sum.throughput} unit="veh" /><Stat size="sm" label="Green used" value={Math.round(sum.signal_utilization * 100)} unit="%" />
            {sum.emergency_avg_delay_s !== null && <Stat size="sm" label="Emergency delay" value={sum.emergency_avg_delay_s} unit="s" />}
          </div>
        )}
      </Section>

      <Section title="Where signals and traffic come from" hint="One control engine drives everything you see. These switches choose what feeds it and where its output goes.">
        <Row label="Traffic input" hint="Camera uses real detections from the Real camera page.">
          <Seg value={m.input_source} options={[{ value: "simulation", label: "Simulation" }, { value: "camera", label: "Camera" }]} onChange={(v) => set({ input_source: v }, v === "camera" ? "Controller reads camera counts." : "Controller reads the simulation.")} />
        </Row>
        <Row label="Signal output" hint={<>Arduino and both need a port selected in <Link className="text-tele underline" to="/hardware">Hardware setup</Link>.</>}>
          <Seg value={m.output_mode} options={[{ value: "virtual", label: "Virtual only" }, { value: "both", label: "Virtual and Arduino" }, { value: "arduino", label: "Arduino" }]} onChange={(v) => set({ output_mode: v }, "Output mode updated.")} />
          {m.output_mode !== "virtual" && <p className={`text-[13px] mt-2 ${state.hardware.connected ? "text-sig-green" : "text-sig-amber"}`}>{state.hardware.connected ? "Arduino connected." : `Arduino not connected${state.hardware.error ? `: ${state.hardware.error}` : ""}. The virtual intersection keeps running.`}</p>}
        </Row>
      </Section>
    </Page>
  );
}
