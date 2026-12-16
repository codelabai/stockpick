"""실행 원장·고객 피드·피드백 저장소(SQLite 파일 또는 PostgreSQL). (Day014 저장소, Day060 내구성, Day085 피드백)

그래프 상태(중간 결과·대기 위치)는 LangGraph 체크포인터가, 사람이 보는 목록(승인 큐·발송함·피드백)은 이 원장이 맡는다.
DATABASE_URL(예: Neon)이 설정되면 PostgreSQL 에, 비어 있거나 연결에 실패하면 SQLite 파일(app.sqlite)에 둔다.
둘 다 서버가 재시작돼도 승인 대기 브리핑이 그대로 남는다. 테이블·메서드는 같고 방언만 바꾼다(PgStore).
"""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time

from ..config import settings

log = logging.getLogger(__name__)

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
                "rejected": "반려", "failed": "실패", "queued": "대기", "archived": "보관 · 시연 초기화"}


class Store:
    backend = "sqlite"

    def __init__(self, path=None):
        self.path = path or settings.state_dir / "app.sqlite"
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.conn.executescript(SCHEMA)

    def _exec(self, q: str, args=()) -> None:
        with self.lock:
            self.conn.execute(q, args)
            self.conn.commit()

    def _all(self, q: str, args=()) -> list:
        with self.lock:
            return self.conn.execute(q, args).fetchall()

    def _one(self, q: str, args=()):
        rows = self._all(q, args)
        return rows[0] if rows else None

    def create(self, run_id: str, customer_id: str, pb: str, mode: str, requested_by: str) -> None:
        now = time.time()
        self._exec("INSERT INTO runs(run_id, customer_id, pb, status, mode, requested_by, created_at, updated_at) "
                   "VALUES(?,?,?,?,?,?,?,?)", (run_id, customer_id, pb, "running", mode, requested_by, now, now))

    def update(self, run_id: str, **fields) -> None:
        if not fields:
            return
        if "log" in fields:
            fields["log"] = json.dumps(fields["log"], ensure_ascii=False)
        fields["updated_at"] = time.time()
        cols = ", ".join(f"{k}=?" for k in fields)
        self._exec(f"UPDATE runs SET {cols} WHERE run_id=?", (*fields.values(), run_id))

    def append_log(self, run_id: str, entry: dict) -> None:
        row = self.get(run_id)
        if row:
            log = row["log"] + [entry | {"ts": time.strftime("%H:%M:%S")}]
            self.update(run_id, log=log)

    def get(self, run_id: str) -> dict | None:
        r = self._one("SELECT * FROM runs WHERE run_id=?", (run_id,))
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
        return [self._row(r) for r in self._all(q, args)]

    def latest_for(self, customer_id: str) -> dict | None:
        rows = self.list([customer_id], limit=1)
        return rows[0] if rows else None

    # ------------------------------------------------------------------ 고객 피드
    def publish_feed(self, message_id: str, run_id: str, customer_id: str, sent_at: str, briefing: dict, approved_by: str) -> None:
        self._exec("INSERT OR REPLACE INTO feed VALUES(?,?,?,?,?,?)",
                   (message_id, run_id, customer_id, sent_at, json.dumps(briefing, ensure_ascii=False), approved_by))

    def retract_feed(self, message_id: str) -> None:
        self._exec("DELETE FROM feed WHERE message_id=?", (message_id,))

    def feed(self, customer_id: str) -> list[dict]:
        rows = self._all("SELECT * FROM feed WHERE customer_id=? ORDER BY sent_at DESC", (customer_id,))
        return [dict(r) | {"briefing": json.loads(r["briefing"])} for r in rows]

    # ------------------------------------------------------------------ 피드백 (Day085)
    def add_feedback(self, run_id: str, customer_id: str, user: str, kind: str, score: float, comment: str = "") -> None:
        self._exec("INSERT INTO feedback(run_id, customer_id, user, kind, score, comment, ts) VALUES(?,?,?,?,?,?,?)",
                   (run_id, customer_id, user, kind, score, comment[:300], time.time()))

    def feedback(self) -> list[dict]:
        return [dict(r) for r in self._all("SELECT * FROM feedback ORDER BY ts DESC")]

    def feedback_summary(self) -> dict:
        rows = self.feedback()
        thumbs = [r for r in rows if r["kind"] == "thumbs"]
        return {"count": len(thumbs), "positive": round(sum(r["score"] for r in thumbs) / len(thumbs), 3) if thumbs else None,
                "pb_rejects": sum(1 for r in rows if r["kind"] == "pb_reject"), "comments": [r for r in rows if r["comment"]][:10]}


