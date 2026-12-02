import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Edges, Html, OrbitControls } from "@react-three/drei";
import { Bloom, EffectComposer, Vignette } from "@react-three/postprocessing";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import type { Approach, Demand, Lamp, SimVehicle, StateMsg } from "../lib/types";
import { APPROACHES } from "../lib/types";

/* ---- geometry (metres-ish). Traffic keeps LEFT, as in India. ---- */
export const L = 46;      // arm length
export const STOP = 5.5;  // stop line distance from centre
export const HALF = 4;    // half road width
export const OFF = 2;     // lane centre offset

const LAMP_COLOR: Record<Lamp, string> = { R: "#FF3B3B", A: "#FFB21F", G: "#2EE07F" };

interface Pose { x: number; z: number; rot: number }
/** d = distance from centre along the approach axis (positive towards where the vehicle came from). */
export function lanePose(a: Approach, d: number): Pose {
  switch (a) {
    case "N": return { x: OFF, z: -d, rot: 0 };
    case "S": return { x: -OFF, z: d, rot: Math.PI };
    case "E": return { x: d, z: OFF, rot: -Math.PI / 2 };
    default: return { x: -d, z: -OFF, rot: Math.PI / 2 };
  }
}
/** simulation lane progress p (0 spawn, 0.5 stop line, 1 far side) -> distance coordinate */
export function dOf(p: number): number {
  if (p <= 0.5) return L - (L - STOP) * (p / 0.5);
  return STOP - (STOP + L) * ((p - 0.5) / 0.5);
}

/** Visual stand-in for measured camera counts (no simulation vehicles exist in camera mode). */
export function synthVehicles(demands: Record<Approach, Demand>): SimVehicle[] {
  const out: SimVehicle[] = [];
  APPROACHES.forEach((a, ai) => {
    const { count, queue } = demands[a];
    const q = Math.min(queue, count);
    for (let i = 0; i < count; i++) {
      const d = i < q ? STOP + i * 2.7 : STOP + q * 2.7 + 6 + (i - q) * 7;
      out.push({ id: 100000 + ai * 1000 + i, a, p: 0.5 * (L - Math.min(d, L - 1)) / (L - STOP), e: false });
    }
  });
  return out;
}

/* ---- camera poses per route ---- */
const POSES: Record<string, { p: [number, number, number]; t: [number, number, number] }> = {
  "/": { p: [34, 36, 44], t: [0, 0, 0] },
  "/live": { p: [0, 62, 18], t: [0, 0, 0] },
  "/control": { p: [-26, 13, 24], t: [0, 1, 0] },
  "/emergency": { p: [20, 8, -26], t: [0, 1, 0] },
  "/camera": { p: [2, 30, -44], t: [0, 0, -4] },
  "/audio": { p: [-38, 9, 6], t: [0, 2, 0] },
  "/analytics": { p: [44, 46, 44], t: [0, 0, 0] },
  "/sim": { p: [0, 80, 1], t: [0, 0, 0] },
  "/compare": { p: [-40, 36, -30], t: [0, 0, 0] },
  "/events": { p: [30, 6, 30], t: [0, 2, 0] },
  "/health": { p: [-12, 40, 36], t: [0, 0, 0] },
  "/hardware": { p: [10, 14, 22], t: [0, 1, 0] },
  "/settings": { p: [36, 18, -20], t: [0, 0, 0] },
  "/about": { p: [0, 28, 52], t: [0, 0, 0] },
};
const poseFor = (route: string) => POSES[route] ?? POSES["/"];

function CameraRig({ route }: { route: string }) {
  const { camera } = useThree();
  const controls = useRef<any>(null);
  const [settled, setSettled] = useState(true);
  const look = useRef(new THREE.Vector3(0, 0, 0));
  const isLive = route === "/live";
  useEffect(() => {
    setSettled(false);
    const id = window.setTimeout(() => setSettled(true), 1500);
    return () => window.clearTimeout(id);
  }, [route]);
  useFrame((st, dt) => {
    const handOver = isLive && settled;
    if (handOver) return;
    const pose = poseFor(route);
    const sway = isLive ? 0 : 1;
    const k = 1 - Math.exp(-2.4 * Math.min(dt, 0.1));
    const tt = st.clock.elapsedTime;
    const tx = pose.p[0] + Math.sin(tt * 0.12) * 1.6 * sway;
    const ty = pose.p[1] + Math.sin(tt * 0.09) * 0.7 * sway;
    const tz = pose.p[2] + Math.cos(tt * 0.1) * 1.6 * sway;
    camera.position.lerp(new THREE.Vector3(tx, ty, tz), k);
    look.current.lerp(new THREE.Vector3(...pose.t), k);
    camera.lookAt(look.current);
    if (controls.current) { controls.current.target.copy(look.current); }
  });
  return <OrbitControls ref={controls} makeDefault enabled={isLive && settled} enablePan={false} minDistance={14} maxDistance={110}
    maxPolarAngle={Math.PI / 2.05} dampingFactor={0.08} />;
}

