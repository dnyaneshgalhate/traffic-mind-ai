import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../lib/api";
import { useStore } from "../lib/store";
import { APPROACHES, APPROACH_NAME } from "../lib/types";
import { Page } from "../components/Shell";
import { Ticks } from "../components/parts";
import { Empty, Row, Section, Seg, Stat, Tag, Toggle } from "../components/ui";

const RES = [["640x480", "640 × 480"], ["1280x720", "1280 × 720"], ["1920x1080", "1920 × 1080"]];

export default function Camera() {
  const { state, vision, run, toast } = useStore();
  const [mode, setMode] = useState<"cam" | "file">("cam");
  const [devices, setDevices] = useState<{ index: number; label: string; width: number; height: number }[] | null>(null);
  const [scanning, setScanning] = useState(false);
  const [dev, setDev] = useState(0);
  const [res, setRes] = useState("1280x720");
  const [files, setFiles] = useState<string[]>([]);
  const [file, setFile] = useState("");
  const [streamKey, setStreamKey] = useState(0);
  const [zones, setZones] = useState("");
  const [zoneErr, setZoneErr] = useState<string | null>(null);
  const upRef = useRef<HTMLInputElement>(null);
  const running = !!vision?.running;
  const det = vision?.detector;

  const scan = async () => { setScanning(true); const r = await run(() => api.get("/camera/devices")); setDevices(r?.devices ?? []); if (r?.devices?.length) setDev(r.devices[0].index); setScanning(false); };
  const loadFiles = () => api.get("/camera/uploads").then((f: string[]) => { setFiles(f); if (!file && f.length) setFile(f[0]); }).catch(() => {});
  useEffect(() => { loadFiles(); api.get("/settings").then((s) => setZones(JSON.stringify(s.vision.zones, null, 1))).catch(() => {}); api.get("/camera/status").then(() => {}).catch(() => {}); }, []);

  const start = async () => {
    const [w, h] = res.split("x").map(Number);
    const r = await run(() => api.post("/camera/start", mode === "cam" ? { index: dev, width: w, height: h } : { file }));
    setStreamKey((k) => k + 1);
    if (r?.error) toast(r.error, "error");
  };
  const useAsInput = state?.modes.input_source === "camera";
  const applyZones = async () => {
    setZoneErr(null);
    try { const z = JSON.parse(zones); await api.put("/settings", { vision: { zones: z } }); toast("Approach zones saved.", "ok"); }
    catch (e) { setZoneErr(e instanceof SyntaxError ? "Zones must be valid JSON." : e instanceof ApiError ? e.message : String(e)); }
  };

  return (
    <Page wide>
      <div className="grid lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)] gap-x-10 gap-y-9">
        <div className="flex flex-col gap-9 min-w-0">
          <Section title="Video" aside={running ? <Tag tone="ok">{vision?.source}</Tag> : <Tag>Stopped</Tag>}>
            <div className="relative bg-black aspect-video w-full overflow-hidden border border-ink-700">
              {running && <img key={streamKey} src={`/api/camera/stream?k=${streamKey}`} alt="Annotated camera view with vehicle detections" className="w-full h-full object-contain" />}
              {!running && (
                <div className="absolute inset-0 grid place-items-center p-6">
                  {vision?.error
                    ? <Empty title="The camera could not start">{vision.error}</Empty>
                    : <Empty title="No video source running">Pick a webcam or a video file and press Start. Detections, tracking IDs and queue estimates appear on this view.</Empty>}
                </div>
              )}
            </div>
            <div className="flex flex-wrap gap-8 mt-4">
              <Stat size="sm" label="Frames per second" value={running ? vision!.fps.toFixed(1) : "n/a"} />
              <Stat size="sm" label="Detection time" value={vision?.latency_ms ? vision.latency_ms.toFixed(0) : "n/a"} unit={vision?.latency_ms ? "ms" : ""} />
              <Stat size="sm" label="Frame size" value={vision?.frame_size?.[0] ? `${vision.frame_size[0]}×${vision.frame_size[1]}` : "n/a"} />
              <Stat size="sm" label="Frames processed" value={vision?.frames ?? 0} />
            </div>
          </Section>

          <Section title="Tracked vehicles" hint="Amber rows have been stationary long enough to count as queued.">
            {!vision?.detections?.length ? <Empty title="Nothing tracked">{running ? "No vehicles are visible in the approach zones right now." : "Start a video source to see tracked vehicles."}</Empty> : (
              <div className="max-h-[300px] overflow-y-auto"><table className="tbl"><thead><tr><th>ID</th><th>Class</th><th>Confidence</th><th>Still for</th><th>Box (x1, y1, x2, y2)</th></tr></thead>
                <tbody>{vision.detections.map((d) => <tr key={d.id}><td className="num text-[16px]">#{d.id}</td><td>{d.cls}</td><td>{(d.conf * 100).toFixed(0)}%</td>
                  <td style={{ color: d.stationary_s >= 1.5 ? "#FFB21F" : undefined }}>{d.stationary_s.toFixed(1)} s</td><td className="text-ink-400">{d.box.join(", ")}</td></tr>)}</tbody></table></div>
            )}
          </Section>
        </div>

        <div className="flex flex-col gap-9 min-w-0">
          <Section title="Source">
            <Seg value={mode} options={[{ value: "cam", label: "Webcam" }, { value: "file", label: "Video file" }]} onChange={setMode} />
            {mode === "cam" ? (
              <div className="mt-3">
                <Row label="Camera" hint="Scanning briefly opens each camera. Stop the stream first if one is in use.">
                  <div className="flex gap-2">
                    <select className="field" value={dev} onChange={(e) => setDev(Number(e.target.value))} disabled={!devices?.length}>
                      {devices?.length ? devices.map((d) => <option key={d.index} value={d.index}>{d.label} ({d.width}×{d.height})</option>) : <option>{devices === null ? "Not scanned yet" : "No cameras found"}</option>}
                    </select>
                    <button className="btn" onClick={scan} disabled={scanning || running}>{scanning ? "Scanning…" : "Scan"}</button>
                  </div>
                  {devices?.length === 0 && <p className="text-[12.5px] text-sig-amber mt-1.5 leading-snug">No camera was found. Check the USB connection and that no other app is using it, or use a video file instead.</p>}
                </Row>
                <Row label="Resolution"><select className="field" value={res} onChange={(e) => setRes(e.target.value)}>{RES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Row>
              </div>
            ) : (
              <div className="mt-3">
                <Row label="Video file" hint="mp4, avi, mov, mkv or webm. Loops until stopped, which makes tests repeatable.">
                  <div className="flex gap-2">
                    <select className="field" value={file} onChange={(e) => setFile(e.target.value)}>{files.length ? files.map((f) => <option key={f}>{f}</option>) : <option value="">No files uploaded</option>}</select>
                    <input ref={upRef} type="file" accept="video/*" hidden onChange={async (e) => { const f = e.target.files?.[0]; if (!f) return; const r = await run(() => api.upload("/camera/upload", f), "Video uploaded."); await loadFiles(); if (r?.file) setFile(r.file); e.target.value = ""; }} />
                    <button className="btn" onClick={() => upRef.current?.click()}>Upload…</button>
                  </div>
                </Row>
              </div>
            )}
            <div className="flex gap-2 mt-4">
              <button className="btn btn-primary" disabled={running || (mode === "file" && !file) || (mode === "cam" && !devices?.length)} onClick={start}>Start</button>
              <button className="btn" disabled={!running} onClick={() => run(() => api.post("/camera/stop"), "Camera stopped.")}>Stop</button>
            </div>
          </Section>

          <Section title="Drive the signals from this camera" hint="When on, the controller uses these measured counts instead of the simulation. If detections stop, it falls back to the fixed timer and says so.">
            <div className="flex items-center gap-3">
              <Toggle checked={useAsInput} label="Use camera as controller input" onChange={(v) => run(() => api.put("/settings", { input_source: v ? "camera" : "simulation" }), v ? "Controller now uses camera counts." : "Controller back on the simulation.")} />
              <span className="text-ink-100">{useAsInput ? "Camera drives the controller" : "Simulation drives the controller"}</span>
            </div>
            {useAsInput && !vision?.data_fresh && <p className="text-sig-amber text-[13px] mt-2">No fresh detections. Signals run on the fixed timer until the camera is delivering results.</p>}
          </Section>

          <Section title="Detector">
            <div className="flex flex-wrap items-center gap-2 mb-2">
              <Tag tone={det?.loaded ? "ok" : "warn"}>{det?.loaded ? "Model loaded" : "Model not loaded"}</Tag>
              {det && <Tag>{det.kind === "pretrained-coco" ? "Pretrained COCO weights" : "Custom weights"}</Tag>}
            </div>
            <p className="text-[12.5px] text-ink-400 break-all">{det?.weights ?? "models/vehicle/yolov8n.pt"}</p>
            {det && !det.weights_exist && <p className="text-sig-amber text-[13px] mt-2 leading-snug">Weights file not found. Run the setup script to download them. Until then the camera shows raw video only and no detections are made.</p>}
            {det?.error && <p className="text-sig-red text-[13px] mt-2 leading-snug">{det.error}</p>}
          </Section>

          <Section title="Per approach (measured)">
            <div className="flex flex-col gap-3">
              {APPROACHES.map((a) => { const d = vision?.demands?.[a]; return (
                <div key={a} className="grid grid-cols-[72px_1fr] items-center gap-3"><span className="text-ink-200">{APPROACH_NAME[a]}</span>
                  <div><Ticks count={d?.count ?? 0} queue={d?.queue ?? 0} /><div className="text-[12px] text-ink-400 mt-0.5">{d?.count ?? 0} in zone, {d?.queue ?? 0} queued</div></div></div>); })}
            </div>
            {vision?.class_counts && Object.keys(vision.class_counts).length > 0 && <p className="text-[12.5px] text-ink-300 mt-3">{Object.entries(vision.class_counts).map(([k, v]) => `${v} ${k}${v > 1 ? "s" : ""}`).join(", ")}</p>}
          </Section>

          <Section title="Approach zones" hint="Polygons in normalised image coordinates (0 to 1). Vehicles are assigned to the approach whose zone contains their centre.">
            <textarea className="field font-mono text-[12px] h-[170px] py-2" spellCheck={false} value={zones} onChange={(e) => setZones(e.target.value)} aria-label="Approach zones JSON" />
            {zoneErr && <p role="alert" className="text-sig-red text-[13px] mt-1">{zoneErr}</p>}
            <div className="flex gap-2 mt-2"><button className="btn btn-primary btn-sm" onClick={applyZones}>Save zones</button></div>
          </Section>
        </div>
      </div>
    </Page>
  );
}
