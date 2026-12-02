import { useMemo } from "react";
import { api } from "../lib/api";
import { useStore } from "../lib/store";
import { APPROACHES, APPROACH_NAME, STAGE_LABEL, isPriorityStage, type Lamp } from "../lib/types";
import { Ticks } from "../components/parts";
import { LAMP_HEX, LampHead, PhaseRing, Plate, Seg, Tag } from "../components/ui";

const stageColor = (stage: string): string =>
  stage === "GREEN" || stage === "PRIORITY_GREEN" ? "#2EE07F" : stage === "YELLOW" || stage.endsWith("YELLOW") || stage === "PRIORITY_CLEAR" ? "#FFB21F" : stage === "ESTOP" ? "#FF4B4B" : "#FF4B4B";

export default function Ops() {
  const { state, events, run } = useStore();
  const eng = state?.engine;
  const decisions = useMemo(() => events.filter((e) => e.type === "decision").slice(0, 5), [events]);
  if (!eng || !state) return null;
  const dur = eng.stage_remaining !== null && eng.stage_remaining !== undefined ? eng.stage_elapsed + eng.stage_remaining : null;
  const frac = dur ? eng.stage_elapsed / dur : null;
  const green = eng.phase === "NS" ? "North and south" : "East and west";
  const priority = isPriorityStage(eng.stage);
  const bigLabel = eng.stage === "GREEN" ? `${green} green` : STAGE_LABEL[eng.stage] ?? eng.stage;
  const demo = state.demo;
  return (
    <div className="absolute inset-0 p-4 overflow-y-auto lg:overflow-visible flex flex-col gap-3 lg:block">
      {/* left: phase readout */}
      <Plate className="pointer-events-auto lg:absolute lg:left-4 lg:top-4 w-full lg:w-[300px] p-5" accent={stageColor(eng.stage)}>
        <div className="flex justify-center">
          <PhaseRing size={210} fraction={frac} color={stageColor(eng.stage)}>
            <div>
              <div className="num text-[64px] leading-none text-ink-100">{eng.stage_remaining === null || eng.stage_remaining === undefined ? "hold" : Math.ceil(eng.stage_remaining)}</div>
              <div className="text-[12px] text-ink-400 mt-1">{eng.stage_remaining === null || eng.stage_remaining === undefined ? "until demand changes" : "seconds left"}</div>
            </div>
          </PhaseRing>
        </div>
        <div className="mt-4 text-center">
          <div className="h-display text-[24px] leading-tight">{bigLabel}</div>
          <div className="text-[13px] text-ink-400 mt-1">
            {eng.estop ? "All approaches red, latched" : priority ? "Emergency priority sequence" : eng.next_phase ? `Next: ${eng.next_phase === "NS" ? "north and south" : "east and west"}` : "Choosing next phase by demand"}
          </div>
        </div>
        <div className="mt-4 grid grid-cols-4 gap-2">
          {APPROACHES.map((a) => (
            <div key={a} className="flex flex-col items-center gap-1.5"><LampHead lamp={eng.signals[a] as Lamp} size={11} /><span className="num text-[15px] text-ink-300">{a}</span></div>
          ))}
        </div>
        <div className="mt-4 flex flex-wrap gap-1.5 justify-center">
          <Tag tone={eng.controller === "adaptive" ? "info" : "warn"}>{eng.controller === "adaptive" ? "Adaptive control" : "Fixed timer"}</Tag>
          {eng.mode === "MANUAL" && <Tag tone="warn">Manual override</Tag>}
          {!eng.data_ok && <Tag tone="warn">No demand data: fixed timer</Tag>}
        </div>
      </Plate>

      {/* right: approach demand */}
      <Plate className="pointer-events-auto lg:absolute lg:right-4 lg:top-4 w-full lg:w-[360px] p-5">
        <div className="h-display text-[18px] mb-3">Approach demand</div>
        <div className="flex flex-col gap-3.5">
          {APPROACHES.map((a) => {
            const d = eng.demands[a]; const l = eng.signals[a] as Lamp;
            return (
              <div key={a} className="grid grid-cols-[28px_1fr_auto] items-center gap-3">
                <span className="num text-[26px] leading-none" style={{ color: LAMP_HEX[l] }}>{a}</span>
                <div>
                  <Ticks count={d.count} queue={d.queue} />
                  <div className="text-[12px] text-ink-400 mt-1">{APPROACH_NAME[a]} · {d.count} vehicles, {d.queue} queued{d.max_wait > 0 ? `, longest wait ${d.max_wait.toFixed(0)} s` : ""}</div>
                </div>
                <div className="text-right"><div className="num text-[24px] leading-none text-ink-100">{eng.scores[a]}</div><div className="text-[11px] text-ink-500">score</div></div>
              </div>
            );
          })}
        </div>
        <p className="text-[12px] text-ink-400 mt-3.5 leading-snug">Score = vehicles × count weight + queued × queue weight + longest wait × wait weight. The controller serves the higher-scoring axis.</p>
      </Plate>

      {/* bottom-left: decisions */}
      <Plate className="pointer-events-auto lg:absolute lg:left-4 lg:bottom-4 w-full lg:w-[min(560px,calc(100%-740px))] p-5">
        <div className="flex items-baseline justify-between mb-2"><div className="h-display text-[18px]">Why the signals are doing this</div></div>
        <p className="text-ink-100 text-[15px] leading-snug">{eng.explanation}</p>
        {decisions.length > 1 && (
          <ul className="mt-3 pt-3 border-t border-ink-700 flex flex-col gap-1.5 max-h-[110px] overflow-y-auto">
            {decisions.slice(1).map((d, i) => <li key={i} className="text-[12.5px] text-ink-400 leading-snug"><span className="num text-ink-300 mr-2">{(d.t ?? 0).toFixed(0)}s</span>{d.message}</li>)}
          </ul>
        )}
      </Plate>

      {/* bottom-right: demo */}
      <Plate className="pointer-events-auto lg:absolute lg:right-4 lg:bottom-4 w-full lg:w-[360px] p-5" accent={demo.running ? "#FFB21F" : undefined}>
        <div className="h-display text-[18px] mb-1">Guided demo</div>
        {demo.running ? (
          <>
            <div className="flex gap-1 my-2">{Array.from({ length: demo.total }).map((_, i) => <span key={i} className="h-[4px] flex-1" style={{ background: i < demo.step ? "#38D0F2" : "#222A35" }} />)}</div>
            <p className="text-ink-100 text-[14px] leading-snug min-h-[60px]"><Tag tone="warn">Simulated</Tag> <span className="ml-1">{demo.caption}</span></p>
            <button className="btn btn-sm mt-2" onClick={() => run(() => api.post("/demo/stop"))}>Stop demo</button>
          </>
        ) : (
          <>
            <p className="text-ink-300 text-[13px] leading-snug mb-3">Runs about two minutes: normal traffic, congestion, adaptive timing, a simulated siren, the safe emergency transition, priority green and recovery. Every step is labelled simulated.</p>
            <div className="flex items-center gap-2">
              <button className="btn btn-primary" disabled={eng.estop} onClick={() => run(() => api.post("/demo/start"), "Demo started.")}>Start demo</button>
              {demo.caption && <span className="text-[12px] text-ink-400">{demo.caption}</span>}
            </div>
          </>
        )}
      </Plate>
    </div>
  );
}
