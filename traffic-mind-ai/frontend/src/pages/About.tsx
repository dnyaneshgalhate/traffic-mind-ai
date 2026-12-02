import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { Page } from "../components/Shell";
import { Section, Tag } from "../components/ui";

function Flow() {
  const box = (x: number, y: number, w: number, t: string, sub: string, c = "#2E3845") => (
    <g><rect x={x} y={y} width={w} height="54" fill="#12171E" stroke={c} /><text x={x + 10} y={y + 22} fill="#E4EAF1" fontSize="13" fontWeight="600">{t}</text><text x={x + 10} y={y + 40} fill="#93A1B3" fontSize="11">{sub}</text></g>
  );
  const arrow = (x1: number, y1: number, x2: number, y2: number) => <line x1={x1} y1={y1} x2={x2} y2={y2} stroke="#445063" markerEnd="url(#ah)" />;
  return (
    <svg viewBox="0 0 900 290" className="w-full max-w-[900px]" role="img" aria-label="Data flow from camera and microphone through the controller to the signals">
      <defs><marker id="ah" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0 L8 4 L0 8 z" fill="#6B7889" /></marker></defs>
      {box(10, 20, 170, "Webcam", "USB camera or video file")}{arrow(180, 47, 210, 47)}
      {box(210, 20, 190, "YOLOv8 + tracker", "cars, motorbikes, buses, trucks")}{arrow(400, 47, 430, 47)}
      {box(430, 20, 170, "Approach zones", "counts, queues, waits", "#1C7F96")}
      {box(10, 130, 170, "Microphone", "USB mic or WAV file")}{arrow(180, 157, 210, 157)}
      {box(210, 130, 190, "Log-Mel + CNN", "siren vs road noise")}{arrow(400, 157, 430, 157)}
      {box(430, 130, 170, "Confirmation", "smoothing, N windows, cooldown", "#1C7F96")}
      {arrow(600, 47, 640, 120)}{arrow(600, 157, 640, 150)}
      {box(640, 110, 250, "Control engine", "fixed or adaptive, emergency priority, interlocks", "#38D0F2")}
      {arrow(765, 164, 765, 200)}
      {box(640, 200, 120, "Virtual", "dashboard, 3D")}{box(770, 200, 120, "Arduino", "12 LEDs")}
      <text x="10" y="270" fill="#6B7889" fontSize="12">The computer makes every decision. The Arduino only enforces safe lamp sequences and reports back.</text>
    </svg>
  );
}

export default function About() {
  const [s, setS] = useState<any>(null);
  useEffect(() => { api.get("/system").then(setS).catch(() => {}); }, []);
  const model = s?.siren?.model;
  return (
    <Page>
      <Section title="How it works"><Flow /></Section>
      <Section title="Models and what is trained">
        <table className="tbl"><thead><tr><th>Part</th><th>Model</th><th>Origin</th><th>Status on this computer</th></tr></thead><tbody>
          <tr><td>Vehicle detection</td><td>YOLOv8n, COCO classes car, motorcycle, bus, truck</td><td>Pretrained (Ultralytics). Optional fine-tuning scripts are included.</td><td>{s ? <Tag tone={s.vision.detector.loaded ? "ok" : s.vision.weights_exist ? "warn" : "bad"}>{s.vision.detector.loaded ? "Loaded" : s.vision.weights_exist ? "Present" : "Weights not downloaded"}</Tag> : "…"}</td></tr>
          <tr><td>Siren detection</td><td>CNN on 2 s log-Mel windows (baseline: random forest on 26 features)</td><td>Trained by you on the public figshare dataset. Nothing is pretrained or bundled.</td><td>{s ? <Tag tone={model?.loaded ? "ok" : "warn"}>{model?.loaded ? `${model.kind} loaded` : "Not trained yet"}</Tag> : "…"}</td></tr>
        </tbody></table>
        <p className="text-[13px] text-ink-300 mt-3 leading-relaxed max-w-[75ch]">Siren metrics shown anywhere in this app come from the evaluation of the model you trained, on clips held out from training. If no model is trained the app says so and never shows made-up probabilities.</p>
      </Section>
      <Section title="Safety limits you should know">
        <ul className="text-[14px] text-ink-200 leading-relaxed list-disc pl-5 flex flex-col gap-2 max-w-[80ch]">
          <li>A single microphone cannot reliably say where a siren is coming from. Direction is chosen by an operator, by a clearly labelled demo policy, or by a labelled simulation scenario.</li>
          <li>This is an academic tabletop prototype. It must not control signals on public roads.</li>
          <li>The firmware safety rules are tested against the real firmware logic compiled on a computer. They still need checking on your actual board and wiring, including the watchdog behaviour when you unplug the cable.</li>
          <li>Vehicle detection depends on camera angle, light and the approach zones you draw. Check the zones on your own camera view.</li>
          <li>Simulation results come from a simple deterministic model. They compare the two controllers fairly but are not a prediction of real roads.</li>
        </ul>
      </Section>
      <Section title="Keyboard">
        <p className="text-ink-200"><kbd className="px-1.5 py-0.5 border border-ink-600 bg-ink-800 text-[12px]">Ctrl</kbd> + <kbd className="px-1.5 py-0.5 border border-ink-600 bg-ink-800 text-[12px]">K</kbd> opens quick navigation to any page.</p>
      </Section>
      <Section title="Version"><p className="text-ink-300">Traffic Mind AI {s?.version ?? "1.0.0"} · Python {s?.python ?? "…"} · firmware protocol TM1</p></Section>
    </Page>
  );
}
