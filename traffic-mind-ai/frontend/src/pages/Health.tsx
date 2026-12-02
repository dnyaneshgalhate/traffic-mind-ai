import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { useStore } from "../lib/store";
import { Page } from "../components/Shell";
import { Dot, Meter, Section, Stat } from "../components/ui";

type Tone = "ok" | "warn" | "bad" | "off";
function Line({ tone, label, value, detail }: { tone: Tone; label: string; value: string; detail?: string }) {
  return (
    <div className="grid grid-cols-[18px_190px_1fr] gap-x-3 py-2.5 border-b border-ink-800 items-start">
      <span className="pt-1.5"><Dot tone={tone} /></span><span className="text-ink-100 font-medium">{label}</span>
      <span><span className="text-ink-200">{value}</span>{detail && <span className="block text-[12.5px] text-ink-400 mt-0.5 break-words">{detail}</span>}</span>
    </div>
  );
}

export default function Health() {
  const { connected, state } = useStore();
  const [s, setS] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { const f = () => api.get("/system").then((r) => { setS(r); setErr(null); }).catch((e) => setErr(String(e.message ?? e))); f(); const id = setInterval(f, 2000); return () => clearInterval(id); }, []);
  if (!s) return <Page>{err ? <div className="text-sig-red">Cannot reach the backend: {err}</div> : <div className="text-ink-400">Loading…</div>}</Page>;
  const v = s.vision, sir = s.siren, hw = s.hardware, st = s.storage, loop = s.loop;
  const model = sir.model;
  const issues = [
    !v.weights_exist && "Vehicle weights missing", !model?.loaded && "No siren model loaded",
    state?.modes.output_mode !== "virtual" && !hw.connected && "Arduino not connected", loop.max_lag_ms > 250 && "Control loop lagging",
  ].filter(Boolean) as string[];
  return (
    <Page>
      <Section title="Summary">
        <div className="flex flex-wrap gap-x-12 gap-y-4">
          <Stat label="Backend" value={connected ? "Online" : "Offline"} tone={connected ? "#2EE07F" : "#FF4B4B"} size="sm" />
          <Stat label="Uptime" value={Math.floor(s.uptime_s / 60)} unit="min" size="sm" />
          <Stat label="Control loop" value={loop.hz} unit="Hz" size="sm" />
          <Stat label="Worst loop delay" value={loop.max_lag_ms.toFixed(0)} unit="ms" size="sm" tone={loop.max_lag_ms > 250 ? "#FFB21F" : undefined} />
          <Stat label="Open dashboards" value={s.ws_clients} size="sm" />
        </div>
        <p className="mt-4 text-ink-200">{issues.length === 0 ? "Everything configured is working." : `${issues.length} thing${issues.length > 1 ? "s" : ""} need attention: ${issues.join("; ")}.`}</p>
      </Section>

      <Section title="Computer" hint="Python and system load of the machine running the AI and the controller.">
        <Line tone="ok" label="Python" value={s.python} detail={s.platform} />
        {s.system?.cpu_percent !== undefined && <div className="py-3 border-b border-ink-800 grid grid-cols-1 sm:grid-cols-2 gap-6">
          <div><div className="flex justify-between text-[13px] mb-1"><span>Processor</span><span className="num text-[17px]">{s.system.cpu_percent}%</span></div><Meter value={s.system.cpu_percent} max={100} color={s.system.cpu_percent > 85 ? "#FFB21F" : "#38D0F2"} /></div>
          <div><div className="flex justify-between text-[13px] mb-1"><span>Memory (app uses {s.system.proc_rss_mb} MB)</span><span className="num text-[17px]">{s.system.mem_percent}%</span></div><Meter value={s.system.mem_percent} max={100} color={s.system.mem_percent > 85 ? "#FFB21F" : "#38D0F2"} /></div></div>}
      </Section>

      <Section title="Vision" hint="Vehicle detection model and camera pipeline.">
        <Line tone={v.detector.loaded ? "ok" : v.weights_exist ? "warn" : "bad"} label="Detector" value={v.detector.loaded ? "Loaded" : v.weights_exist ? "Weights found, not loaded yet" : "Weights missing"} detail={v.detector.error ?? v.weights} />
        <Line tone={v.running ? (v.data_fresh ? "ok" : "warn") : "off"} label="Camera" value={v.running ? `Running: ${v.source}` : "Stopped"} detail={v.running ? `${v.fps} fps, ${v.latency_ms ? v.latency_ms.toFixed(0) + " ms per frame" : "no inference yet"}` : v.error ?? undefined} />
      </Section>

      <Section title="Siren detection">
        <Line tone={model?.loaded ? "ok" : "warn"} label="Model" value={model?.loaded ? `${model.kind} loaded` : "Not loaded"} detail={model?.loaded ? model.path : model?.message} />
        <Line tone={sir.running ? "ok" : "off"} label="Audio input" value={sir.running ? "Listening" : "Stopped"} detail={sir.error ?? undefined} />
      </Section>

      <Section title="Arduino">
        <Line tone={!hw.configured ? "off" : hw.connected ? (hw.in_sync ? "ok" : "warn") : "bad"} label="Link" value={!hw.configured ? "Not in use" : hw.connected ? `Connected on ${hw.port} (firmware ${hw.fw_version ?? "?"})` : "Not connected"} detail={hw.error ?? undefined} />
        {hw.connected && <Line tone={hw.in_sync ? "ok" : "warn"} label="Lamps" value={`Device shows ${hw.physical_state}, commanded ${hw.commanded_state}`} detail={`Round trip ${hw.rtt_ms ?? "?"} ms · ${hw.stats?.acks ?? 0} ACK · ${hw.stats?.naks ?? 0} NAK · ${hw.stats?.ack_timeouts ?? 0} timeouts`} />}
      </Section>

      <Section title="Storage">
        <Line tone="ok" label="Local database" value={`${st.events} events recorded`} detail={st.local_db} />
        <Line tone={st.cloud.enabled ? (st.cloud.last_error ? "warn" : "ok") : "off"} label="Supabase sync" value={st.cloud.enabled ? `${st.cloud.sent} sent, ${st.cloud.queued} waiting, ${st.cloud.failed} failed` : "Not configured. Everything stays local."} detail={st.cloud.last_error ?? "Control never waits for the cloud."} />
      </Section>
    </Page>
  );
}