/* ---- static world ---- */
function Roads() {
  const dashes = useMemo(() => {
    const out: [number, number][] = [];
    for (let d = STOP + 4; d < L - 2; d += 5) out.push([d, 2.4]);
    return out;
  }, []);
  const zebra = useMemo(() => {
    const out: number[] = [];
    for (let x = -HALF + 0.7; x <= HALF - 0.6; x += 1.05) out.push(x);
    return out;
  }, []);
  return (
    <group>
      <mesh rotation-x={-Math.PI / 2} position-y={-0.03}><planeGeometry args={[400, 400]} /><meshStandardMaterial color="#0A0E13" roughness={1} /></mesh>
      <gridHelper args={[400, 100, "#101820", "#0E141B"]} position-y={-0.02} />
      <mesh rotation-x={-Math.PI / 2} position-y={0}><planeGeometry args={[HALF * 2, L * 2]} /><meshStandardMaterial color="#151B23" roughness={0.9} /></mesh>
      <mesh rotation-x={-Math.PI / 2} position-y={0.001}><planeGeometry args={[L * 2, HALF * 2]} /><meshStandardMaterial color="#151B23" roughness={0.9} /></mesh>
      {/* kerb lines */}
      {[-HALF, HALF].map((o) => (
        <group key={o}>
          <mesh position={[o, 0.02, 0]}><boxGeometry args={[0.12, 0.04, L * 2]} /><meshStandardMaterial color="#3A4757" /></mesh>
          <mesh position={[0, 0.02, o]}><boxGeometry args={[L * 2, 0.04, 0.12]} /><meshStandardMaterial color="#3A4757" /></mesh>
        </group>
      ))}
      {/* centre dashes */}
      {APPROACHES.map((a) => dashes.map(([d, len], i) => {
        const ns = a === "N" || a === "S"; const sgn = a === "N" || a === "W" ? -1 : 1;
        return <mesh key={a + i} position={ns ? [0, 0.012, sgn * d] : [sgn * d, 0.012, 0]}>
          <boxGeometry args={ns ? [0.14, 0.01, len] : [len, 0.01, 0.14]} /><meshStandardMaterial color="#8A97A8" /></mesh>;
      }))}
      {/* stop lines + zebra */}
      {APPROACHES.map((a) => {
        const ns = a === "N" || a === "S"; const sgn = a === "N" || a === "W" ? -1 : 1;
        return (
          <group key={a}>
            {zebra.map((x) => <mesh key={x} position={ns ? [x, 0.012, sgn * (STOP - 2.4)] : [sgn * (STOP - 2.4), 0.012, x]}>
              <boxGeometry args={ns ? [0.5, 0.01, 2] : [2, 0.01, 0.5]} /><meshStandardMaterial color="#B8C2CF" /></mesh>)}
          </group>
        );
      })}
    </group>
  );
}

function hash(n: number) { const s = Math.sin(n * 127.1 + 311.7) * 43758.5453; return s - Math.floor(s); }

function City() {
  const blocks = useMemo(() => {
    const out: { x: number; z: number; w: number; d: number; h: number }[] = [];
    let n = 1;
    for (const sx of [-1, 1]) for (const sz of [-1, 1]) {
      for (let i = 0; i < 3; i++) for (let j = 0; j < 4; j++) {
        const w = 7 + hash(n++) * 5, d = 7 + hash(n++) * 5;
        // near edge sits a fixed gap from the kerb so no block ever overlaps a road
        const x = sx * (HALF + 4 + w / 2 + i * 15);
        const z = sz * (HALF + 4 + d / 2 + j * 15);
        n += 2;
        out.push({ x, z, w, d, h: 2.5 + hash(n++) * 8 * (1 - (i + j) * 0.1) });
      }
    }
    return out;
  }, []);
  return (
    <group>
      {blocks.map((b, i) => (
        <mesh key={i} position={[b.x, b.h / 2, b.z]}>
          <boxGeometry args={[b.w, b.h, b.d]} />
          <meshStandardMaterial color="#10151C" roughness={0.95} />
          <Edges threshold={20} color="#15303B" />
        </mesh>
      ))}
    </group>
  );
}

