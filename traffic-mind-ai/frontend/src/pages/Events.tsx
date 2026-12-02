import { useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";
import { useStore } from "../lib/store";
import { Page } from "../components/Shell";
import { Empty, Section, Tag, download, fmtTime } from "../components/ui";

const SEV: Record<string, "ok" | "warn" | "bad" | "off" | "info"> = { info: "off", warning: "warn", error: "bad", critical: "bad" };
const ORIGIN_LABEL: Record<string, string> = { real: "Real", simulated: "Simulated", hardware: "Hardware", operator: "Operator", system: "System" };

export default function Events() {
  const { run } = useStore();
  const [rows, setRows] = useState<any[]>([]);
  const [type, setType] = useState(""); const [origin, setOrigin] = useState(""); const [sev, setSev] = useState(""); const [q, setQ] = useState("");
  const [live, setLive] = useState(true);
  const load = () => { const p = new URLSearchParams({ limit: "500" }); if (type) p.set("type", type); if (origin) p.set("origin", origin); if (sev) p.set("severity", sev); return api.get(`/events?${p}`).then(setRows).catch(() => {}); };
  useEffect(() => { load(); if (!live) return; const id = setInterval(load, 2500); return () => clearInterval(id); }, [type, origin, sev, live]);
  const types = useMemo(() => Array.from(new Set(rows.map((r) => r.type))).sort(), [rows.length > 0 ? rows[0]?.id : 0]);
  const shown = useMemo(() => rows.filter((r) => !q || r.message.toLowerCase().includes(q.toLowerCase())), [rows, q]);
  const csv = () => { const esc = (v: any) => `"${String(v ?? "").replace(/"/g, '""')}"`; return ["id,time,type,severity,origin,message", ...shown.map((r) => [r.id, new Date(r.ts * 1000).toISOString(), r.type, r.severity, r.origin, r.message].map(esc).join(","))].join("\n"); };
  return (
    <Page wide>
      <Section title="Filters" aside={<><button className="btn btn-sm" onClick={() => download("traffic-mind-events.csv", csv(), "text/csv")} disabled={!shown.length}>Export CSV</button><button className="btn btn-sm" onClick={() => download("traffic-mind-events.json", JSON.stringify(shown, null, 2))} disabled={!shown.length}>Export JSON</button></>}>
        <div className="flex flex-wrap gap-3 items-end">
          <div><div className="text-[12px] text-ink-400 mb-1">Search</div><input className="field w-[240px]" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Text in message" /></div>
          <div><div className="text-[12px] text-ink-400 mb-1">Type</div><select className="field w-[190px]" value={type} onChange={(e) => setType(e.target.value)}><option value="">All types</option>{types.map((t) => <option key={t}>{t}</option>)}</select></div>
          <div><div className="text-[12px] text-ink-400 mb-1">Source</div><select className="field w-[150px]" value={origin} onChange={(e) => setOrigin(e.target.value)}><option value="">All</option>{Object.entries(ORIGIN_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></div>
          <div><div className="text-[12px] text-ink-400 mb-1">Severity</div><select className="field w-[130px]" value={sev} onChange={(e) => setSev(e.target.value)}><option value="">All</option>{["info", "warning", "error", "critical"].map((s) => <option key={s}>{s}</option>)}</select></div>
          <label className="flex items-center gap-2 h-[32px]"><input type="checkbox" checked={live} onChange={(e) => setLive(e.target.checked)} /> Update live</label>
        </div>
      </Section>
      <Section title={`${shown.length} events`} hint="Simulated and real events are labelled in the Source column. Hardware events come from the Arduino link.">
        {shown.length === 0 ? <Empty title="No events match">Change the filters, or wait for the system to record something.</Empty> : (
          <div className="max-h-[calc(100vh-380px)] min-h-[300px] overflow-y-auto"><table className="tbl">
            <thead><tr><th className="w-[84px]">Time</th><th className="w-[110px]">Source</th><th className="w-[160px]">Type</th><th className="w-[90px]">Severity</th><th>Message</th></tr></thead>
            <tbody>{shown.map((r) => <tr key={r.id}><td className="text-ink-300">{fmtTime(r.ts)}</td>
              <td><Tag tone={r.origin === "real" ? "bad" : r.origin === "hardware" ? "info" : r.origin === "simulated" ? "warn" : "off"}>{ORIGIN_LABEL[r.origin] ?? r.origin}</Tag></td>
              <td className="text-ink-300">{r.type}</td><td><Tag tone={SEV[r.severity] ?? "off"}>{r.severity}</Tag></td><td className="text-ink-100">{r.message}</td></tr>)}</tbody></table></div>
        )}
      </Section>
    </Page>
  );
}
