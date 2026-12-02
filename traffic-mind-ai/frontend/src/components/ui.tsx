import { ReactNode, useId } from "react";
import type { Lamp } from "../lib/types";

export const LAMP_HEX: Record<Lamp, string> = { R: "#FF4B4B", A: "#FFB21F", G: "#2EE07F" };

export function Section({ title, aside, accent, children, className = "", hint }: {
  title: ReactNode; aside?: ReactNode; accent?: string; children: ReactNode; className?: string; hint?: ReactNode }) {
  return (
    <section className={`ledger ${className}`} style={accent ? ({ ["--accent" as any]: accent }) : undefined}>
      <header className="flex items-baseline justify-between gap-4 mb-3">
        <div>
          <h2 className="ledger-title">{title}</h2>
          {hint && <p className="text-[12.5px] text-ink-400 mt-0.5 max-w-[62ch]">{hint}</p>}
        </div>
        {aside && <div className="flex items-center gap-2 shrink-0">{aside}</div>}
      </header>
      {children}
    </section>
  );
}

export function Plate({ children, accent, className = "" }: { children: ReactNode; accent?: string; className?: string }) {
  return <div className={`plate ${className}`} style={accent ? ({ ["--accent" as any]: accent }) : undefined}>{children}</div>;
}

export function Stat({ label, value, unit, tone, size = "md" }: { label: string; value: ReactNode; unit?: string; tone?: string; size?: "sm" | "md" | "lg" }) {
  const sz = size === "lg" ? "text-[56px]" : size === "md" ? "text-[34px]" : "text-[24px]";
  return (
    <div className="min-w-0">
      <div className="text-[12px] text-ink-400 leading-tight">{label}</div>
      <div className={`num leading-none mt-1 ${sz}`} style={{ color: tone ?? "#E4EAF1" }}>
        {value}{unit && <span className="text-[0.4em] ml-1 text-ink-400 font-medium">{unit}</span>}
      </div>
    </div>
  );
}

export function Seg<T extends string>({ value, options, onChange, disabled }: {
  value: T; options: { value: T; label: ReactNode; title?: string }[]; onChange: (v: T) => void; disabled?: boolean }) {
  return (
    <div role="radiogroup" className="inline-flex border border-ink-600 bg-ink-950">
      {options.map((o) => {
        const on = o.value === value;
        return (
          <button key={o.value} role="radio" aria-checked={on} title={o.title} disabled={disabled} onClick={() => onChange(o.value)}
            className={`px-3 h-[30px] text-[13px] font-semibold transition-colors ${on ? "bg-tele-faint text-tele shadow-[inset_0_-2px_0_#38D0F2]" : "text-ink-300 hover:text-ink-100 hover:bg-ink-800"} disabled:opacity-40`}>
            {o.label}
          </button>
        );
      })}
    </div>
  );
}

export function Row({ label, hint, error, children }: { label: string; hint?: ReactNode; error?: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-1 sm:grid-cols-[210px_minmax(0,1fr)] gap-x-6 gap-y-1 py-2.5 border-b border-ink-800 items-start">
      <div>
        <div className="text-[13.5px] text-ink-100 font-medium">{label}</div>
        {hint && <div className="text-[12px] text-ink-400 leading-snug mt-0.5">{hint}</div>}
      </div>
      <div className="min-w-0">{children}{error && <div role="alert" className="text-[12px] text-sig-red mt-1">{error}</div>}</div>
    </div>
  );
}

export function NumField({ value, onChange, min, max, step = 1, unit, invalid }: {
  value: number; onChange: (v: number) => void; min: number; max: number; step?: number; unit?: string; invalid?: boolean }) {
  const id = useId();
  return (
    <div className="flex items-center gap-3">
      <input id={id} type="range" min={min} max={max} step={step} value={value} onChange={(e) => onChange(parseFloat(e.target.value))} aria-label="slider" className="flex-1 min-w-[80px]" />
      <div className="flex items-center gap-1.5 w-[110px] shrink-0">
        <input type="number" className="field text-right" aria-invalid={invalid} min={min} max={max} step={step} value={Number.isFinite(value) ? value : ""}
          onChange={(e) => onChange(parseFloat(e.target.value))} />
        {unit && <span className="text-[12px] text-ink-400 w-6">{unit}</span>}
      </div>
    </div>
  );
}

export function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label?: string }) {
  return (
    <button role="switch" aria-checked={checked} aria-label={label} onClick={() => onChange(!checked)}
      className={`relative w-[42px] h-[22px] border transition-colors ${checked ? "bg-tele-faint border-tele" : "bg-ink-950 border-ink-600"}`}>
      <span className={`absolute top-[3px] w-[14px] h-[14px] transition-all ${checked ? "left-[23px] bg-tele" : "left-[3px] bg-ink-400"}`} />
    </button>
  );
}

