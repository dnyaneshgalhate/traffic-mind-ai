import { useStore } from "../lib/store";
import { Ribbon } from "../components/parts";
import { Plate } from "../components/ui";

export default function Live() {
  const { state, samples } = useStore();
  if (!state) return null;
  const e = state.engine;
  return (
    <div className="absolute inset-0 p-4 flex flex-col justify-between">
      <Plate className="pointer-events-auto self-start px-5 py-3 max-w-[420px]">
        <div className="text-ink-100 text-[14px]">Drag to orbit, scroll to zoom.</div>
        <div className="text-[12.5px] text-ink-400 mt-0.5 leading-snug">
          {state.modes.input_source === "camera"
            ? "Vehicles shown are a visual stand-in for the counts measured by the camera."
            : "Vehicles come from the deterministic simulation. Traffic keeps left."}
        </div>
      </Plate>
      <Plate className="pointer-events-auto p-5 w-full lg:w-[min(760px,100%)]">
        <div className="flex items-baseline justify-between mb-3">
          <div className="h-display text-[18px]">Signal timing, last two minutes</div>
          <div className="text-[12px] text-ink-400">Phase {e.phase} · {e.stage.toLowerCase().replace(/_/g, " ")}</div>
        </div>
        <Ribbon samples={samples} />
      </Plate>
    </div>
  );
}
