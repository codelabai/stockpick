"""실행 원장·고객 피드·피드백 저장소(SQLite). (Day014 저장소 → 단순화: 표준 sqlite3, Day060 내구성, Day085 피드백)

그래프 상태(중간 결과·대기 위치)는 LangGraph 체크포인터(checkpoints.sqlite)가, 사람이 보는 목록(승인 큐·발송함·피드백)은
이 원장(app.sqlite)이 맡는다. 둘 다 파일이라 서버가 재시작돼도 승인 대기 브리핑이 그대로 남는다.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time

from ..config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY, customer_id TEXT, pb TEXT, status TEXT, mode TEXT, requested_by TEXT,
  created_at REAL, updated_at REAL, headline TEXT, revisions INTEGER DEFAULT 0, issues INTEGER DEFAULT 0,
  needs_compliance INTEGER DEFAULT 0, content_hash TEXT, ms REAL DEFAULT 0, log TEXT DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS feed (
  message_id TEXT PRIMARY KEY, run_id TEXT, customer_id TEXT, sent_at TEXT, briefing TEXT, approved_by TEXT
);
CREATE TABLE IF NOT EXISTS feedback (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, customer_id TEXT, user TEXT, kind TEXT, score REAL, comment TEXT, ts REAL
);
"""
STATUS_LABEL = {"running": "작성 중", "pending_pb": "PB 승인 대기", "pending_compliance": "준법 승인 대기", "published": "발송 완료",
                "rejected": "반려", "failed": "실패", "queued": "대기"}


class Store:
    def __init__(self, path=None):
        self.path = path or settings.state_dir / "app.sqlite"
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.conn.executescript(SCHEMA)

    def create(self, run_id: str, customer_id: str, pb: str, mode: str, requested_by: str) -> None:
        now = time.time()
        with self.lock:
            self.conn.execute("INSERT INTO runs(run_id, customer_id, pb, status, mode, requested_by, created_at, updated_at) "
                              "VALUES(?,?,?,?,?,?,?,?)", (run_id, customer_id, pb, "running", mode, requested_by, now, now))
            self.conn.commit()

    def update(self, run_id: str, **fields) -> None:
        if not fields:
            return
        if "log" in fields:
            fields["log"] = json.dumps(fields["log"], ensure_ascii=False)
        fields["updated_at"] = time.time()
        cols = ", ".join(f"{k}=?" for k in fields)
        with self.lock:
            self.conn.execute(f"UPDATE runs SET {cols} WHERE run_id=?", (*fields.values(), run_id))
            self.conn.commit()

    def append_log(self, run_id: str, entry: dict) -> None:
        row = self.get(run_id)
        if row:
            log = row["log"] + [entry | {"ts": time.strftime("%H:%M:%S")}]
            self.update(run_id, log=log)

    def get(self, run_id: str) -> dict | None:
        with self.lock:
            r = self.conn.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        return self._row(r) if r else None

    @staticmethod
    def _row(r) -> dict:
        d = dict(r)
        d["log"] = json.loads(d.get("log") or "[]")
        d["status_label"] = STATUS_LABEL.get(d["status"], d["status"])
        return d

    def list(self, customer_ids: list[str] | None = None, status: str | None = None, limit: int = 200) -> list[dict]:
        q, args = "SELECT * FROM runs WHERE 1=1", []
        if customer_ids is not None:
            if not customer_ids:
                return []
            q += f" AND customer_id IN ({','.join('?' * len(customer_ids))})"
            args += customer_ids
        if status:
            q += " AND status=?"
            args.append(status)
        q += " ORDER BY created_at DESC LIMIT ?"
        args.append(limit)
        with self.lock:
            return [self._row(r) for r in self.conn.execute(q, args).fetchall()]

    def latest_for(self, customer_id: str) -> dict | None:
        rows = self.list([customer_id], limit=1)
        return rows[0] if rows else None

    # ------------------------------------------------------------------ 고객 피드
    def publish_feed(self, message_id: str, run_id: str, customer_id: str, sent_at: str, briefing: dict, approved_by: str) -> None:
        with self.lock:
            self.conn.execute("INSERT OR REPLACE INTO feed VALUES(?,?,?,?,?,?)",
                              (message_id, run_id, customer_id, sent_at, json.dumps(briefing, ensure_ascii=False), approved_by))
            self.conn.commit()

    def retract_feed(self, message_id: str) -> None:
        with self.lock:
            self.conn.execute("DELETE FROM feed WHERE message_id=?", (message_id,))
            self.conn.commit()

    def feed(self, customer_id: str) -> list[dict]:
        with self.lock:
            rows = self.conn.execute("SELECT * FROM feed WHERE customer_id=? ORDER BY sent_at DESC", (customer_id,)).fetchall()
        return [dict(r) | {"briefing": json.loads(r["briefing"])} for r in rows]

    # ------------------------------------------------------------------ 피드백 (Day085)
    def add_feedback(self, run_id: str, customer_id: str, user: str, kind: str, score: float, comment: str = "") -> None:
        with self.lock:
            self.conn.execute("INSERT INTO feedback(run_id, customer_id, user, kind, score, comment, ts) VALUES(?,?,?,?,?,?,?)",
                              (run_id, customer_id, user, kind, score, comment[:300], time.time()))
            self.conn.commit()

    def feedback(self) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.conn.execute("SELECT * FROM feedback ORDER BY ts DESC").fetchall()]

    def feedback_summary(self) -> dict:
        rows = self.feedback()
        thumbs = [r for r in rows if r["kind"] == "thumbs"]
        return {"count": len(thumbs), "positive": round(sum(r["score"] for r in thumbs) / len(thumbs), 3) if thumbs else None,
                "pb_rejects": sum(1 for r in rows if r["kind"] == "pb_reject"), "comments": [r for r in rows if r["comment"]][:10]}
