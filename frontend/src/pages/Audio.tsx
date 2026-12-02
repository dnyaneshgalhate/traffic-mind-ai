import { useEffect, useMemo, useRef, useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../lib/api";
import { useStore } from "../lib/store";
import { Page } from "../components/Shell";
import { Empty, Meter, Row, Section, Seg, Stat, Tag, fmtTime } from "../components/ui";

const MELS = 64, COLS = 260;

function heat(v: number): [number, number, number] {   // graphite -> deep blue -> cyan -> white
  const t = Math.max(0, Math.min(1, v));
  if (t < 0.5) { const k = t / 0.5; return [10 + k * 6, 14 + k * 70, 22 + k * 110]; }
  const k = (t - 0.5) / 0.5; return [16 + k * 220, 84 + k * 160, 132 + k * 110];
}

export default function Audio() {
  const { audio, audioAt, run, toast } = useStore();
  const [mode, setMode] = useState<"mic" | "file">("mic");
  const [mics, setMics] = useState<{ available: boolean; devices: any[]; error: string | null } | null>(null);
  const [dev, setDev] = useState<number | null>(null);
  const [files, setFiles] = useState<string[]>([]);
  const [file, setFile] = useState(""); const [loop, setLoop] = useState(true);
  const [status, setStatus] = useState<any>(null);
  const [hist, setHist] = useState<{ t: number; p: number | null; s: number | null }[]>([]);
  const spec = useRef<HTMLCanvasElement>(null); const wave = useRef<HTMLCanvasElement>(null);
  const cols = useRef<number[][]>([]);
  const up = useRef<HTMLInputElement>(null);
  const live = Date.now() - audioAt < 4000;

  const refresh = () => api.get("/audio/status").then(setStatus).catch(() => {});
  useEffect(() => { api.get("/audio/devices").then((r) => { setMics(r); const d = r.devices.find((x: any) => x.default) ?? r.devices[0]; if (d) setDev(d.index); }).catch(() => {});
    api.get("/audio/uploads").then((f: string[]) => { setFiles(f); if (f.length) setFile(f[0]); }).catch(() => {}); refresh(); const id = setInterval(refresh, 3000); return () => clearInterval(id); }, []);

  useEffect(() => {
    if (!audio) return;
    setHist((h) => [...h.slice(-119), { t: audio.t, p: audio.siren_prob, s: audio.smoothed }]);
    for (const c of audio.mel_new) { cols.current.push(c); }
    if (cols.current.length > COLS) cols.current.splice(0, cols.current.length - COLS);
    const cv = spec.current; if (cv) {
      const ctx = cv.getContext("2d")!; const w = cv.width, h = cv.height; const img = ctx.createImageData(w, h);
      const n = cols.current.length;
      for (let x = 0; x < w; x++) {
        const ci = n - (w - x); const col = ci >= 0 ? cols.current[ci] : null;
        for (let y = 0; y < h; y++) {
          const m = Math.floor(((h - 1 - y) / h) * MELS); const v = col ? col[m] : 0; const [r, g, b] = heat(v);
          const o = (y * w + x) * 4; img.data[o] = r; img.data[o + 1] = g; img.data[o + 2] = b; img.data[o + 3] = 255;
        }
      }
      ctx.putImageData(img, 0, 0);
    }
    const wv = wave.current; if (wv) {
      const ctx = wv.getContext("2d")!; const w = wv.width, h = wv.height; ctx.clearRect(0, 0, w, h);
      ctx.fillStyle = "#0B0F14"; ctx.fillRect(0, 0, w, h);
      ctx.strokeStyle = "#38D0F2"; ctx.lineWidth = 1; ctx.beginPath();
      const mn = audio.wave.min, mx = audio.wave.max; const gain = Math.min(8, 0.9 / Math.max(0.02, ...mx.map(Math.abs), ...mn.map(Math.abs)));
      for (let i = 0; i < mn.length; i++) { const x = (i / mn.length) * w; ctx.moveTo(x, h / 2 - mx[i] * gain * h / 2); ctx.lineTo(x, h / 2 - mn[i] * gain * h / 2); }
      ctx.stroke();
    }
  }, [audio]);

  const cfg = status?.config; const model = status?.model;
  const start = async () => {
    const r = await run(() => api.post("/audio/start", mode === "mic" ? { device: dev } : { file, loop }));
    if (r?.error) toast(r.error, "error"); refresh();
  };
  const threshold = cfg?.threshold ?? 0.8;
  const events = status?.events ?? [];
  const m = model?.metrics;

  return (
    <Page wide>
      <div className="grid lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)] gap-x-10 gap-y-9">
        <div className="flex flex-col gap-9 min-w-0">
          <Section title="Live signal" aside={live ? <Tag tone="ok">{status?.source ?? "listening"}</Tag> : <Tag>Stopped</Tag>}>
            <div className="text-[12px] text-ink-400 mb-1">Waveform, last window ({cfg?.window_s ?? 2} s)</div>
            <canvas ref={wave} width={720} height={110} className="w-full h-[110px] border border-ink-700" aria-label="Waveform" />
            <div className="text-[12px] text-ink-400 mt-4 mb-1">Spectrogram (log-Mel, 50 Hz to 8 kHz), newest on the right</div>
            <canvas ref={spec} width={COLS} height={128} className="w-full h-[190px] border border-ink-700" style={{ imageRendering: "pixelated" }} aria-label="Spectrogram" />
            {!live && !status?.error && <p className="text-ink-400 text-[13px] mt-2">Nothing is being analysed. Start the microphone or a WAV file.</p>}
            {status?.error && <p role="alert" className="text-sig-red text-[13px] mt-2 leading-snug">{status.error}</p>}
          </Section>

          <Section title="MFCC" hint="Mean of the first 13 coefficients over the last half second, as fed to the feature extractor.">
            <div className="flex items-end gap-1.5 h-[90px]">
              {(audio?.mfcc ?? Array(13).fill(0)).map((v, i) => { const mx = 80; const hh = Math.min(1, Math.abs(v) / mx) * 44;
                return <div key={i} className="flex-1 relative h-full"><div className="absolute left-0 right-0" style={{ bottom: 45, height: v >= 0 ? hh : 0, background: "#38D0F2" }} /><div className="absolute left-0 right-0" style={{ top: 45, height: v < 0 ? hh : 0, background: "#7B5CFF" }} /><div className="absolute left-0 right-0 top-[45px] h-px bg-ink-600" />
                  <span className="absolute -bottom-4 left-0 right-0 text-center text-[10px] text-ink-500">{i + 1}</span></div>; })}
            </div>
            <div className="h-4" />
          </Section>

          <Section title="Siren probability over time" hint="Raw window probability and the smoothed value that is compared with the threshold.">
            {!audio?.model_loaded ? <Empty title="No probability to show">A siren model is not loaded, so the system does not report siren or road-noise probabilities. See the model panel for the training steps.</Empty> : (
              <div className="h-[200px]"><ResponsiveContainer>
                <LineChart data={hist} margin={{ top: 6, right: 8, bottom: 0, left: -18 }}>
                  <CartesianGrid stroke="#1B222C" vertical={false} /><XAxis dataKey="t" tickFormatter={(v) => `${Math.round(v)}s`} stroke="#445063" fontSize={11} /><YAxis domain={[0, 1]} stroke="#445063" fontSize={11} />
                  <Tooltip contentStyle={{ background: "#0E1217", border: "1px solid #2E3845" }} formatter={(v: any) => (typeof v === "number" ? v.toFixed(2) : v)} labelFormatter={(v) => `${Number(v).toFixed(1)} s`} />
                  <ReferenceLine y={threshold} stroke="#FFB21F" strokeDasharray="4 4" />
                  <Line type="monotone" dataKey="p" name="Window" stroke="#445063" dot={false} isAnimationActive={false} strokeWidth={1.5} />
                  <Line type="monotone" dataKey="s" name="Smoothed" stroke="#38D0F2" dot={false} isAnimationActive={false} strokeWidth={2.2} />
                </LineChart></ResponsiveContainer></div>
            )}
          </Section>
        </div>

        <div className="flex flex-col gap-9 min-w-0">
          <Section title="Source">
            <Seg value={mode} options={[{ value: "mic", label: "Microphone" }, { value: "file", label: "WAV file" }]} onChange={setMode} />
            <div className="mt-3">
              {mode === "mic" ? (
                <Row label="Microphone" error={mics && !mics.available ? undefined : undefined}>
                  <select className="field" value={dev ?? ""} onChange={(e) => setDev(Number(e.target.value))} disabled={!mics?.devices.length}>
                    {mics?.devices.length ? mics.devices.map((d) => <option key={d.index} value={d.index}>{d.name}{d.default ? " (default)" : ""}</option>) : <option>No microphone found</option>}
                  </select>
                  {mics && !mics.devices.length && <p className="text-sig-amber text-[12.5px] mt-1.5 leading-snug">{mics.error ?? "No input devices."} Use a WAV file to test the detector without a microphone.</p>}
                </Row>
              ) : (
                <>
                  <Row label="WAV file" hint="Siren and road-noise clips from the dataset work well.">
                    <div className="flex gap-2"><select className="field" value={file} onChange={(e) => setFile(e.target.value)}>{files.length ? files.map((f) => <option key={f}>{f}</option>) : <option value="">No files uploaded</option>}</select>
                      <input ref={up} type="file" accept=".wav,audio/wav" hidden onChange={async (e) => { const f = e.target.files?.[0]; if (!f) return; const r = await run(() => api.upload("/audio/upload", f), "WAV uploaded."); const l = await api.get("/audio/uploads"); setFiles(l); if (r?.file) setFile(r.file); e.target.value = ""; }} />
                      <button className="btn" onClick={() => up.current?.click()}>Upload…</button></div>
                  </Row>
                  <Row label="Loop"><label className="flex items-center gap-2"><input type="checkbox" checked={loop} onChange={(e) => setLoop(e.target.checked)} /> Repeat until stopped</label></Row>
                </>
              )}
            </div>
            <div className="flex gap-2 mt-4">
              <button className="btn btn-primary" disabled={live || (mode === "file" && !file) || (mode === "mic" && dev === null)} onClick={start}>Start</button>
              <button className="btn" disabled={!live && !status?.running} onClick={() => run(() => api.post("/audio/stop"), "Audio stopped.").then(refresh)}>Stop</button>
            </div>
          </Section>

          <Section title="Siren decision" accent={audio?.cooldown ? "#FFB21F" : undefined} hint="A siren is confirmed only after several consecutive windows stay above the threshold, so one noisy window never triggers an emergency.">
            {!audio?.model_loaded ? <p className="text-sig-amber leading-snug">No siren model is loaded. The decision stays idle and no emergency can be raised from audio.</p> : (
              <div className="flex flex-col gap-4">
                <div><div className="flex justify-between text-[13px] mb-1"><span>Siren</span><span className="num text-[18px] text-ink-100">{audio.siren_prob !== null ? (audio.siren_prob * 100).toFixed(0) : "–"}%</span></div><Meter value={audio.siren_prob ?? 0} color="#FF4B4B" marker={threshold} /></div>
                <div><div className="flex justify-between text-[13px] mb-1"><span>Road noise</span><span className="num text-[18px] text-ink-100">{audio.noise_prob !== null ? (audio.noise_prob * 100).toFixed(0) : "–"}%</span></div><Meter value={audio.noise_prob ?? 0} color="#445063" /></div>
                <div><div className="flex justify-between text-[13px] mb-1"><span>Smoothed (threshold {(threshold * 100).toFixed(0)}%)</span><span className="num text-[18px] text-ink-100">{audio.smoothed !== null ? (audio.smoothed * 100).toFixed(0) : "–"}%</span></div><Meter value={audio.smoothed ?? 0} color="#38D0F2" marker={threshold} /></div>
                <div><div className="text-[13px] mb-1.5">Confirmation: {audio.streak} of {audio.need} windows</div><div className="flex gap-1.5">{Array.from({ length: audio.need }).map((_, i) => <span key={i} className="h-[10px] flex-1" style={{ background: i < audio.streak ? "#FFB21F" : "#222A35" }} />)}</div></div>
                <div className="flex gap-2">{audio.cooldown && <Tag tone="warn">Cooldown active</Tag>}{audio.confirmed && <Tag tone="bad">Siren confirmed</Tag>}</div>
                <Stat size="sm" label="Time per window" value={audio.inference_ms ?? "n/a"} unit={audio.inference_ms ? "ms" : ""} />
              </div>
            )}
          </Section>

          <Section title="Siren model" aside={<button className="btn btn-sm" onClick={() => run(() => api.post("/audio/reload-model"), "Model list refreshed.").then(refresh)}>Reload</button>}>
            {model?.loaded ? (
              <div>
                <div className="flex gap-2 mb-3"><Tag tone="ok">{model.kind === "cnn" ? "CNN on log-Mel loaded" : "Feature baseline loaded"}</Tag><Tag>Trained here</Tag></div>
                {m ? <div className="grid grid-cols-3 gap-4">
                  <Stat size="sm" label="Accuracy" value={(m.accuracy * 100).toFixed(1)} unit="%" /><Stat size="sm" label="Recall" value={(m.recall * 100).toFixed(1)} unit="%" /><Stat size="sm" label="Precision" value={(m.precision * 100).toFixed(1)} unit="%" />
                  <Stat size="sm" label="F1" value={m.f1.toFixed(3)} /><Stat size="sm" label="False positives" value={m.false_positive_rate !== null ? (m.false_positive_rate * 100).toFixed(1) : "n/a"} unit="%" /><Stat size="sm" label="ROC-AUC" value={m.roc_auc !== null ? m.roc_auc.toFixed(3) : "n/a"} />
                </div> : <p className="text-ink-400 text-[13px]">No metrics file next to the model.</p>}
                <p className="text-[12px] text-ink-400 mt-3 break-all">{model.path}</p>
              </div>
            ) : (
              <div>
                <Tag tone="warn">No model loaded</Tag>
                <p className="text-ink-300 mt-3 leading-relaxed text-[13.5px]">{model?.message}</p>
                <ol className="mt-3 text-[13px] text-ink-200 leading-relaxed list-decimal pl-5">
                  <li>Download the dataset (about 2.3 GB, CC0): <code className="text-tele">python -m training.siren_setup_dataset</code></li>
                  <li>Check it: <code className="text-tele">python -m training.siren_validate_dataset</code></li>
                  <li>Train the CNN: <code className="text-tele">python -m training.siren_train_cnn</code></li>
                  <li>Press Reload here.</li>
                </ol>
              </div>
            )}
          </Section>

          <Section title="Confirmed sirens" hint="Each confirmation raises an emergency event that waits for an approach to be chosen.">
            {events.length === 0 ? <Empty title="None yet">Confirmed sirens from the microphone or WAV file are listed here.</Empty> : (
              <table className="tbl"><thead><tr><th>When</th><th>Smoothed confidence</th></tr></thead><tbody>{events.map((e: any, i: number) => <tr key={i}><td>{fmtTime(e.wall)}</td><td className="num text-[16px]">{(e.confidence * 100).toFixed(0)}%</td></tr>)}</tbody></table>
            )}
          </Section>
        </div>
      </div>
    </Page>
  );
}