# ---------------------------------------------------------------------- PostgreSQL(Neon) 백엔드
PG_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY, customer_id TEXT, pb TEXT, status TEXT, mode TEXT, requested_by TEXT,
  created_at DOUBLE PRECISION, updated_at DOUBLE PRECISION, headline TEXT, revisions INTEGER DEFAULT 0, issues INTEGER DEFAULT 0,
  needs_compliance INTEGER DEFAULT 0, content_hash TEXT, ms DOUBLE PRECISION DEFAULT 0, log TEXT DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS feed (
  message_id TEXT PRIMARY KEY, run_id TEXT, customer_id TEXT, sent_at TEXT, briefing TEXT, approved_by TEXT
);
CREATE TABLE IF NOT EXISTS feedback (
  id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY, run_id TEXT, customer_id TEXT, "user" TEXT, kind TEXT,
  score DOUBLE PRECISION, comment TEXT, ts DOUBLE PRECISION
);
"""


def pg_sql(q: str) -> str:
    """SQLite 방식 자리표시자(?)를 psycopg 방식(%s)으로 바꾼다. 값은 인자로만 넘기므로 문자열 안의 ? 는 없다."""
    return q.replace("?", "%s")


class PgStore(Store):
    """같은 원장을 PostgreSQL(Neon 등)에 두는 백엔드. 테이블·메서드는 Store 와 같고 방언만 바꾼다.

    연결이 끊기면 다음 호출에서 한 번 다시 접속한다. 첫 접속 자체가 실패하면 make_store() 가 SQLite 로 내린다.
    """
    backend = "postgres"

    def __init__(self, dsn: str, connect_timeout: int = 5):
        from psycopg.rows import dict_row
        self._dsn, self._row_factory = dsn, dict_row
        self._connect_timeout = connect_timeout
        self.lock = threading.Lock()
        self.conn = self._connect()
        with self.lock:
            for stmt in PG_SCHEMA.split(";"):
                if stmt.strip():
                    self.conn.execute(stmt)
            self.conn.commit()

    def _connect(self):
        import psycopg
        return psycopg.connect(self._dsn, connect_timeout=self._connect_timeout, row_factory=self._row_factory)

    def _retry(self, fn):
        try:
            return fn()
        except Exception:
            if self.conn.closed:
                self.conn = self._connect()
                return fn()
            self.conn.rollback()        # 실패한 트랜잭션을 남기면 이후 모든 질의가 InFailedSqlTransaction 으로 막힌다
            raise

    def _exec(self, q: str, args=()) -> None:
        def go():
            self.conn.execute(pg_sql(q), args)
            self.conn.commit()
        with self.lock:
            self._retry(go)

    def _all(self, q: str, args=()) -> list:
        with self.lock:
            return self._retry(lambda: self.conn.execute(pg_sql(q), args).fetchall())

    # ------------------------------------------------------------------ 방언이 다른 메서드만 덮어쓴다
    def publish_feed(self, message_id: str, run_id: str, customer_id: str, sent_at: str, briefing: dict, approved_by: str) -> None:
        self._exec("INSERT INTO feed VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT (message_id) DO UPDATE SET "
                   "run_id=EXCLUDED.run_id, customer_id=EXCLUDED.customer_id, sent_at=EXCLUDED.sent_at, "
                   "briefing=EXCLUDED.briefing, approved_by=EXCLUDED.approved_by",
                   (message_id, run_id, customer_id, sent_at, json.dumps(briefing, ensure_ascii=False), approved_by))

    def add_feedback(self, run_id: str, customer_id: str, user: str, kind: str, score: float, comment: str = "") -> None:
        # user 는 PostgreSQL 예약어라 인용부호로 감싼다
        self._exec('INSERT INTO feedback(run_id, customer_id, "user", kind, score, comment, ts) VALUES(?,?,?,?,?,?,?)',
                   (run_id, customer_id, user, kind, score, comment[:300], time.time()))


def make_store(database_url: str | None = None) -> Store:
    """DATABASE_URL 이 있으면 PostgreSQL, 없거나 첫 연결·스키마 준비가 실패하면 SQLite 파일 원장."""
    url = settings.database_url if database_url is None else database_url
    if url:
        try:
            st = PgStore(url)
            log.info("실행 원장: PostgreSQL(%s)", url.split("@")[-1].split("/")[0] if "@" in url else "postgres")
            return st
        except Exception as e:
            log.warning("PostgreSQL 연결 실패 — SQLite 파일 원장으로 대체합니다: %s", type(e).__name__)
    return Store()
