"""Local SQLite persistence (always on) + optional Supabase sync (never blocks control)."""
from __future__ import annotations

import json
import queue
import sqlite3
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional

from .config import DATA_DIR

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL NOT NULL,            -- wall clock (unix seconds)
  t REAL,                      -- controller clock (seconds)
  type TEXT NOT NULL,
  severity TEXT NOT NULL DEFAULT 'info',
  origin TEXT NOT NULL DEFAULT 'simulated',   -- real | simulated | hardware | operator | system
  message TEXT NOT NULL,
  data TEXT
);
CREATE INDEX IF NOT EXISTS events_ts ON events(ts DESC);
CREATE INDEX IF NOT EXISTS events_type ON events(type);
CREATE TABLE IF NOT EXISTS emergencies (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL NOT NULL,
  origin TEXT NOT NULL,
  record TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS experiments (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL NOT NULL,
  scenario TEXT NOT NULL,
  controller TEXT NOT NULL,
  duration REAL NOT NULL,
  config TEXT,
  metrics TEXT NOT NULL
);
"""


class CloudSync:
    """Best-effort background push of events to Supabase (service key stays server-side)."""

    def __init__(self, url: Optional[str], service_key: Optional[str]) -> None:
        self.url = (url or "").rstrip("/")
        self.key = service_key
        self.enabled = bool(self.url and self.key)
        self.q: "queue.Queue[dict]" = queue.Queue(maxsize=5000)
        self.sent = 0
        self.failed = 0
        self.last_error: Optional[str] = None
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self.enabled and not self._thread:
            self._thread = threading.Thread(target=self._run, name="tm-cloud", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def push(self, row: dict) -> None:
        if not self.enabled:
            return
        try:
            self.q.put_nowait(row)
        except queue.Full:
            self.failed += 1

    def _run(self) -> None:
        import httpx
        client = httpx.Client(timeout=8.0)
        headers = {"apikey": self.key or "", "Authorization": f"Bearer {self.key}",
                   "Content-Type": "application/json", "Prefer": "return=minimal"}
        backoff = 1.0
        while not self._stop.is_set():
            batch: List[dict] = []
            try:
                batch.append(self.q.get(timeout=1.0))
                while len(batch) < 50:
                    batch.append(self.q.get_nowait())
            except queue.Empty:
                pass
            if not batch:
                continue
            try:
                r = client.post(f"{self.url}/rest/v1/events", headers=headers, content=json.dumps(batch))
                if r.status_code >= 300:
                    raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
                self.sent += len(batch)
                self.last_error = None
                backoff = 1.0
            except Exception as exc:  # cloud failure must never affect control
                self.failed += len(batch)
                self.last_error = str(exc)
                time.sleep(min(30.0, backoff))
                backoff *= 2

    def status(self) -> dict:
        return {"enabled": self.enabled, "sent": self.sent, "failed": self.failed,
                "queued": self.q.qsize(), "last_error": self.last_error}


class Storage:
    def __init__(self, path: Optional[Path] = None, cloud: Optional[CloudSync] = None) -> None:
        self.path = Path(path) if path else DATA_DIR / "traffic_mind.db"
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(self.path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._db.executescript(SCHEMA)
            self._db.commit()
        self.cloud = cloud or CloudSync(None, None)

    def add_event(self, type_: str, message: str, severity: str = "info", origin: str = "system",
                  t: Optional[float] = None, data: Optional[dict] = None) -> int:
        ts = time.time()
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO events(ts,t,type,severity,origin,message,data) VALUES (?,?,?,?,?,?,?)",
                (ts, t, type_, severity, origin, message, json.dumps(data or {})))
            self._db.commit()
            rid = int(cur.lastrowid or 0)
        self.cloud.push({"ts": ts, "type": type_, "severity": severity, "origin": origin,
                         "message": message, "data": data or {}})
        return rid

    def events(self, limit: int = 200, type_: Optional[str] = None, origin: Optional[str] = None,
               severity: Optional[str] = None, before_id: Optional[int] = None) -> List[dict]:
        q, args = "SELECT * FROM events WHERE 1=1", []
        if type_:
            q += " AND type=?"; args.append(type_)
        if origin:
            q += " AND origin=?"; args.append(origin)
        if severity:
            q += " AND severity=?"; args.append(severity)
        if before_id:
            q += " AND id<?"; args.append(before_id)
        q += " ORDER BY id DESC LIMIT ?"; args.append(max(1, min(limit, 2000)))
        with self._lock:
            rows = self._db.execute(q, args).fetchall()
        return [{**dict(r), "data": json.loads(r["data"] or "{}")} for r in rows]

    def event_counts(self) -> Dict[str, int]:
        with self._lock:
            rows = self._db.execute("SELECT type, COUNT(*) c FROM events GROUP BY type").fetchall()
        return {r["type"]: r["c"] for r in rows}

    def add_emergency(self, record: dict) -> None:
        with self._lock:
            self._db.execute("INSERT INTO emergencies(ts,origin,record) VALUES (?,?,?)",
                             (time.time(), record.get("origin", "?"), json.dumps(record)))
            self._db.commit()

    def emergencies(self, limit: int = 100) -> List[dict]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM emergencies ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [{"id": r["id"], "ts": r["ts"], **json.loads(r["record"])} for r in rows]

    def save_experiment(self, scenario: str, controller: str, duration: float, config: dict, metrics: dict) -> int:
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO experiments(ts,scenario,controller,duration,config,metrics) VALUES (?,?,?,?,?,?)",
                (time.time(), scenario, controller, duration, json.dumps(config), json.dumps(metrics)))
            self._db.commit()
            return int(cur.lastrowid or 0)

    def experiments(self, scenario: Optional[str] = None, limit: int = 100) -> List[dict]:
        q, args = "SELECT * FROM experiments", []
        if scenario:
            q += " WHERE scenario=?"; args.append(scenario)
        q += " ORDER BY id DESC LIMIT ?"; args.append(limit)
        with self._lock:
            rows = self._db.execute(q, args).fetchall()
        return [{"id": r["id"], "ts": r["ts"], "scenario": r["scenario"], "controller": r["controller"],
                 "duration": r["duration"], "config": json.loads(r["config"] or "{}"),
                 "metrics": json.loads(r["metrics"])} for r in rows]

    def close(self) -> None:
        self.cloud.stop()
        with self._lock:
            self._db.close()