export function Dot({ tone = "off", pulse }: { tone?: "ok" | "warn" | "bad" | "off" | "info"; pulse?: boolean }) {
  const c = { ok: "#2EE07F", warn: "#FFB21F", bad: "#FF4B4B", off: "#445063", info: "#38D0F2" }[tone];
  return <span className={`inline-block w-[7px] h-[7px] rounded-full shrink-0 ${pulse ? "blink" : ""}`} style={{ background: c, boxShadow: tone === "off" ? "none" : `0 0 8px ${c}` }} />;
}

export function Tag({ children, tone = "off" }: { children: ReactNode; tone?: "ok" | "warn" | "bad" | "off" | "info" }) {
  const c = { ok: "#2EE07F", warn: "#FFB21F", bad: "#FF4B4B", off: "#93A1B3", info: "#38D0F2" }[tone];
  return <span className="inline-flex items-center gap-1.5 text-[12px] font-semibold px-2 h-[22px] border" style={{ color: c, borderColor: c + "55", background: c + "12" }}>{children}</span>;
}

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="py-8 px-1 max-w-[56ch]">
      <div className="h-display text-[20px]">{title}</div>
      {children && <p className="text-ink-300 mt-1.5 leading-relaxed">{children}</p>}
      {action && <div className="mt-3">{action}</div>}
    </div>
  );
}

/** vertical 3-lamp head glyph */
export function LampHead({ lamp, size = 14, label }: { lamp: Lamp; size?: number; label?: string }) {
  const lamps: Lamp[] = ["R", "A", "G"];
  return (
    <span className="inline-flex items-center gap-2">
      <span className="inline-flex flex-col gap-[3px] bg-ink-950 border border-ink-600 p-[3px]" aria-label={`signal ${lamp}`}>
        {lamps.map((l) => (
          <span key={l} style={{ width: size, height: size, borderRadius: "50%", background: l === lamp ? LAMP_HEX[l] : "#1B2129",
            boxShadow: l === lamp ? `0 0 10px ${LAMP_HEX[l]}` : "none" }} />
        ))}
      </span>
      {label && <span className="num text-[18px]">{label}</span>}
    </span>
  );
}

/** circular readout of the current signal stage: arc = elapsed fraction, colour = stage meaning */
export function PhaseRing({ fraction, color, size = 200, children }: { fraction: number | null; color: string; size?: number; children?: ReactNode }) {
  const r = size / 2 - 10; const c = 2 * Math.PI * r;
  const f = fraction === null ? 1 : Math.max(0, Math.min(1, fraction));
  return (
    <div className="relative" style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="#1C232D" strokeWidth={6} />
        {Array.from({ length: 60 }).map((_, i) => {
          const a = (i / 60) * Math.PI * 2; const x1 = size / 2 + Math.cos(a) * (r - 9), y1 = size / 2 + Math.sin(a) * (r - 9);
          const x2 = size / 2 + Math.cos(a) * (r - (i % 5 === 0 ? 17 : 13)), y2 = size / 2 + Math.sin(a) * (r - (i % 5 === 0 ? 17 : 13));
          return <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} stroke="#2E3845" strokeWidth={1} />;
        })}
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={color} strokeWidth={6} strokeDasharray={c} strokeDashoffset={c * (1 - f)}
          style={{ transition: "stroke-dashoffset .12s linear, stroke .3s", filter: `drop-shadow(0 0 6px ${color})` }} />
      </svg>
      <div className="absolute inset-0 grid place-items-center text-center">{children}</div>
    </div>
  );
}

export function Meter({ value, max = 1, color = "#38D0F2", marker }: { value: number; max?: number; color?: string; marker?: number }) {
  const w = Math.max(0, Math.min(1, value / max)) * 100;
  return (
    <div className="relative h-[8px] bg-ink-800 overflow-hidden">
      <div className="absolute inset-y-0 left-0 transition-[width] duration-150" style={{ width: `${w}%`, background: color }} />
      {marker !== undefined && <div className="absolute inset-y-0 w-[2px] bg-ink-100" style={{ left: `${(marker / max) * 100}%` }} />}
    </div>
  );
}

export function fmtTime(ts: number) { return new Date(ts * 1000).toLocaleTimeString([], { hour12: false }); }
export function fmtDur(s: number | null | undefined) { return s === null || s === undefined ? "n/a" : `${s.toFixed(1)} s`; }
export function download(name: string, text: string, mime = "application/json") {
  const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([text], { type: mime })); a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
