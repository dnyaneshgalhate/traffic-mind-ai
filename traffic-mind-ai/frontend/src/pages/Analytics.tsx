import { useEffect, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../lib/api";
import { useStore } from "../lib/store";
import { APPROACHES, APPROACH_NAME, APP_COLOR } from "../lib/types";
import { Page } from "../components/Shell";
import { Ribbon } from "../components/parts";
import { Empty, Section, Stat } from "../components/ui";

const tip = { contentStyle: { background: "#0E1217", border: "1px solid #2E3845", fontSize: 12 }, labelStyle: { color: "#93A1B3" } };

export default function Analytics() {
  const { samples, state } = useStore();
  const [a, setA] = useState<any>(null);
  useEffect(() => { const f = () => api.get("/analytics").then(setA).catch(() => {}); f(); const id = setInterval(f, 4000); return () => clearInterval(id); }, []);
  const data = useMemo(() => samples.map((s) => ({ t: s.t, ...Object.fromEntries(APPROACHES.map((k) => [`q${k}`, s.queue[k]])), ...Object.fromEntries(APPROACHES.map((k) => [`c${k}`, s.count[k]])) })), [samples]);
  const green = useMemo(() => { const tot = a?.green_total || 0; return APPROACHES.map((k) => ({ a: APPROACH_NAME[k], k, share: tot ? Math.round((a.green_served[k] / tot) * 1000) / 10 : 0, secs: a?.green_served?.[k] ?? 0 })); }, [a]);
  const counts = useMemo(() => Object.entries(a?.event_counts ?? {}).map(([k, v]) => ({ k, v: v as number })).sort((x, y) => y.v - x.v).slice(0, 12), [a]);
  const em = useMemo(() => (a?.emergencies ?? []).filter((e: any) => e.response_time_s != null).slice(0, 12).reverse().map((e: any, i: number) => ({ n: `#${e.id ?? i + 1}`, s: Math.round(e.response_time_s * 10) / 10 })), [a]);
  const sum = state?.sim.summary;
  const axis = { stroke: "#445063", fontSize: 11 };
  return (
    <Page wide>
      {sum && state?.modes.input_source === "simulation" && (
        <Section title="Current simulation run" hint="Measured from the vehicles simulated since the scenario started or was restarted.">
          <div className="flex flex-wrap gap-x-10 gap-y-4">
            <Stat label="Average wait" value={sum.avg_wait_s} unit="s" /><Stat label="Longest wait" value={sum.max_wait_s} unit="s" /><Stat label="Average queue" value={sum.avg_queue} unit="veh" />
            <Stat label="Vehicles through" value={sum.throughput} /><Stat label="Per minute" value={sum.throughput_per_min} /><Stat label="Green used" value={Math.round(sum.signal_utilization * 100)} unit="%" />
          </div>
        </Section>
      )}
      <Section title="Queued vehicles per approach" hint="Stationary vehicles in each approach, sampled once per second.">
        {data.length < 3 ? <Empty title="Collecting data">Samples arrive every second. The chart fills as the controller runs.</Empty> : (
          <div className="h-[260px]"><ResponsiveContainer><LineChart data={data} margin={{ top: 6, right: 12, bottom: 0, left: -18 }}>
            <CartesianGrid stroke="#1B222C" vertical={false} /><XAxis dataKey="t" tickFormatter={(v) => `${Math.round(v)}s`} {...axis} /><YAxis allowDecimals={false} {...axis} /><Tooltip {...tip} labelFormatter={(v) => `${Number(v).toFixed(0)} s`} /><Legend wrapperStyle={{ fontSize: 12 }} />
            {APPROACHES.map((k) => <Line key={k} type="stepAfter" dataKey={`q${k}`} name={APPROACH_NAME[k]} stroke={APP_COLOR[k]} dot={false} strokeWidth={2} isAnimationActive={false} />)}
          </LineChart></ResponsiveContainer></div>
        )}
      </Section>
      <Section title="Signal timing" hint="Lamp colour of each road over the last two minutes."><Ribbon samples={samples} n={120} /></Section>
      <div className="grid lg:grid-cols-2 gap-x-10 gap-y-9">
        <Section title="Share of green time" hint="Percentage of all green time given to each approach since start.">
          <div className="h-[220px]"><ResponsiveContainer><BarChart data={green} margin={{ top: 6, right: 8, bottom: 0, left: -12 }}>
            <CartesianGrid stroke="#1B222C" vertical={false} /><XAxis dataKey="a" {...axis} /><YAxis unit="%" {...axis} /><Tooltip {...tip} formatter={(v: any, _n, p: any) => [`${v}% (${Number(p.payload.secs).toFixed(0)} s)`, "Green share"]} />
            <Bar dataKey="share" isAnimationActive={false}>{green.map((g) => <Cell key={g.k} fill={APP_COLOR[g.k]} />)}</Bar></BarChart></ResponsiveContainer></div>
        </Section>
        <Section title="Emergency response time" hint="Seconds from siren confirmation to priority green, most recent events.">
          {em.length === 0 ? <Empty title="No completed events">Response times appear after an emergency event reaches priority green.</Empty> : (
            <div className="h-[220px]"><ResponsiveContainer><BarChart data={em} margin={{ top: 6, right: 8, bottom: 0, left: -12 }}>
              <CartesianGrid stroke="#1B222C" vertical={false} /><XAxis dataKey="n" {...axis} /><YAxis unit="s" {...axis} /><Tooltip {...tip} /><Bar dataKey="s" name="Response" fill="#38D0F2" isAnimationActive={false} /></BarChart></ResponsiveContainer></div>
          )}
        </Section>
      </div>
      <Section title="Recorded events by type" hint="Everything stored in the local database.">
        {counts.length === 0 ? <Empty title="No events recorded" /> : (
          <div className="h-[260px]"><ResponsiveContainer><BarChart data={counts} layout="vertical" margin={{ top: 0, right: 16, bottom: 0, left: 40 }}>
            <CartesianGrid stroke="#1B222C" horizontal={false} /><XAxis type="number" {...axis} allowDecimals={false} /><YAxis type="category" dataKey="k" width={130} {...axis} /><Tooltip {...tip} /><Bar dataKey="v" name="Events" fill="#1C7F96" isAnimationActive={false} /></BarChart></ResponsiveContainer></div>
        )}
      </Section>
    </Page>
  );
}