/* ---- signals ---- */
const HEAD_POS: Record<Approach, [number, number, number]> = {
  N: [HALF + 0.9, 0, -(STOP + 0.4)], S: [-(HALF + 0.9), 0, STOP + 0.4],
  E: [STOP + 0.4, 0, HALF + 0.9], W: [-(STOP + 0.4), 0, -(HALF + 0.9)],
};

function SignalHead({ a, lamp }: { a: Approach; lamp: Lamp }) {
  const [x, , z] = HEAD_POS[a];
  const lamps: Lamp[] = ["R", "A", "G"];
  return (
    <group position={[x, 0, z]} rotation-y={a === "E" || a === "W" ? Math.PI / 2 : 0}>
      <mesh position={[0, 1.6, 0]}><cylinderGeometry args={[0.06, 0.08, 3.2, 8]} /><meshStandardMaterial color="#2A3340" metalness={0.6} roughness={0.5} /></mesh>
      <mesh position={[0, 3.4, 0]}><boxGeometry args={[0.55, 1.65, 0.3]} /><meshStandardMaterial color="#0B0E12" roughness={0.6} /></mesh>
      {lamps.map((l, i) => {
        const on = l === lamp;
        const y = 3.4 + (1 - i) * 0.5;
        return (
          <mesh key={l} position={[0, y, 0]}>
            <sphereGeometry args={[0.19, 16, 12]} />
            <meshStandardMaterial color={on ? LAMP_COLOR[l] : "#1a1d22"} emissive={LAMP_COLOR[l]} emissiveIntensity={on ? 3.2 : 0.02} toneMapped={false} />
          </mesh>
        );
      })}
      <pointLight position={[0, 3.4 + (1 - lamps.indexOf(lamp)) * 0.5, 0]} color={LAMP_COLOR[lamp]} intensity={4} distance={11} decay={2} />
    </group>
  );
}

function StopWash({ a, lamp }: { a: Approach; lamp: Lamp }) {
  const ns = a === "N" || a === "S"; const sgn = a === "N" || a === "W" ? -1 : 1;
  const c = LAMP_COLOR[lamp];
  const pos = (d: number, y: number): [number, number, number] => (ns ? [OFF * (a === "N" ? 1 : -1), y, sgn * d] : [sgn * d, y, OFF * (a === "E" ? 1 : -1)]);
  return (
    <group>
      <mesh position={pos(STOP + 0.2, 0.03)}><boxGeometry args={ns ? [HALF - 0.2, 0.05, 0.28] : [0.28, 0.05, HALF - 0.2]} />
        <meshStandardMaterial color={c} emissive={c} emissiveIntensity={2.6} toneMapped={false} /></mesh>
      <mesh position={pos(STOP + 5, 0.016)} rotation-x={-Math.PI / 2} rotation-z={ns ? 0 : Math.PI / 2}>
        <planeGeometry args={[HALF - 0.4, 10]} /><meshBasicMaterial color={c} transparent opacity={lamp === "R" ? 0.1 : 0.14} toneMapped={false} /></mesh>
    </group>
  );
}

/* ---- vehicles ---- */
const PALETTE = ["#8C97A6", "#C9D1DB", "#5C6B80", "#3E4A5A", "#A6B3C4", "#D6B36A", "#7A8F9F", "#B9C4D2"];
const MAXV = 420;

