import { AnimatePresence, motion } from "framer-motion";
import { useEffect, useState } from "react";
import { Route, Routes, useLocation } from "react-router-dom";
import { Boot, EmergencyBanner, EmergencyVignette, Palette, ScanLine, Sidebar, Toasts, TopBar } from "./components/Shell";
import { useStore } from "./lib/store";
import { Scene } from "./three/Scene";
import Ops from "./pages/Ops";
import Live from "./pages/Live";
import Control from "./pages/Control";
import Emergency from "./pages/Emergency";
import Camera from "./pages/Camera";
import Audio from "./pages/Audio";
import Analytics from "./pages/Analytics";
import Sim from "./pages/Sim";
import Compare from "./pages/Compare";
import Events from "./pages/Events";
import Health from "./pages/Health";
import Hardware from "./pages/Hardware";
import Settings from "./pages/Settings";
import About from "./pages/About";

export function getFx(): "high" | "low" {
  try { return localStorage.getItem("tm.fx") === "low" ? "low" : "high"; } catch { return "high"; }
}

export default function App() {
  const { state, everConnected } = useStore();
  const loc = useLocation();
  const [menu, setMenu] = useState(false);
  const [palette, setPalette] = useState(false);
  const [minBoot, setMinBoot] = useState(false);
  const [failed, setFailed] = useState(false);
  const [fx, setFx] = useState<"high" | "low">(getFx());

  useEffect(() => { const id = setTimeout(() => setMinBoot(true), 1800); return () => clearTimeout(id); }, []);
  useEffect(() => { const id = setTimeout(() => setFailed(true), 5000); return () => clearTimeout(id); }, []);
  useEffect(() => { const h = () => setFx(getFx()); window.addEventListener("tm-fx", h); return () => window.removeEventListener("tm-fx", h); }, []);
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPalette((p) => !p); } };
    window.addEventListener("keydown", h); return () => window.removeEventListener("keydown", h);
  }, []);

  const ready = !!state && everConnected && minBoot;
  return (
    <div className="h-full flex relative overflow-hidden">
      <Boot ready={ready} failed={failed && !state} />
      <Sidebar open={menu} onClose={() => setMenu(false)} />
      <div className="flex-1 min-w-0 flex flex-col">
        <TopBar onMenu={() => setMenu(true)} onPalette={() => setPalette(true)} />
        <EmergencyBanner />
        <main className="relative flex-1 min-h-0 overflow-hidden">
          <Scene state={state} route={loc.pathname} fx={fx} />
          <EmergencyVignette />
          <ScanLine key={loc.pathname} />
          <AnimatePresence mode="wait" initial={false}>
            <motion.div key={loc.pathname} className="absolute inset-0 pointer-events-none" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.18 }}>
              <Routes location={loc}>
                <Route path="/" element={<Ops />} />
                <Route path="/live" element={<Live />} />
                <Route path="/control" element={<Control />} />
                <Route path="/emergency" element={<Emergency />} />
                <Route path="/camera" element={<Camera />} />
                <Route path="/audio" element={<Audio />} />
                <Route path="/analytics" element={<Analytics />} />
                <Route path="/sim" element={<Sim />} />
                <Route path="/compare" element={<Compare />} />
                <Route path="/events" element={<Events />} />
                <Route path="/health" element={<Health />} />
                <Route path="/hardware" element={<Hardware />} />
                <Route path="/settings" element={<Settings />} />
                <Route path="/about" element={<About />} />
                <Route path="*" element={<Ops />} />
              </Routes>
            </motion.div>
          </AnimatePresence>
        </main>
      </div>
      <Palette open={palette} onClose={() => setPalette(false)} />
      <Toasts />
    </div>
  );
}
