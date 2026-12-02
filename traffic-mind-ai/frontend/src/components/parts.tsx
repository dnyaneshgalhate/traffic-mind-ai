import { useMemo } from "react";
import type { Approach, Sample } from "../lib/types";
import { LAMP_HEX } from "./ui";

/** one tick per vehicle: amber = queued (stationary), cyan = moving */
export function Ticks({ count, queue, max = 26 }: { count: number; queue: number; max?: number }) {
  const shown = Math.min(count, max);
  return (
    <div className="flex items-end gap-[3px] h-[18px]" aria-label={`${count} vehicles, ${queue} queued`}>
      {Array.from({ length: Math.max(max, shown) }).map((_, i) => (
        <span key={i} className="block w-[5px] transition-colors duration-150"
          style={{ height: i < shown ? 16 : 6, background: i < Math.min(queue, shown) ? "#FFB21F" : i < shown ? "#38D0F2" : "#1C232D" }} />
      ))}
      {count > max && <span className="num text-[13px] text-ink-300 ml-1 leading-none">+{count - max}</span>}
    </div>
  );
}

/** two-row signal timing ribbon (like an engineer's split chart): NS row and EW row coloured by actual lamp state */
export function Ribbon({ samples, n = 120 }: { samples: Sample[]; n?: number }) {
  const rows = useMemo(() => samples.slice(-n), [samples, n]);
  const pad = Math.max(0, n - rows.length);
  const cell = (s: string | null, i: number, idx: number) => (
    <span key={i} className="flex-1 h-full" style={{ background: s ? LAMP_HEX[s as "R" | "A" | "G"] : "#161C24", opacity: s ? (s === "R" ? 0.55 : 1) : 1, marginRight: 1 }} />
  );
  return (
    <div role="img" aria-label="Recent signal timing" className="flex flex-col gap-[3px]">
      {[["N / S", 0], ["E / W", 2]].map(([label, idx]) => (
        <div key={label as string} className="flex items-center gap-3">
          <span className="num text-[14px] text-ink-300 w-10 shrink-0">{label}</span>
          <div className="flex-1 flex h-[12px]">
            {Array.from({ length: pad }).map((_, i) => cell(null, i, idx as number))}
            {rows.map((r, i) => cell(r.signals[idx as number], pad + i, idx as number))}
          </div>
        </div>
      ))}
      <div className="flex justify-between pl-[52px] text-[11px] text-ink-500"><span>{Math.min(n, rows.length)} s ago</span><span>now</span></div>
    </div>
  );
}

export const Approaches: Approach[] = ["N", "S", "E", "W"];