function Vehicles({ vehiclesRef }: { vehiclesRef: React.MutableRefObject<SimVehicle[]> }) {
  const body = useRef<THREE.InstancedMesh>(null!);
  const cab = useRef<THREE.InstancedMesh>(null!);
  const eBody = useRef<THREE.InstancedMesh>(null!);
  const barA = useRef<THREE.InstancedMesh>(null!);
  const barB = useRef<THREE.InstancedMesh>(null!);
  const cur = useRef(new Map<number, Pose>());
  const o = useMemo(() => new THREE.Object3D(), []);
  const colors = useMemo(() => PALETTE.map((c) => new THREE.Color(c)), []);
  const red = useMemo(() => new THREE.Color("#ff2a2a"), []);
  const blue = useMemo(() => new THREE.Color("#2a6bff"), []);
  const tmp = useMemo(() => new THREE.Color(), []);

  useFrame((st, dt) => {
    const list = vehiclesRef.current;
    const k = 1 - Math.exp(-14 * Math.min(dt, 0.1));
    let n = 0, ne = 0;
    const seen = new Set<number>();
    const flash = Math.floor(st.clock.elapsedTime * 7) % 2;
    for (const v of list) {
      seen.add(v.id);
      const target = lanePose(v.a, dOf(v.p));
      let c = cur.current.get(v.id);
      if (!c) { c = { ...target }; cur.current.set(v.id, c); }
      else { c.x += (target.x - c.x) * k; c.z += (target.z - c.z) * k; c.rot = target.rot; }
      if (v.e) {
        if (ne >= 8) continue;
        o.position.set(c.x, 0.62, c.z); o.rotation.set(0, c.rot, 0); o.scale.set(1.25, 1.1, 3.1); o.updateMatrix();
        eBody.current.setMatrixAt(ne, o.matrix);
        for (const [m, side, col, on] of [[barA, -0.32, red, flash === 0], [barB, 0.32, blue, flash === 1]] as const) {
          const s = Math.sin(c.rot), cs = Math.cos(c.rot);
          o.position.set(c.x + side * cs, 1.28, c.z - side * s); o.rotation.set(0, c.rot, 0); o.scale.set(0.5, 0.18, 0.6); o.updateMatrix();
          m.current.setMatrixAt(ne, o.matrix);
          tmp.copy(col).multiplyScalar(on ? 5 : 0.25); m.current.setColorAt(ne, tmp);
        }
        ne++;
      } else {
        if (n >= MAXV) continue;
        const len = 2.1 + hashId(v.id) * 0.5;
        o.position.set(c.x, 0.4, c.z); o.rotation.set(0, c.rot, 0); o.scale.set(1.1, 0.62, len); o.updateMatrix();
        body.current.setMatrixAt(n, o.matrix);
        body.current.setColorAt(n, colors[v.id % colors.length]);
        o.position.set(c.x, 0.86, c.z); o.scale.set(0.92, 0.34, len * 0.52); o.updateMatrix();
        cab.current.setMatrixAt(n, o.matrix);
        n++;
      }
    }
    for (const id of cur.current.keys()) if (!seen.has(id)) cur.current.delete(id);
    body.current.count = n; cab.current.count = n; eBody.current.count = ne; barA.current.count = ne; barB.current.count = ne;
    for (const m of [body, cab, eBody, barA, barB]) {
      m.current.instanceMatrix.needsUpdate = true;
      if (m.current.instanceColor) m.current.instanceColor.needsUpdate = true;
    }
  });

  return (
    <group>
      <instancedMesh ref={body} args={[undefined, undefined, MAXV]} frustumCulled={false}>
        <boxGeometry /><meshStandardMaterial roughness={0.55} metalness={0.3} />
      </instancedMesh>
      <instancedMesh ref={cab} args={[undefined, undefined, MAXV]} frustumCulled={false}>
        <boxGeometry /><meshStandardMaterial color="#1B232D" roughness={0.3} metalness={0.5} />
      </instancedMesh>
      <instancedMesh ref={eBody} args={[undefined, undefined, 8]} frustumCulled={false}>
        <boxGeometry /><meshStandardMaterial color="#E9EEF4" roughness={0.5} />
      </instancedMesh>
      <instancedMesh ref={barA} args={[undefined, undefined, 8]} frustumCulled={false}>
        <boxGeometry /><meshBasicMaterial toneMapped={false} />
      </instancedMesh>
      <instancedMesh ref={barB} args={[undefined, undefined, 8]} frustumCulled={false}>
        <boxGeometry /><meshBasicMaterial toneMapped={false} />
      </instancedMesh>
    </group>
  );
}
function hashId(id: number) { return hash(id); }

