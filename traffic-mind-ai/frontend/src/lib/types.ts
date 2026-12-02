export type Approach = "N" | "S" | "E" | "W";
export const APPROACHES: Approach[] = ["N", "S", "E", "W"];
export const APPROACH_NAME: Record<Approach, string> = { N: "North", S: "South", E: "East", W: "West" };
export type Lamp = "R" | "A" | "G";

export interface Demand { count: number; queue: number; max_wait: number; source: string }
export interface EmergencyEvent {
  id: number; origin: string; confidence: number | null; detected_at: number; approach: string | null;
  direction_basis: string | null; status: string; timeline: Record<string, number>; response_time_s: number | null; note: string;
}
export interface Engine {
  t: number; signals: Record<Approach, Lamp>; signal_string: string; sig_seq: number; stage: string; phase: string;
  next_phase: string | null; stage_elapsed: number; stage_remaining: number | null;
  min_green_remaining: number | null; max_green_remaining: number | null; mode: string; manual_target: string | null;
  controller: string; explanation: string; origin: string; demands: Record<Approach, Demand>;
  scores: Record<Approach, number>; since_green: Record<Approach, number>; emergency: EmergencyEvent | null;
  estop: boolean; data_ok: boolean;
}
export interface SimVehicle { id: number; a: Approach; p: number; e: boolean }
export interface HardwareStatus {
  kind: string; connected: boolean; configured?: boolean; error: string | null; fw_version?: string | null;
  device_mode?: string | null; physical_state: string | null; commanded_state?: string | null; in_sync: boolean;
  queue_depth?: number; last_rx_age_s?: number | null; last_ack_age_s?: number | null; last_nak?: { cmd: string; reason: string } | null;
  stats?: Record<string, number>; rtt_ms?: number | null; port?: string | null;
}
export interface StateMsg {
  type: "state"; ts: number; engine: Engine;
  sim: { scenario: string; speed: number; requested_speed: number; paused: boolean; t: number; vehicles: SimVehicle[]; summary: any };
  hardware: HardwareStatus; virtual: { state: string; seq: number };
  modes: { output_mode: "virtual" | "arduino" | "both"; input_source: "simulation" | "camera"; controller: string; emergency_policy: string };
  input: { source: string; ok: boolean; label: string; error?: string | null };
  demo: { running: boolean; step: number; total: number; caption: string };
  tick: { hz: number; max_lag_ms: number; last_lag_ms: number };
}
export interface EventItem {
  id?: number; ts: number; t: number | null; type: string; severity: string; origin: string; message: string; data?: any;
}
export interface Sample {
  ts: number; t: number; queue: Record<Approach, number>; count: Record<Approach, number>;
  score: Record<Approach, number>; stage: string; phase: string; signals: string;
}
export interface AudioResult {
  t: number; rms: number; wave: { min: number[]; max: number[] }; mel_new: number[][]; mfcc: number[];
  siren_prob: number | null; noise_prob: number | null; smoothed: number | null; streak: number; need: number;
  cooldown: boolean; confirmed: boolean; model_loaded: boolean; inference_ms: number | null;
}
export interface VisionStats {
  running: boolean; source: string | null; error: string | null; fps: number; frames: number; latency_ms: number | null;
  frame_size: number[]; detector: { loaded: boolean; weights: string; weights_exist: boolean; kind: string; error: string | null };
  class_counts: Record<string, number>; detections: { id: number; cls: string; conf: number; box: number[]; stationary_s: number }[];
  demands: Record<Approach, Demand>; data_fresh: boolean;
}
export const STAGE_LABEL: Record<string, string> = {
  GREEN: "Green", YELLOW: "Amber", ALL_RED: "All red", PRIORITY_CLEAR: "Clearing for priority",
  PRIORITY_ALLRED: "All red before priority", PRIORITY_GREEN: "Priority green", RECOVERY_YELLOW: "Priority ending: amber",
  RECOVERY_ALLRED: "Priority ending: all red", ESTOP: "Emergency stop",
};
export const isPriorityStage = (s: string) => s.startsWith("PRIORITY") || s.startsWith("RECOVERY");
// categorical series colours: deliberately NOT red/amber/green so they never read as signal states
export const APP_COLOR: Record<Approach, string> = { N: "#38D0F2", S: "#A78BFA", E: "#F472B6", W: "#C0CAD6" };
