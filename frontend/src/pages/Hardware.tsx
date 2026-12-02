import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { useStore } from "../lib/store";
import { Page } from "../components/Shell";
import { Empty, LampHead, Row, Section, Seg, Stat, Tag } from "../components/ui";
import type { Lamp } from "../lib/types";

const PINS: Record<string, [string, string, string]> = { N: ["D2", "D3", "D4"], S: ["D5", "D6", "D7"], E: ["D8", "D9", "D10"], W: ["D11", "D12", "A0"] };
const NAMES: Record<string, string> = { N: "North", S: "South", E: "East", W: "West" };

function Wiring() {
  const rows: { a: string; c: string; pin: string; col: string }[] = [];
  Object.entries(PINS).forEach(([a, p]) => ["Red", "Amber", "Green"].forEach((c, i) => rows.push({ a, c, pin: p[i], col: ["#FF4B4B", "#FFB21F", "#2EE07F"][i] })));
  const H = rows.length * 34 + 40;
  return (
    <svg viewBox={`0 0 760 ${H}`} className="w-full max-w-[760px]" role="img" aria-label="Wiring schematic: each Arduino pin goes through a 220 ohm resistor and an LED to ground">
      <rect x="10" y="10" width="140" height={H - 20} fill="#12171E" stroke="#445063" />
      <text x="80" y="32" textAnchor="middle" fill="#93A1B3" fontSize="12">Arduino Uno</text>
      <line x1="720" y1="24" x2="720" y2={H - 14} stroke="#6B7889" strokeWidth="2" />
      <text x="720" y={H - 2} textAnchor="middle" fill="#93A1B3" fontSize="11">GND</text>
      {rows.map((r, i) => { const y = 54 + i * 34; return (
        <g key={i}>
          <text x="144" y={y + 4} textAnchor="end" fill="#E4EAF1" fontSize="12">{r.pin}</text>
          <line x1="150" y1={y} x2="260" y2={y} stroke="#6B7889" />
          <rect x="260" y={y - 7} width="52" height="14" fill="none" stroke="#C0CAD6" />
          <text x="286" y={y + 4} textAnchor="middle" fill="#93A1B3" fontSize="10">220 Ω</text>
          <line x1="312" y1={y} x2="470" y2={y} stroke="#6B7889" />
          <circle cx="490" cy={y} r="9" fill={r.col} opacity="0.9" />
          <path d={`M486 ${y - 5} l10 5 l-10 5 z`} fill="#0E1217" />
          <line x1="500" y1={y} x2="720" y2={y} stroke="#6B7889" />
          <text x="560" y={y + 4} fill="#93A1B3" fontSize="11">{NAMES[r.a]} {r.c.toLowerCase()}</text>
        </g>); })}
    </svg>
  );
}

