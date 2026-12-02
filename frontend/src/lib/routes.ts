export interface RouteDef { path: string; label: string; group: string; blurb: string }
export const ROUTES: RouteDef[] = [
  { path: "/", label: "Operations center", group: "Operate", blurb: "Live intersection, signal timing and decisions at a glance." },
  { path: "/live", label: "Live intersection", group: "Operate", blurb: "Orbit the 3D intersection with per-approach demand." },
  { path: "/control", label: "Signal control", group: "Operate", blurb: "Controller mode, manual override and timing limits." },
  { path: "/emergency", label: "Emergency center", group: "Operate", blurb: "Siren events, priority sequence and response history." },
  { path: "/camera", label: "Real camera", group: "Sense", blurb: "Webcam or video file with vehicle detection and tracking." },
  { path: "/audio", label: "Audio intelligence", group: "Sense", blurb: "Microphone or WAV file with siren classification." },
  { path: "/analytics", label: "Analytics", group: "Analyze", blurb: "Queues, green-time share and event statistics." },
  { path: "/sim", label: "Simulation lab", group: "Analyze", blurb: "Scenarios, speed and input and output routing." },
  { path: "/compare", label: "Fixed vs adaptive", group: "Analyze", blurb: "Repeatable head-to-head experiments." },
  { path: "/events", label: "Event log", group: "Analyze", blurb: "Everything the system decided, detected or refused." },
  { path: "/health", label: "System health", group: "System", blurb: "Backend loop, devices, models and storage." },
  { path: "/hardware", label: "Hardware setup", group: "System", blurb: "Arduino port, wiring, protocol and serial diagnostics." },
  { path: "/settings", label: "Settings", group: "System", blurb: "Timing, detection and siren parameters." },
  { path: "/about", label: "Project information", group: "System", blurb: "Architecture, models and safety limits." },
];
export const routeFor = (p: string) => ROUTES.find((r) => r.path === p) ?? ROUTES[0];