/* ---- emergency halo ---- */
function EmergencyHalo({ active, approach }: { active: boolean; approach: string | null }) {
  const ring = useRef<THREE.Mesh>(null!);
  const lane = useRef<THREE.Mesh>(null!);
  useFrame((st) => {
    const t = st.clock.elapsedTime;
    const on = active;
    ring.current.visible = on; lane.current.visible = on && !!approach;
    if (!on) return;
    const m = ring.current.material as THREE.MeshBasicMaterial;
    m.color.set(Math.floor(t * 3) % 2 ? "#ff3030" : "#3a78ff"); m.opacity = 0.35 + 0.35 * Math.abs(Math.sin(t * 3));
    ring.current.scale.setScalar(1 + 0.04 * Math.sin(t * 3));
    (lane.current.material as THREE.MeshBasicMaterial).opacity = 0.12 + 0.18 * Math.abs(Math.sin(t * 4));
  });
  const a = (approach ?? "N") as Approach;
  const ns = a === "N" || a === "S"; const sgn = a === "N" || a === "W" ? -1 : 1;
  return (
    <group>
      <mesh ref={ring} rotation-x={-Math.PI / 2} position-y={0.06} visible={false}>
        <ringGeometry args={[10.5, 11.1, 64]} /><meshBasicMaterial transparent toneMapped={false} />
      </mesh>
      <mesh ref={lane} position={ns ? [OFF * (a === "N" ? 1 : -1), 0.05, sgn * (L / 2 + STOP / 2)] : [sgn * (L / 2 + STOP / 2), 0.05, OFF * (a === "E" ? 1 : -1)]}
        rotation-x={-Math.PI / 2} rotation-z={ns ? 0 : Math.PI / 2} visible={false}>
        <planeGeometry args={[3.4, L - STOP]} /><meshBasicMaterial color="#ff3a3a" transparent opacity={0.2} toneMapped={false} />
      </mesh>
    </group>
  );
}

/* ---- labels ---- */
function Labels({ state, detailed }: { state: StateMsg; detailed: boolean }) {
  return (
    <>
      {APPROACHES.map((a) => {
        const p = lanePose(a, STOP + 11);
        const d = state.engine.demands[a];
        const lamp = state.engine.signals[a];
        return (
          <Html key={a} position={[p.x * 1.5, 0.5, p.z]} center style={{ pointerEvents: "none" }} zIndexRange={[5, 0]}>
            <div className="flex items-center gap-2 whitespace-nowrap select-none" style={{ transform: "translateY(-8px)" }}>
              <span className="num text-[22px] leading-none" style={{ color: LAMP_COLOR[lamp] }}>{a}</span>
              {detailed && (
                <span className="text-[11px] leading-tight text-ink-200 bg-ink-950/70 px-1.5 py-0.5">
                  <b className="num text-[14px] text-ink-100">{d.count}</b> vehicles · <b className="num text-[14px] text-sig-amber">{d.queue}</b> queued
                  <br />score <b className="num">{state.engine.scores[a]}</b> · waiting <b className="num">{state.engine.since_green[a].toFixed(0)}s</b>
                </span>
              )}
            </div>
          </Html>
        );
      })}
    </>
  );
}

export function Scene({ state, route, fx }: { state: StateMsg | null; route: string; fx: "high" | "low" }) {
  const vehiclesRef = useRef<SimVehicle[]>([]);
  const signals = state?.engine.signals ?? { N: "R", S: "R", E: "R", W: "R" } as Record<Approach, Lamp>;
  if (state) {
    vehiclesRef.current = state.modes.input_source === "camera" ? synthVehicles(state.engine.demands) : state.sim.vehicles;
  }
  const emergencyActive = !!state?.engine.emergency && ["CLEARING", "PRIORITY", "RECOVERING"].includes(state.engine.emergency.status);
  return (
    <Canvas dpr={fx === "high" ? [1, 1.75] : 1} camera={{ position: [24, 21, 30], fov: 42, near: 0.5, far: 400 }}
      gl={{ antialias: fx === "high", powerPreference: "high-performance" }} style={{ position: "absolute", inset: 0 }}>
      <color attach="background" args={["#090C10"]} />
      <fog attach="fog" args={["#090C10", 55, 170]} />
      <ambientLight intensity={0.55} color="#7f95b3" />
      <directionalLight position={[30, 50, 20]} intensity={0.7} color="#9bb3d1" />
      <Roads />
      <City />
      {APPROACHES.map((a) => (
        <group key={a}>
          <SignalHead a={a} lamp={signals[a]} />
          <StopWash a={a} lamp={signals[a]} />
        </group>
      ))}
      <Vehicles vehiclesRef={vehiclesRef} />
      <EmergencyHalo active={emergencyActive} approach={state?.engine.emergency?.approach ?? null} />
      {state && route === "/live" && <Labels state={state} detailed={route === "/live"} />}
      <CameraRig route={route} />
      {fx === "high" && (
        <EffectComposer multisampling={0}>
          <Bloom intensity={0.9} luminanceThreshold={0.85} luminanceSmoothing={0.2} mipmapBlur />
          <Vignette eskil={false} offset={0.2} darkness={0.7} />
        </EffectComposer>
      )}
    </Canvas>
  );
}