export default function Hardware() {
  const { state, run } = useStore();
  const [ports, setPorts] = useState<any[] | null>(null);
  const [port, setPort] = useState("");
  const [log, setLog] = useState<any[]>([]);
  const logRef = useRef<HTMLDivElement>(null);
  const hw = state?.hardware;
  const scan = async () => { const r = await run(() => api.get("/hardware/ports")); setPorts(r?.ports ?? []); const a = r?.ports?.find((p: any) => p.arduino_like) ?? r?.ports?.[0]; if (a && !port) setPort(a.port); };
  useEffect(() => { scan(); }, []);
  useEffect(() => { if (state?.hardware.port && !port) setPort(state.hardware.port); }, [state?.hardware.port]);
  useEffect(() => { const f = () => api.get("/hardware/log").then((r) => setLog(r.log)).catch(() => {}); f(); const id = setInterval(f, 1000); return () => clearInterval(id); }, []);
  useEffect(() => { logRef.current?.scrollTo({ top: logRef.current.scrollHeight }); }, [log.length]);
  if (!state || !hw) return null;
  const mode = state.modes.output_mode;
  return (
    <Page wide>
      <div className="grid lg:grid-cols-2 gap-x-12 gap-y-9">
        <div className="flex flex-col gap-9 min-w-0">
          <Section title="Connection" aside={<Tag tone={hw.connected ? "ok" : mode === "virtual" ? "off" : "bad"}>{hw.connected ? "Connected" : mode === "virtual" ? "Not in use" : "Not connected"}</Tag>}>
            <Row label="Serial port" hint="Arduino boards usually appear as a USB serial or CH340 device.">
              <div className="flex gap-2">
                <select className="field" value={port} onChange={(e) => setPort(e.target.value)} disabled={!ports?.length}>
                  {ports?.length ? ports.map((p) => <option key={p.port} value={p.port}>{p.port} {p.description ? `: ${p.description}` : ""}{p.arduino_like ? " (looks like an Arduino)" : ""}</option>) : <option>{ports === null ? "Scanning…" : "No serial ports found"}</option>}
                </select><button className="btn" onClick={scan}>Rescan</button>
              </div>
              {ports?.length === 0 && <p className="text-sig-amber text-[12.5px] mt-1.5 leading-snug">No serial port was found. Plug in the Arduino with a data-capable USB cable. On Windows, install the CH340 driver if the board is a clone. On Linux, your user must be in the dialout group.</p>}
            </Row>
            <Row label="Signal output" hint="Both drives the virtual intersection and the LEDs from the same engine.">
              <Seg value={mode} options={[{ value: "virtual", label: "Virtual only" }, { value: "both", label: "Virtual and Arduino" }, { value: "arduino", label: "Arduino" }]}
                onChange={(v) => run(() => api.put("/settings", { output_mode: v, ...(v !== "virtual" && port ? { serial_port: port } : {}) }), "Output mode updated.")} />
            </Row>
            <div className="flex gap-2 mt-4">
              <button className="btn btn-primary" disabled={!port} onClick={() => run(() => api.put("/settings", { serial_port: port, output_mode: mode === "virtual" ? "both" : mode }), "Connecting to the Arduino…")}>{mode === "virtual" ? "Connect Arduino" : "Use this port"}</button>
              <button className="btn" disabled={mode === "virtual"} onClick={() => run(() => api.put("/settings", { output_mode: "virtual" }), "Arduino disconnected. Virtual signals continue.")}>Disconnect</button>
            </div>
            {hw.error && mode !== "virtual" && <p role="alert" className="text-sig-red text-[13px] mt-3 leading-snug">{hw.error}</p>}
          </Section>

          <Section title="What the lamps show" hint="Physical state is what the Arduino reported back, never what was requested. If the link drops, the physical lamps are shown as unknown.">
            <div className="flex flex-wrap gap-10 items-start">
              {[["Commanded", hw.commanded_state], ["Reported by Arduino", hw.physical_state]].map(([label, s]) => (
                <div key={label as string}><div className="text-[12px] text-ink-400 mb-2">{label}</div>
                  {s ? <div className="flex gap-4">{["N", "S", "E", "W"].map((a, i) => <div key={a} className="flex flex-col items-center gap-1"><LampHead lamp={(s as string)[i] as Lamp} size={12} /><span className="num text-ink-300">{a}</span></div>)}</div> : <div className="text-ink-500 h-[70px] grid place-items-center">Unknown</div>}</div>))}
              <div><div className="text-[12px] text-ink-400 mb-2">Agreement</div><Tag tone={hw.in_sync ? "ok" : hw.connected ? "warn" : "off"}>{hw.in_sync ? "In sync" : hw.connected ? "Catching up" : "No link"}</Tag></div>
            </div>
            <div className="flex flex-wrap gap-x-10 gap-y-4 mt-6">
              <Stat size="sm" label="Firmware" value={hw.fw_version ?? "n/a"} /><Stat size="sm" label="Device mode" value={hw.device_mode ?? "n/a"} />
              <Stat size="sm" label="Round trip" value={hw.rtt_ms ?? "n/a"} unit={hw.rtt_ms ? "ms" : ""} /><Stat size="sm" label="Acknowledged" value={hw.stats?.acks ?? 0} />
              <Stat size="sm" label="Rejected" value={hw.stats?.naks ?? 0} /><Stat size="sm" label="No reply" value={hw.stats?.ack_timeouts ?? 0} />
            </div>
            {hw.last_nak && <p className="text-[13px] text-sig-amber mt-3">Last rejection: {hw.last_nak.cmd} {hw.last_nak.reason}. Temporary rejections such as ALLRED_PENDING mean the firmware is enforcing the clearance time and the command is retried.</p>}
          </Section>

          <Section title="Serial diagnostics" hint="Latest frames between the computer and the Arduino. TX goes to the device, RX comes back.">
            {log.length === 0 ? <Empty title="No traffic yet">{mode === "virtual" ? "Select Virtual and Arduino to start the link." : "Waiting for the device to answer."}</Empty> :
              <div ref={logRef} className="h-[260px] overflow-y-auto bg-ink-950 border border-ink-700 p-2 font-mono text-[11.5px] leading-[1.55]">
                {log.map((l, i) => <div key={i} className={l.dir === "tx" ? "text-tele" : "text-ink-300"}><span className="text-ink-500">{new Date(l.t * 1000).toLocaleTimeString([], { hour12: false })}</span> {l.dir === "tx" ? "TX" : "RX"} {l.line}</div>)}
              </div>}
          </Section>
        </div>

        <div className="flex flex-col gap-9 min-w-0">
          <Section title="Pin map" hint="Twelve LEDs plus the on-board LED on D13 as a status indicator.">
            <table className="tbl"><thead><tr><th>Road</th><th>Red</th><th>Amber</th><th>Green</th></tr></thead>
              <tbody>{Object.entries(PINS).map(([a, p]) => <tr key={a}><td>{NAMES[a]}</td>{p.map((x, i) => <td key={i} className="num text-[16px]" style={{ color: ["#FF4B4B", "#FFB21F", "#2EE07F"][i] }}>{x}</td>)}</tr>)}</tbody></table>
            <p className="text-[12.5px] text-ink-400 mt-2 leading-snug">D13 on-board LED: fast blink = safe all-red, steady = running, double flash = emergency stop. LEDs are active-high; if yours are wired to +5 V, set TM_ACTIVE_HIGH to 0 in the firmware.</p>
          </Section>

          <Section title="Wiring" hint="Same circuit for all twelve lamps: pin, resistor, LED, ground. Keep this low voltage: do not connect mains or high-current lamps to the pins.">
            <Wiring />
            <ul className="text-[13px] text-ink-200 leading-relaxed list-disc pl-5 mt-3">
              <li>Use 220 to 330 Ω in series with every LED. About 10 mA each, at most 4 lit at once.</li>
              <li>LED long leg (anode) toward the resistor, short leg to the shared ground rail.</li>
              <li>For brighter or larger lamps use a transistor or driver board with its own supply, never a pin directly.</li>
            </ul>
          </Section>

          <Section title="Upload the firmware (once)">
            <ol className="list-decimal pl-5 text-[13.5px] text-ink-200 leading-relaxed flex flex-col gap-1.5">
              <li>Connect the Arduino Uno by USB.</li>
              <li>Guided: run <code className="text-tele">scripts/upload_firmware</code>. It finds Arduino CLI and your port, compiles and uploads.</li>
              <li>Or with the Arduino IDE: open <code className="text-tele">firmware/TrafficMindFirmware/TrafficMindFirmware.ino</code>, choose board Arduino Uno and your port, press Upload.</li>
              <li>The board starts in safe all-red with the D13 LED blinking fast. Select its port above.</li>
            </ol>
          </Section>

          <Section title="Safety built into the firmware" hint="The computer decides. The Arduino only checks and drives lamps.">
            <ul className="text-[13.5px] text-ink-200 leading-relaxed list-disc pl-5 flex flex-col gap-1">
              <li>Starts in all red, and returns there after reset, invalid commands, serial loss or no message for 3 s (through amber if a lamp was green).</li>
              <li>Refuses any state with a green next to a conflicting green or amber.</li>
              <li>Green can only go to amber, amber to red, red to green. Red to green on a road needs the crossing road fully red for the clearance time.</li>
              <li>Every command is checksummed and answered with ACK or NAK. The computer never assumes success.</li>
              <li>Emergency stop is immediate and latched until a RESET command.</li>
            </ul>
          </Section>

          <Section title="Protocol TM1" hint="Frame: $TM1,seq,TYPE,args*CS then newline. CS is the XOR of all bytes between $ and *, as two hex digits.">
            <table className="tbl"><thead><tr><th>Command</th><th>Meaning</th></tr></thead><tbody>
              {[["PING", "Liveness check"], ["SET,NSEW", "Lamp state, e.g. SET,GGRR for N,S,E,W"], ["CFG,timeout,amber,allred", "Set timeouts in ms"], ["ESTOP", "All red now, latched"], ["RESET", "Clear the latch, go to safe state"], ["STAT", "Report state"]].map(([c, m]) => <tr key={c}><td className="font-mono text-[12px] text-tele">{c}</td><td>{m}</td></tr>)}</tbody></table>
            <p className="text-[12.5px] text-ink-400 mt-2">Replies: ACK,cmd,state,mode or NAK,cmd,reason. The device also sends HELLO on boot and HB once a second.</p>
          </Section>
        </div>
      </div>
    </Page>
  );
}
