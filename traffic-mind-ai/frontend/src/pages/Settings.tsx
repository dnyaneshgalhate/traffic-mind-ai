import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../lib/api";
import { useStore } from "../lib/store";
import { Page } from "../components/Shell";
import { NumField, Row, Section, Seg, Tag, Toggle } from "../components/ui";

type Sec = "vision" | "siren";
const SIREN: { k: string; label: string; hint: string; min: number; max: number; step: number; unit?: string }[] = [
  { k: "threshold", label: "Siren threshold", hint: "Smoothed probability that counts as a siren window.", min: 0.5, max: 0.999, step: 0.01 },
  { k: "confirm_windows", label: "Consecutive windows", hint: "How many windows in a row must exceed the threshold.", min: 1, max: 20, step: 1 },
  { k: "ema_alpha", label: "Smoothing", hint: "Weight of the newest window (1 = no smoothing).", min: 0.05, max: 1, step: 0.05 },
  { k: "cooldown_s", label: "Cooldown", hint: "Ignore further confirmations for this long after one.", min: 0, max: 600, step: 1, unit: "s" },
  { k: "window_s", label: "Window length", hint: "The trained model expects 2 s windows. Change only if you retrain.", min: 0.5, max: 10, step: 0.5, unit: "s" },
  { k: "hop_s", label: "Window step", hint: "How often a new window is analysed.", min: 0.1, max: 5, step: 0.1, unit: "s" },
];
const VISION: typeof SIREN = [
  { k: "conf", label: "Detection confidence", hint: "Lower finds more vehicles and more false ones.", min: 0.05, max: 0.95, step: 0.05 },
  { k: "iou", label: "Overlap merge (IoU)", hint: "Boxes overlapping more than this are merged.", min: 0.1, max: 0.95, step: 0.05 },
  { k: "imgsz", label: "Inference size", hint: "Larger finds small vehicles but is slower.", min: 160, max: 1280, step: 32, unit: "px" },
  { k: "target_fps", label: "Processing rate", hint: "Frames analysed per second.", min: 1, max: 60, step: 1, unit: "fps" },
  { k: "stationary_px", label: "Stationary distance", hint: "A vehicle that moves less than this over a second counts as stopped (at 640 px width).", min: 0.5, max: 100, step: 0.5, unit: "px" },
  { k: "queue_min_stationary_s", label: "Time to count as queued", hint: "How long a vehicle must be stopped to enter the queue.", min: 0.2, max: 30, step: 0.1, unit: "s" },
];

function Form({ id, fields }: { id: Sec; fields: typeof SIREN }) {
  const { toast } = useStore();
  const [cfg, setCfg] = useState<any>(null); const [orig, setOrig] = useState<any>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  useEffect(() => { api.get("/settings").then((s) => { setCfg(s[id]); setOrig(s[id]); }).catch(() => {}); }, []);
  if (!cfg) return <div className="text-ink-400">Loading…</div>;
  const dirty = JSON.stringify(cfg) !== JSON.stringify(orig);
  const save = async () => {
    setErrors({});
    try { const patch = Object.fromEntries(fields.map((f) => [f.k, cfg[f.k]])); const r = await api.put("/settings", { [id]: patch }); setOrig(r.settings[id]); setCfg(r.settings[id]); toast("Settings saved.", "ok"); }
    catch (e) { if (e instanceof ApiError && e.fields) setErrors(Object.fromEntries(e.fields.map((f) => [f.field.replace(`${id}.`, ""), f.error]))); else toast(String(e), "error"); }
  };
  return (
    <div>
      {fields.map((f) => <Row key={f.k} label={f.label} hint={f.hint} error={errors[f.k]}><NumField value={cfg[f.k]} min={f.min} max={f.max} step={f.step} unit={f.unit} invalid={!!errors[f.k]} onChange={(v) => setCfg({ ...cfg, [f.k]: v })} /></Row>)}
      {id === "vision" && <Row label="Weights file" hint="Path to a YOLOv8 .pt file. Fine-tuned weights go here after you train them."><input className="field" value={cfg.weights} onChange={(e) => setCfg({ ...cfg, weights: e.target.value })} /></Row>}
      <div className="flex gap-2 mt-4"><button className="btn btn-primary" disabled={!dirty && !(id === "vision")} onClick={save}>Save</button><button className="btn" disabled={!dirty} onClick={() => setCfg(orig)}>Discard</button></div>
    </div>
  );
}

export default function Settings() {
  const { sound, setSound, run } = useStore();
  const [fx, setFx] = useState<"high" | "low">(() => { try { return localStorage.getItem("tm.fx") === "low" ? "low" : "high"; } catch { return "high"; } });
  const [s, setS] = useState<any>(null);
  useEffect(() => { api.get("/settings").then(setS).catch(() => {}); }, []);
  const setQuality = (v: "high" | "low") => { setFx(v); try { localStorage.setItem("tm.fx", v); } catch { /* ignore */ } window.dispatchEvent(new Event("tm-fx")); };
  return (
    <Page>
      <Section title="Interface">
        <Row label="3D graphics quality" hint="Low turns off glow effects and lowers resolution. Use it on older laptops."><Seg value={fx} options={[{ value: "high", label: "High" }, { value: "low", label: "Low" }]} onChange={setQuality} /></Row>
        <Row label="Sound alerts" hint="A short beep when an emergency starts or the emergency stop is pressed."><Toggle checked={sound} onChange={setSound} label="Sound alerts" /></Row>
      </Section>
      <Section title="Signal timing" hint="Green limits, amber, all red, weights and fairness are in Signal control."><Link to="/control" className="btn w-fit">Open signal control</Link></Section>
      <Section title="Vehicle detection"><Form id="vision" fields={VISION} /></Section>
      <Section title="Siren detection" hint="A change here applies the next time audio is started."><Form id="siren" fields={SIREN} /></Section>
      <Section title="Cloud storage" hint="Optional. Supabase keeps a copy of events for history across machines. Control, detection and the Arduino never depend on it.">
        <div className="flex items-center gap-3 mb-2"><Tag tone={s?.supabase_configured ? "ok" : "off"}>{s?.supabase_configured ? "Configured" : "Not configured"}</Tag></div>
        <p className="text-ink-300 text-[13.5px] leading-relaxed max-w-[70ch]">Credentials are read from the backend's <code className="text-tele">.env</code> file (SUPABASE_URL and SUPABASE_SERVICE_KEY) and are never sent to this page. Run the SQL in <code className="text-tele">database/migrations</code> in your Supabase project first. Restart the application after editing <code className="text-tele">.env</code>.</p>
      </Section>
      <Section title="Reset"><button className="btn" onClick={() => { if (confirm("Reset all timing, detection and siren settings to defaults?")) run(() => api.put("/settings", { control: {}, vision: { conf: 0.3, iou: 0.5, imgsz: 640, target_fps: 10, stationary_px: 6, queue_min_stationary_s: 1.5 }, siren: { threshold: 0.8, confirm_windows: 3, ema_alpha: 0.5, cooldown_s: 15, window_s: 2, hop_s: 0.5 } }), "Detection and siren settings restored. Timing is reset in Signal control.").then(() => location.reload()); }}>Restore detection and siren defaults</button></Section>
    </Page>
  );
}
