import { useEffect, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../lib/api";
import { useStore } from "../lib/store";
import { Page } from "../components/Shell";
import { Empty, Section, Seg, Tag, fmtTime } from "../components/ui";

const ROWS: { k: string; label: string; unit: string; better: "low" | "high" }[] = [
  { k: "avg_wait_s", label: "Average waiting time", unit: "s", better: "low" },
  { k: "max_wait_s", label: "Longest waiting time", unit: "s", better: "low" },
  { k: "avg_queue", label: "Average queue length", unit: "veh", better: "low" },
  { k: "max_queue", label: "Peak queue length", unit: "veh", better: "low" },
  { k: "throughput", label: "Vehicles through", unit: "veh", better: "high" },
  { k: "signal_utilization", label: "Green time used", unit: "%", better: "high" },
  { k: "emergency_avg_delay_s", label: "Emergency vehicle delay", unit: "s", better: "low" },
];
const FIXED = "#F5A524", ADAPT = "#38D0F2";
const tip = { contentStyle: { background: "#0E1217", border: "1px solid #2E3845", fontSize: 12 } };

export default function Compare() {
  const { run } = useStore();
  const [sc, setSc] = useState<{ id: string; label: string }[]>([]);
  const [scenario, setScenario] = useState("north_heavy");
  const [dur, setDur] = useState("600");
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<any>(null);
  const [hist, setHist] = useState<any[]>([]);
  const loadHist = () => api.get("/experiments").then(setHist).catch(() => {});
  useEffect(() => { api.get("/sim/scenarios").then(setSc).catch(() => {}); loadHist(); }, []);
  const go = async () => { setBusy(true); const r = await run(() => api.post("/experiments/run", { scenario, duration: Number(dur) })); setBusy(false); if (r) { setRes(r); loadHist(); } };
  const val = (m: any, k: string) => { const v = m?.[k]; if (v === null || v === undefined) return null; return k === "signal_utilization" ? Math.round(v * 1000) / 10 : v; };
  const bars = useMemo(() => res ? [["Average wait (s)", "avg_wait_s"], ["Longest wait (s)", "max_wait_s"], ["Average queue", "avg_queue"]].map(([n, k]) => ({ n, Fixed: val(res.fixed, k as string), Adaptive: val(res.adaptive, k as string) })) : [], [res]);
  const series = useMemo(() => res ? res.fixed.series.map((p: any, i: number) => ({ t: p.t, Fixed: p.queue, Adaptive: res.adaptive.series[i]?.queue })) : [], [res]);
  const axis = { stroke: "#445063", fontSize: 11 };
  return (
    <Page wide>
      <Section title="Run an experiment" hint="Both controllers face identical, deterministic traffic and the same timing limits from Signal control. The fixed timer ignores sirens like a traditional controller; the adaptive controller handles them. Nothing here is random.">
        <div className="flex flex-wrap items-end gap-6">
          <div><div className="text-[12px] text-ink-400 mb-1">Scenario</div><select className="field w-[220px]" value={scenario} onChange={(e) => setScenario(e.target.value)}>{sc.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}</select></div>
          <div><div className="text-[12px] text-ink-400 mb-1">Simulated duration</div><Seg value={dur as any} options={[["300", "5 min"], ["600", "10 min"], ["900", "15 min"]].map(([v, l]) => ({ value: v, label: l }))} onChange={setDur} /></div>
          <button className="btn btn-primary" disabled={busy} onClick={go}>{busy ? "Running…" : "Run comparison"}</button>
        </div>
      </Section>

      {!res ? <Empty title="No result yet">Choose a scenario and run the comparison. Results are stored and listed below.</Empty> : (
        <>
          <Section title={`Results: ${sc.find((s) => s.id === res.scenario)?.label ?? res.scenario}, ${res.duration_s / 60} min`} aside={<span className="flex gap-3 text-[12px]"><span style={{ color: FIXED }}>■ Fixed timer</span><span style={{ color: ADAPT }}>■ Adaptive</span></span>}>
            <table className="tbl"><thead><tr><th>Measure</th><th className="text-right">Fixed timer</th><th className="text-right">Adaptive</th><th className="text-right">Change</th></tr></thead>
              <tbody>{ROWS.map((r) => { const f = val(res.fixed, r.k), a = val(res.adaptive, r.k);
                const ch = f !== null && a !== null && f !== 0 ? ((a - f) / f) * 100 : null; const good = ch === null ? null : r.better === "low" ? ch < -0.5 : ch > 0.5; const bad = ch === null ? null : r.better === "low" ? ch > 0.5 : ch < -0.5;
                return <tr key={r.k}><td>{r.label}</td><td className="num text-[18px] text-right" style={{ color: FIXED }}>{f ?? "n/a"}{f !== null ? <span className="text-[12px] text-ink-400 ml-1">{r.unit}</span> : ""}</td><td className="num text-[18px] text-right" style={{ color: ADAPT }}>{a ?? "n/a"}{a !== null ? <span className="text-[12px] text-ink-400 ml-1">{r.unit}</span> : ""}</td>
                  <td className="text-right">{ch === null ? <span className="text-ink-500">n/a</span> : <Tag tone={good ? "ok" : bad ? "bad" : "off"}>{ch > 0 ? "+" : ""}{ch.toFixed(0)}%</Tag>}</td></tr>; })}</tbody></table>
          </Section>
          <div className="grid lg:grid-cols-2 gap-x-10 gap-y-9">
            <Section title="Waiting and queues"><div className="h-[240px]"><ResponsiveContainer><BarChart data={bars} margin={{ top: 6, right: 8, bottom: 0, left: -12 }}><CartesianGrid stroke="#1B222C" vertical={false} /><XAxis dataKey="n" {...axis} /><YAxis {...axis} /><Tooltip {...tip} /><Legend wrapperStyle={{ fontSize: 12 }} />
              <Bar dataKey="Fixed" fill={FIXED} isAnimationActive={false} /><Bar dataKey="Adaptive" fill={ADAPT} isAnimationActive={false} /></BarChart></ResponsiveContainer></div></Section>
            <Section title="Queue length over time"><div className="h-[240px]"><ResponsiveContainer><LineChart data={series} margin={{ top: 6, right: 12, bottom: 0, left: -12 }}><CartesianGrid stroke="#1B222C" vertical={false} /><XAxis dataKey="t" tickFormatter={(v) => `${v}s`} {...axis} /><YAxis {...axis} /><Tooltip {...tip} /><Legend wrapperStyle={{ fontSize: 12 }} />
              <Line type="monotone" dataKey="Fixed" stroke={FIXED} dot={false} strokeWidth={2} isAnimationActive={false} /><Line type="monotone" dataKey="Adaptive" stroke={ADAPT} dot={false} strokeWidth={2} isAnimationActive={false} /></LineChart></ResponsiveContainer></div></Section>
          </div>
          {res.adaptive.emergency_events.length > 0 && (
            <Section title="Emergency handling (adaptive)" hint="Fixed timer vehicles must wait for the normal cycle.">
              <table className="tbl"><thead><tr><th>Approach</th><th>Status</th><th className="text-right">Siren to priority green</th></tr></thead><tbody>{res.adaptive.emergency_events.map((e: any) => <tr key={e.id}><td>{e.approach}</td><td>{e.status === "COMPLETED" ? "Recovered" : e.status}</td><td className="num text-[17px] text-right">{e.response_time_s?.toFixed(1)} s</td></tr>)}</tbody></table>
              <p className="text-[13px] text-ink-300 mt-2">Average vehicle delay at the stop line: fixed {res.fixed.emergency_avg_delay_s ?? "n/a"} s, adaptive {res.adaptive.emergency_avg_delay_s ?? "n/a"} s.</p>
            </Section>
          )}
        </>
      )}

      <Section title="Saved runs" hint="Every run is stored with the timing configuration it used.">
        {hist.length === 0 ? <Empty title="Nothing saved yet" /> : (
          <table className="tbl"><thead><tr><th>When</th><th>Scenario</th><th>Controller</th><th>Duration</th><th className="text-right">Avg wait</th><th className="text-right">Longest wait</th><th className="text-right">Through</th></tr></thead>
            <tbody>{hist.map((h) => <tr key={h.id}><td>{fmtTime(h.ts)}</td><td>{h.scenario}</td><td>{h.controller === "fixed" ? "Fixed timer" : "Adaptive"}</td><td>{h.duration / 60} min</td><td className="num text-right">{h.metrics.avg_wait_s} s</td><td className="num text-right">{h.metrics.max_wait_s} s</td><td className="num text-right">{h.metrics.throughput}</td></tr>)}</tbody></table>
        )}
      </Section>
    </Page>
  );
}
