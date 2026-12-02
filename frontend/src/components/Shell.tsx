import { AnimatePresence, motion } from "framer-motion";
import { ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { ROUTES, routeFor } from "../lib/routes";
import { useStore } from "../lib/store";
import { APPROACHES, APPROACH_NAME, STAGE_LABEL, type Approach } from "../lib/types";
import { Dot, LampHead, Tag } from "./ui";

/* ------------------------------------------------------------------ boot sequence */
export function Boot({ ready, failed }: { ready: boolean; failed: boolean }) {
  const [step, setStep] = useState(0);
  useEffect(() => { const id = window.setInterval(() => setStep((s) => s + 1), 380); return () => window.clearInterval(id); }, []);
  const lamp = (i: number) => (step - i) % 6 === 0 ? "R" : (step - i) % 6 === 1 || (step - i) % 6 === 2 ? "A" : "G";
  return (
    <AnimatePresence>
      {!ready && (
        <motion.div key="boot" className="absolute inset-0 z-50 grid place-items-center bg-ink-950" exit={{ opacity: 0 }} transition={{ duration: 0.6 }}>
          <div className="text-center">
            <div className="flex gap-6 justify-center mb-8">
              {["N", "E", "S", "W"].map((a, i) => (
                <motion.div key={a} initial={{ y: 16, opacity: 0 }} animate={{ y: 0, opacity: 1 }} transition={{ delay: i * 0.12, duration: 0.5 }} className="flex flex-col items-center gap-2">
                  <LampHead lamp={step < i + 1 ? "R" : (step - i) % 4 === 0 ? "R" : (step - i) % 4 === 1 ? "A" : "G"} size={18} />
                  <span className="num text-ink-400 text-[16px]">{a}</span>
                </motion.div>
              ))}
            </div>
            <div className="h-display text-[38px]">Traffic Mind AI</div>
            <div className="text-ink-300 mt-2">{failed ? "" : "Connecting to the signal controller"}</div>
            {failed && (
              <div className="mt-3 max-w-[52ch] text-sig-amber leading-relaxed">
                The controller backend is not reachable. Start the application with <b>scripts/run</b> (or <b>python -m backend</b>) and this page will connect automatically.
              </div>
            )}
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

/* ------------------------------------------------------------------ sidebar */
export function Sidebar({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { state, vision, audio, audioAt } = useStore();
  const eng = state?.engine;
  const hw = state?.hardware;
  const now = Date.now();
  const status = (path: string): { tone: "ok" | "warn" | "bad" | "off" | "info"; pulse?: boolean } | null => {
    switch (path) {
      case "/": return eng?.estop ? { tone: "bad" } : eng?.emergency ? { tone: "bad", pulse: true } : null;
      case "/emergency": return eng?.emergency ? { tone: "bad", pulse: true } : null;
      case "/camera": return vision?.running ? { tone: vision.data_fresh ? "ok" : "warn" } : { tone: "off" };
      case "/audio": return now - audioAt < 4000 ? { tone: "ok" } : { tone: "off" };
      case "/hardware": return hw?.connected ? { tone: hw.in_sync ? "ok" : "warn" } : hw?.configured ? { tone: "bad" } : { tone: "off" };
      case "/control": return eng?.mode === "MANUAL" ? { tone: "warn" } : null;
      default: return null;
    }
  };
  const groups = useMemo(() => Array.from(new Set(ROUTES.map((r) => r.group))), []);
  return (
    <>
      {open && <div className="lg:hidden fixed inset-0 z-30 bg-black/60" onClick={onClose} />}
      <nav aria-label="Main" className={`fixed lg:static z-40 inset-y-0 left-0 w-[232px] shrink-0 bg-ink-900 border-r border-ink-700 flex flex-col transition-transform lg:translate-x-0 ${open ? "translate-x-0" : "-translate-x-full"}`}>
        <div className="px-5 pt-5 pb-4 border-b border-ink-700">
          <div className="flex items-center gap-3">
            <LampHead lamp={eng?.signals?.N ?? "R"} size={9} />
            <div>
              <div className="h-display text-[23px] leading-none">Traffic Mind</div>
              <div className="text-[12px] text-ink-400 mt-1">Adaptive signal operations</div>
            </div>
          </div>
        </div>
        <div className="flex-1 overflow-y-auto py-2">
          {groups.map((g) => (
            <div key={g} className="mt-3 first:mt-1">
              <div className="px-5 pb-1 text-[12px] text-ink-500 font-medium">{g}</div>
              {ROUTES.filter((r) => r.group === g).map((r) => {
                const st = status(r.path);
                return (
                  <NavLink key={r.path} to={r.path} end={r.path === "/"} onClick={onClose}
                    className={({ isActive }) => `group relative flex items-center justify-between h-[34px] pl-5 pr-4 text-[14px] transition-colors ${isActive ? "text-ink-100 bg-ink-800" : "text-ink-300 hover:text-ink-100 hover:bg-ink-850"}`}>
                    {({ isActive }) => (
                      <>
                        <span className={`absolute left-0 top-1 bottom-1 w-[3px] transition-opacity ${isActive ? "bg-tele opacity-100" : "opacity-0"}`} />
                        <span>{r.label}</span>
                        {st && <Dot tone={st.tone} pulse={st.pulse} />}
                      </>
                    )}
                  </NavLink>
                );
              })}
            </div>
          ))}
        </div>
        <div className="px-5 py-3 border-t border-ink-700 text-[12px] text-ink-400 leading-snug">
          Academic prototype. Not for controlling public roads.
        </div>
      </nav>
    </>
  );
}

/* ------------------------------------------------------------------ top bar */
export function TopBar({ onMenu, onPalette }: { onMenu: () => void; onPalette: () => void }) {
  const { state, connected, run, sound, setSound } = useStore();
  const loc = useLocation();
  const eng = state?.engine;
  const modes = state?.modes;
  const hw = state?.hardware;
  const r = routeFor(loc.pathname);
  const remaining = eng?.stage_remaining;
  return (
    <header className="h-[52px] shrink-0 bg-ink-900 border-b border-ink-700 flex items-center gap-3 px-4 z-20">
      <button className="lg:hidden btn btn-sm" onClick={onMenu} aria-label="Open navigation">Menu</button>
      <div className="min-w-0 mr-auto">
        <h1 className="h-display text-[22px] leading-none truncate">{r.label}</h1>
      </div>
      <div className="hidden md:flex items-center gap-2">
        {modes && <Tag tone={state?.input.ok ? "ok" : "warn"}><Dot tone={state?.input.ok ? "ok" : "warn"} />{modes.input_source === "simulation" ? "Simulated traffic" : state?.input.ok ? "Camera traffic" : "Camera: no data"}</Tag>}
        {modes && (modes.output_mode === "virtual"
          ? <Tag tone="info">Virtual signals</Tag>
          : <Tag tone={hw?.connected ? (hw.in_sync ? "ok" : "warn") : "bad"}><Dot tone={hw?.connected ? "ok" : "bad"} />Arduino {hw?.connected ? (hw.in_sync ? "in sync" : "syncing") : "not connected"}</Tag>)}
        {eng && <Tag tone={eng.controller === "adaptive" ? "info" : "warn"}>{eng.mode === "MANUAL" ? "Manual" : eng.controller === "adaptive" ? "Adaptive" : "Fixed timer"}</Tag>}
      </div>
      {eng && (
        <div className="hidden sm:flex items-center gap-2 pl-3 border-l border-ink-700">
          <LampHead lamp={eng.signals[(eng.phase === "NS" ? "N" : "E") as Approach]} size={8} />
          <div className="leading-none">
            <div className="num text-[22px] text-ink-100">{remaining === null || remaining === undefined ? "hold" : remaining.toFixed(0)}<span className="text-[12px] text-ink-400 ml-0.5">{remaining === null || remaining === undefined ? "" : "s"}</span></div>
            <div className="text-[11px] text-ink-400 mt-0.5">{STAGE_LABEL[eng.stage] ?? eng.stage}</div>
          </div>
        </div>
      )}
      <button className="btn btn-sm hidden md:inline-flex" onClick={onPalette} title="Go to page (Ctrl+K)">Go to…</button>
      <button className="btn btn-sm hidden md:inline-flex" onClick={() => setSound(!sound)} aria-pressed={sound} title="Beep on emergency and e-stop">{sound ? "Alerts on" : "Alerts off"}</button>
      {eng?.estop
        ? <button className="btn btn-go" onClick={() => run(() => api.post("/control/reset"), "Emergency stop cleared. Restarting with all-red.")}>Reset e-stop</button>
        : <button className="btn btn-danger" onClick={() => run(() => api.post("/control/estop"), "Emergency stop: all approaches red.")} title="Immediately sets every approach to red and latches until reset">Emergency stop</button>}
      <span title={connected ? "Live connection" : "Reconnecting"} className="pl-1"><Dot tone={connected ? "ok" : "bad"} pulse={!connected} /></span>
    </header>
  );
}

/* ------------------------------------------------------------------ emergency banner (global) */
export function EmergencyBanner() {
  const { state, run } = useStore();
  const eng = state?.engine;
  const ev = eng?.emergency;
  const nav = useNavigate();
  return (
    <AnimatePresence initial={false}>
      {(ev || eng?.estop) && (
        <motion.div key="b" initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden z-20 shrink-0">
          <div className={`px-4 py-2.5 flex flex-wrap items-center gap-x-4 gap-y-2 border-b ${eng?.estop ? "bg-[#2a1012] border-sig-red/60" : "bg-[#2a1214] border-sig-red/50"}`}>
            {eng?.estop ? (
              <>
                <b className="text-sig-red num text-[18px]">Emergency stop latched</b>
                <span className="text-ink-200">All approaches are red. Press Reset e-stop in the top bar to resume with a full all-red clearance.</span>
              </>
            ) : ev && (
              <>
                <Tag tone="bad"><Dot tone="bad" pulse />Emergency #{ev.id}</Tag>
                <Tag tone={ev.origin === "real" ? "bad" : "warn"}>{ev.origin === "real" ? "Real siren" : ev.origin === "simulated" ? "Simulated" : "Operator"}</Tag>
                {ev.status === "AWAITING_DIRECTION" ? (
                  <>
                    <span className="text-ink-100">Siren confirmed{ev.confidence ? ` (${(ev.confidence * 100).toFixed(0)}%)` : ""}. A single microphone cannot tell which way the vehicle is coming. Choose the approach:</span>
                    <span className="flex gap-1.5">
                      {APPROACHES.map((a) => <button key={a} className="btn btn-sm btn-primary" onClick={() => run(() => api.post("/emergency/direction", { approach: a }))}>{APPROACH_NAME[a]}</button>)}
                      <button className="btn btn-sm" onClick={() => run(() => api.post("/emergency/cancel"), "Event dismissed as a false alarm.")}>False alarm</button>
                    </span>
                  </>
                ) : (
                  <>
                    <span className="text-ink-100">
                      Priority for <b>{ev.approach ? APPROACH_NAME[ev.approach as Approach] : "?"}</b> ({ev.direction_basis === "scenario" ? "scenario" : ev.direction_basis === "demo_policy" ? "demo policy" : "operator selected"}):
                      {" "}{STAGE_LABEL[eng!.stage] ?? eng!.stage}{eng!.stage_remaining !== null && eng!.stage_remaining !== undefined ? `, ${eng!.stage_remaining.toFixed(0)} s` : ""}
                    </span>
                    {eng!.stage === "PRIORITY_GREEN" && <button className="btn btn-sm" onClick={() => run(() => api.post("/emergency/end"), "Priority ended.")}>End priority</button>}
                  </>
                )}
                <button className="btn btn-sm ml-auto" onClick={() => nav("/emergency")}>Open emergency center</button>
              </>
            )}
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export function EmergencyVignette() {
  const { state } = useStore();
  const ev = state?.engine.emergency;
  return (
    <AnimatePresence>
      {ev && (
        <motion.div key="v" className="pointer-events-none absolute inset-0 z-10" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
          style={{ boxShadow: "inset 0 0 90px 10px rgba(255,59,59,.28)", animation: "blink 1.4s ease-in-out infinite" }} />
      )}
    </AnimatePresence>
  );
}

/* ------------------------------------------------------------------ toasts */
export function Toasts() {
  const { toasts, dismiss } = useStore();
  const col = { info: "#38D0F2", ok: "#2EE07F", warn: "#FFB21F", error: "#FF4B4B" } as const;
  return (
    <div className="fixed bottom-4 right-4 z-[60] flex flex-col gap-2 w-[min(380px,calc(100vw-32px))]" role="status" aria-live="polite">
      <AnimatePresence>
        {toasts.map((t) => (
          <motion.button key={t.id} layout initial={{ x: 40, opacity: 0 }} animate={{ x: 0, opacity: 1 }} exit={{ x: 40, opacity: 0 }} onClick={() => dismiss(t.id)}
            className="plate text-left px-4 py-3 text-[13.5px] text-ink-100 leading-snug" style={{ ["--accent" as any]: col[t.kind] }}>{t.text}</motion.button>
        ))}
      </AnimatePresence>
    </div>
  );
}

/* ------------------------------------------------------------------ command palette */
export function Palette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [q, setQ] = useState(""); const [i, setI] = useState(0);
  const nav = useNavigate(); const ref = useRef<HTMLInputElement>(null);
  const items = ROUTES.filter((r) => (r.label + " " + r.blurb).toLowerCase().includes(q.toLowerCase()));
  useEffect(() => { if (open) { setQ(""); setI(0); setTimeout(() => ref.current?.focus(), 20); } }, [open]);
  const go = (p: string) => { nav(p); onClose(); };
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-[70] bg-black/60 grid place-items-start pt-[14vh] justify-items-center" onMouseDown={onClose}>
      <div className="plate w-[min(560px,92vw)] p-3" onMouseDown={(e) => e.stopPropagation()} role="dialog" aria-label="Go to page">
        <input ref={ref} className="field" placeholder="Go to a page" value={q} onChange={(e) => { setQ(e.target.value); setI(0); }}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") { e.preventDefault(); setI((x) => Math.min(items.length - 1, x + 1)); }
            if (e.key === "ArrowUp") { e.preventDefault(); setI((x) => Math.max(0, x - 1)); }
            if (e.key === "Enter" && items[i]) go(items[i].path);
            if (e.key === "Escape") onClose();
          }} />
        <ul className="mt-2 max-h-[50vh] overflow-y-auto">
          {items.map((r, k) => (
            <li key={r.path}><button className={`w-full text-left px-3 py-2 ${k === i ? "bg-ink-800" : ""} hover:bg-ink-800`} onMouseEnter={() => setI(k)} onClick={() => go(r.path)}>
              <div className="text-ink-100 font-medium">{r.label}</div><div className="text-[12px] text-ink-400">{r.blurb}</div></button></li>
          ))}
          {items.length === 0 && <li className="px-3 py-3 text-ink-400">No matching page.</li>}
        </ul>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ page wrappers */
export function Page({ children, wide }: { children: ReactNode; wide?: boolean }) {
  const loc = useLocation();
  const r = routeFor(loc.pathname);
  return (
    <div className="absolute inset-0 overflow-y-auto pointer-events-auto bg-[rgba(9,12,16,.9)] backdrop-blur-[4px]">
      <div className={`mx-auto px-5 sm:px-8 py-7 ${wide ? "max-w-[1500px]" : "max-w-[1180px]"}`}>
        <p className="text-ink-300 max-w-[70ch] mb-7 leading-relaxed">{r.blurb}</p>
        <div className="flex flex-col gap-9">{children}</div>
      </div>
    </div>
  );
}

export function ScanLine() {
  return <motion.div className="pointer-events-none absolute top-0 left-0 right-0 h-[2px] z-30 overflow-hidden"><motion.div className="h-full w-1/3 bg-tele" style={{ boxShadow: "0 0 14px #38D0F2" }} initial={{ x: "-100%" }} animate={{ x: "320%" }} transition={{ duration: 0.7, ease: [0.2, 0.7, 0.1, 1] }} /></motion.div>;
}
