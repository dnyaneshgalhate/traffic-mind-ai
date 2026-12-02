import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, ReactNode } from "react";
import { api, ApiError } from "./api";
import type { AudioResult, EventItem, Sample, StateMsg, VisionStats } from "./types";

export interface Toast { id: number; kind: "info" | "warn" | "error" | "ok"; text: string }
interface Ctx {
  state: StateMsg | null; connected: boolean; everConnected: boolean;
  events: EventItem[]; samples: Sample[]; audio: AudioResult | null; audioAt: number; vision: VisionStats | null;
  toasts: Toast[]; toast: (text: string, kind?: Toast["kind"]) => void; dismiss: (id: number) => void;
  run: <T>(fn: () => Promise<T>, okMsg?: string) => Promise<T | undefined>;
  sound: boolean; setSound: (v: boolean) => void;
}
const C = createContext<Ctx>(null as any);
export const useStore = () => useContext(C);

const ALERT_TYPES = new Set(["emergency_detected", "emergency_priority", "emergency_recovered", "estop", "interlock",
  "hardware_disconnected", "hardware_connected", "hardware_nak", "hardware_timeout", "siren_confirmed", "emergency_suppressed"]);

function beep(freq: number, ms: number) {
  try {
    const Ctx = window.AudioContext || (window as any).webkitAudioContext;
    const ctx = new Ctx(); const o = ctx.createOscillator(); const g = ctx.createGain();
    o.frequency.value = freq; o.connect(g); g.connect(ctx.destination); g.gain.value = 0.06; o.start();
    setTimeout(() => { o.stop(); ctx.close(); }, ms);
  } catch { /* audio not available */ }
}

export function StoreProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<StateMsg | null>(null);
  const [connected, setConnected] = useState(false);
  const [everConnected, setEver] = useState(false);
  const [events, setEvents] = useState<EventItem[]>([]);
  const [samples, setSamples] = useState<Sample[]>([]);
  const [audio, setAudio] = useState<AudioResult | null>(null);
  const [audioAt, setAudioAt] = useState(0);
  const [vision, setVision] = useState<VisionStats | null>(null);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [sound, setSoundState] = useState(() => { try { return localStorage.getItem("tm.sound") === "1"; } catch { return false; } });
  const soundRef = useRef(sound);
  const tid = useRef(1);

  const setSound = (v: boolean) => { setSoundState(v); soundRef.current = v; try { localStorage.setItem("tm.sound", v ? "1" : "0"); } catch { /* ignore */ } };
  const dismiss = useCallback((id: number) => setToasts((t) => t.filter((x) => x.id !== id)), []);
  const toast = useCallback((text: string, kind: Toast["kind"] = "info") => {
    const id = tid.current++;
    setToasts((t) => [...t.slice(-3), { id, kind, text }]);
    setTimeout(() => dismiss(id), kind === "error" ? 8000 : 4500);
  }, [dismiss]);

  const run = useCallback(async <T,>(fn: () => Promise<T>, okMsg?: string) => {
    try { const r = await fn(); if (okMsg) toast(okMsg, "ok"); return r; }
    catch (e) { toast(e instanceof ApiError || e instanceof Error ? e.message : String(e), "error"); return undefined; }
  }, [toast]);

  useEffect(() => {
    let ws: WebSocket | null = null; let stop = false; let retry: number | undefined; let ping: number | undefined;
    const open = () => {
      const url = `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`;
      ws = new WebSocket(url);
      ws.onopen = () => { setConnected(true); setEver(true); ping = window.setInterval(() => ws?.readyState === 1 && ws.send("ping"), 10000); };
      ws.onclose = () => { setConnected(false); window.clearInterval(ping); if (!stop) retry = window.setTimeout(open, 1200); };
      ws.onerror = () => ws?.close();
      ws.onmessage = (m) => {
        let d: any; try { d = JSON.parse(m.data); } catch { return; }
        switch (d.type) {
          case "state": setState(d); break;
          case "history": setEvents((d.events ?? []).map((e: any) => ({ ...e, ts: e.ts ?? Date.now() / 1000 }))); setSamples(d.series ?? []); break;
          case "event": {
            const e: EventItem = d.event;
            setEvents((p) => [e, ...p].slice(0, 400));
            if (ALERT_TYPES.has(e.type)) {
              const kind = e.severity === "critical" || e.severity === "error" ? "error" : e.severity === "warning" ? "warn" : "info";
              toast(e.message, kind);
              if (soundRef.current && (e.type === "emergency_detected" || e.type === "estop")) { beep(880, 180); setTimeout(() => beep(660, 220), 220); }
            }
            break;
          }
          case "sample": setSamples((p) => [...p.slice(-899), d.sample]); break;
          case "audio": setAudio(d.audio); setAudioAt(Date.now()); break;
          case "vision": setVision(d.vision); break;
        }
      };
    };
    open();
    return () => { stop = true; window.clearTimeout(retry); window.clearInterval(ping); ws?.close(); };
  }, [toast]);

  const value = useMemo(() => ({ state, connected, everConnected, events, samples, audio, audioAt, vision, toasts, toast, dismiss, run, sound, setSound }),
    [state, connected, everConnected, events, samples, audio, audioAt, vision, toasts, toast, dismiss, run, sound]);
  return <C.Provider value={value}>{children}</C.Provider>;
}
