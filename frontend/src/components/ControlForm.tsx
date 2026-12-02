import { useEffect, useState } from "react";
import { api, ApiError } from "../lib/api";
import { useStore } from "../lib/store";
import { NumField, Row } from "./ui";

interface CC {
  green_min: number; green_max: number; yellow: number; all_red: number; fixed_green: number;
  w_count: number; w_queue: number; w_wait: number; hysteresis: number; starvation_limit: number;
  startup_lost: number; headway: number;
}
const FIELDS: { k: keyof CC; label: string; hint: string; min: number; max: number; step: number; unit?: string }[] = [
  { k: "green_min", label: "Minimum green", hint: "A phase always keeps green at least this long.", min: 2, max: 120, step: 1, unit: "s" },
  { k: "green_max", label: "Maximum green", hint: "The adaptive controller switches by this time if the other axis is waiting.", min: 4, max: 300, step: 1, unit: "s" },
  { k: "yellow", label: "Amber", hint: "Duration of the amber interval before red.", min: 1, max: 10, step: 0.5, unit: "s" },
  { k: "all_red", label: "All red", hint: "Clearance with every approach red before the next green.", min: 1, max: 10, step: 0.5, unit: "s" },
  { k: "fixed_green", label: "Fixed-timer green", hint: "Green per phase for the fixed-timer baseline and the no-data fallback.", min: 3, max: 120, step: 1, unit: "s" },
  { k: "w_count", label: "Weight: vehicles", hint: "Contribution of every vehicle in the approach zone.", min: 0, max: 10, step: 0.1 },
  { k: "w_queue", label: "Weight: queued vehicles", hint: "Extra contribution of vehicles that are stationary.", min: 0, max: 10, step: 0.1 },
  { k: "w_wait", label: "Weight: waiting time", hint: "Contribution per 10 s of the longest wait.", min: 0, max: 10, step: 0.1 },
  { k: "hysteresis", label: "Switch threshold", hint: "The other axis must score this many times higher before the controller leaves a served queue.", min: 1, max: 5, step: 0.05, unit: "×" },
  { k: "starvation_limit", label: "Starvation limit", hint: "An approach with waiting vehicles is guaranteed green after this long without one.", min: 10, max: 600, step: 5, unit: "s" },
  { k: "headway", label: "Discharge headway", hint: "Seconds per vehicle used to size the green for the queue.", min: 0.5, max: 10, step: 0.1, unit: "s" },
  { k: "startup_lost", label: "Start-up lost time", hint: "Seconds before the first vehicle moves once green starts.", min: 0, max: 10, step: 0.5, unit: "s" },
];

export function ControlForm() {
  const [cfg, setCfg] = useState<CC | null>(null);
  const [orig, setOrig] = useState<CC | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [general, setGeneral] = useState<string | null>(null);
  const { toast } = useStore();
  const load = () => api.get("/settings").then((s) => { setCfg(s.control); setOrig(s.control); setErrors({}); setGeneral(null); });
  useEffect(() => { load().catch(() => {}); }, []);
  if (!cfg || !orig) return <div className="text-ink-400">Loading timing settings…</div>;
  const dirty = JSON.stringify(cfg) !== JSON.stringify(orig);
  const apply = async () => {
    setErrors({}); setGeneral(null);
    try { const r = await api.put("/settings", { control: cfg }); setOrig(r.settings.control); setCfg(r.settings.control); toast("Timing applied. Takes effect from the next decision.", "ok"); }
    catch (e) {
      if (e instanceof ApiError && e.fields) {
        const m: Record<string, string> = {}; const g: string[] = [];
        e.fields.forEach((f) => { const key = f.field.replace(/^control\./, ""); if (key in cfg) m[key] = f.error; else g.push(f.error.replace(/^Value error, /, "")); });
        setErrors(m); setGeneral(g.join("; ") || null);
      } else toast(String(e), "error");
    }
  };
  return (
    <div>
      {FIELDS.map((f) => (
        <Row key={f.k} label={f.label} hint={f.hint} error={errors[f.k]}>
          <NumField value={cfg[f.k]} min={f.min} max={f.max} step={f.step} unit={f.unit} invalid={!!errors[f.k]} onChange={(v) => setCfg({ ...cfg, [f.k]: v })} />
        </Row>
      ))}
      {general && <div role="alert" className="text-sig-red text-[13px] mt-3">{general}</div>}
      <div className="flex gap-2 mt-4">
        <button className="btn btn-primary" disabled={!dirty} onClick={apply}>Apply timing</button>
        <button className="btn" disabled={!dirty} onClick={() => { setCfg(orig); setErrors({}); setGeneral(null); }}>Discard changes</button>
      </div>
    </div>
  );
}
