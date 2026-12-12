"""A2A 클라이언트 — 제휴사 에이전트에 '산업 전망'을 위임한다. (Day073 카드 검증, Day074 전달 방식, Day075 실패 처리, Day077 통합)

협업 전 확인: 카드 형식 → 서명(사전 등록한 공개키, trusted_partners.json) → 버전 협상 → 스킬 → 계약상 허용 스킬
전달 방식: streaming(SSE, 기본) · polling(tasks/get) · webhook(완료 알림을 우리 API 가 HMAC 검증)
실패 처리:
- 재시도: 일시 오류(503·타임아웃·연결 끊김)만 지수 백오프(0.2 → 0.4 → 0.8초). 영구 오류(401·카드 위조)는 즉시 중단
- 서킷 브레이커: 연속 3번 실패하면 60초 동안 호출하지 않는다 — 제휴사 장애가 아침 배치 전체를 늦추지 않게
- 대체 경로: 실패해도 브리핑은 '제휴사 전망 미제공'으로 계속 만든다(우아한 성능 저하)
보내는 데이터는 업종명·기준일뿐이다. 고객 이름·보유 수량은 회사 밖으로 나가지 않는다(계약 data_shared).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import time
import uuid
from pathlib import Path

import httpx
from cryptography.hazmat.primitives import serialization
from pydantic import ValidationError

from ..config import settings
from ..ops import tracing
from .card import SUPPORTED_VERSIONS, AgentCard, card_hash, negotiate, verify_card

TRUST = json.loads(Path(__file__).with_name("trusted_partners.json").read_text(encoding="utf-8"))
TRUSTED_KEYS = {kid: serialization.load_pem_public_key(v["public_pem"].encode()) for kid, v in TRUST.items()}
API_KEY = os.getenv("PARTNER_API_KEY", "gi-live-hanbit-7f3a91")
WEBHOOK_SECRET = os.getenv("PARTNER_WEBHOOK_SECRET", "whsec-hanbit-demo")


class Transient(Exception):
    """일시 오류: 재시도 가치 있음"""


class Permanent(Exception):
    """영구 오류: 재시도 금지"""


class CircuitBreaker:
    def __init__(self, threshold: int = 3, cooldown: float = 60.0):
        self.threshold, self.cooldown = threshold, cooldown
        self.failures, self.opened_at = 0, None
        self._lock = threading.Lock()

    def state(self, now: float | None = None) -> str:
        now = time.time() if now is None else now
        if self.opened_at is None:
            return "closed"
        return "open" if now - self.opened_at < self.cooldown else "half_open"

    def allow(self, now: float | None = None) -> bool:
        return self.state(now) != "open"

    def success(self) -> None:
        with self._lock:
            self.failures, self.opened_at = 0, None

    def failure(self, now: float | None = None) -> None:
        with self._lock:
            self.failures += 1
            if self.failures >= self.threshold:
                self.opened_at = time.time() if now is None else now

    def reset(self) -> None:
        self.success()


BREAKER = CircuitBreaker()
CALLS: list[dict] = []
TRANSPORT: dict = {"http": None, "base": None}   # 테스트·평가에서 프로세스 내 제휴사 앱(TestClient)을 꽂는다
WEBHOOK_INBOX: dict[str, dict] = {}


def verify_webhook(raw: bytes, signature: str, secret: str = WEBHOOK_SECRET) -> bool:
    """수신 측 HMAC 검증(상수 시간 비교). 서명이 틀린 알림은 버린다."""
    body = json.loads(raw)
    canon = json.dumps(body, sort_keys=True, ensure_ascii=False).encode()
    return hmac.compare_digest(hmac.new(secret.encode(), canon, hashlib.sha256).hexdigest(), signature)


class A2AClient:
    def __init__(self, base_url: str | None = None, http: httpx.Client | None = None, sleep=time.sleep,
                 breaker: CircuitBreaker | None = None, webhook_url: str = ""):
        self.base = (base_url or TRANSPORT["base"] or settings.partner_url).rstrip("/")
        self.http = http or TRANSPORT["http"] or httpx.Client(timeout=4.0)
        self.sleep = sleep
        self.breaker = breaker or BREAKER
        self.webhook_url = webhook_url

    # ------------------------------------------------------------------ 디스커버리
    def discover(self, skill: str = "sector_outlook") -> dict:
        try:
            r = self.http.get(f"{self.base}/.well-known/agent-card.json")
        except httpx.HTTPError as e:
            raise Transient(f"카드 조회 실패: {type(e).__name__}") from None
        if r.status_code >= 500:
            raise Transient(f"카드 조회 {r.status_code}")
        raw = r.json()
        try:
            card = AgentCard.model_validate({k: v for k, v in raw.items() if k != "signatures"})
        except ValidationError as e:
            raise Permanent(f"카드 형식 오류: {e.errors()[0]['msg']}") from None
        ok, why = verify_card(raw, TRUSTED_KEYS)
        if not ok:
            raise Permanent(f"협업 거부: {why}")
        ver = negotiate(SUPPORTED_VERSIONS, card.protocol_versions)
        if not ver:
            raise Permanent("협업 거부: 공통 프로토콜 버전 없음")
        kid = raw["signatures"][0]["kid"]
        if not any(s.id == skill for s in card.skills) or skill not in TRUST[kid]["allowed_skills"]:
            raise Permanent(f"협업 거부: 계약에 없는 스킬 {skill}")
        return {"name": card.name, "provider": card.provider, "version": card.version, "protocol": ver, "kid": kid,
                "hash": card_hash(raw), "streaming": card.capabilities.streaming, "push": card.capabilities.push_notifications,
                "endpoint": str(card.interfaces[0].url)}

    # ------------------------------------------------------------------ 위임
    def _headers(self) -> dict:
        return {"X-API-Key": API_KEY}

    def _post(self, path: str, body: dict) -> httpx.Response:
        try:
            r = self.http.post(f"{self.base}{path}", json=body, headers=self._headers())
        except httpx.HTTPError as e:
            raise Transient(f"연결 실패: {type(e).__name__}") from None
        if r.status_code >= 500 or r.status_code == 429:
            raise Transient(f"제휴사 {r.status_code}")
        if r.status_code >= 400:
            raise Permanent(f"제휴사 {r.status_code}: {r.text[:80]}")
        return r

    def _message(self, data: dict, context_id: str, push: bool = False, blocking: bool = False) -> dict:
        cfg = {"blocking": blocking}
        if push and self.webhook_url:
            cfg["pushNotificationConfig"] = {"url": self.webhook_url}
        return {"jsonrpc": "2.0", "id": uuid.uuid4().hex[:8], "method": "message/send",
                "params": {"message": {"role": "user", "messageId": uuid.uuid4().hex[:10], "contextId": context_id,
                                       "parts": [{"kind": "text", "text": "업종별 전망을 요약해 주세요"}, {"kind": "data", "data": data}]},
                           "configuration": cfg}}

    def _stream(self, data: dict, context_id: str, events: list[str]) -> dict:
        body = self._message(data, context_id) | {"method": "message/stream"}
        try:
            with self.http.stream("POST", f"{self.base}/a2a/stream", json=body, headers=self._headers()) as r:
                if r.status_code >= 500:
                    raise Transient(f"제휴사 {r.status_code}")
                if r.status_code >= 400:
                    raise Permanent(f"제휴사 {r.status_code}")
                task = {}
                for line in r.iter_lines():
                    if line.startswith("data: "):
                        task = json.loads(line[6:])["result"]
                        events.append(task["status"]["state"])
                return task
        except httpx.HTTPError as e:
            raise Transient(f"스트림 끊김: {type(e).__name__}") from None

    def _poll(self, data: dict, context_id: str, events: list[str], push: bool = False) -> dict:
        task = self._post("/a2a", self._message(data, context_id, push=push)).json()["result"]
        events.append(task["status"]["state"])
        for _ in range(8):
            if task["status"]["state"] in ("completed", "failed", "canceled"):
                break
            if push and task["id"] in WEBHOOK_INBOX:
                task = WEBHOOK_INBOX.pop(task["id"]) | {"id": task["id"]}
                events.append(f"webhook:{task['status']['state']}")
                break
            self.sleep(0.05)
            task = self._post("/a2a", {"jsonrpc": "2.0", "id": "p", "method": "tasks/get", "params": {"id": task["id"]}}).json()["result"]
            events.append(task["status"]["state"])
        return task

    def delegate(self, sectors: list[str], as_of: str, mode: str = "stream", attempts: int = 3) -> dict:
        t0 = time.perf_counter()
        rec = {"ts": time.strftime("%H:%M:%S"), "mode": mode, "sectors": sectors, "attempts": 0, "waits": [], "events": []}
        with tracing.span("a2a:globalinsight.sector_outlook", "a2a", partner="글로벌인사이트", mode=mode) as attrs:
            if not self.breaker.allow():
                rec |= {"status": "circuit_open", "error": "서킷 열림 — 제휴사 장애로 잠시 호출하지 않습니다"}
            else:
                for i in range(attempts):
                    rec["attempts"] = i + 1
                    try:
                        card = self.discover()
                        data = {"sectors": sectors, "as_of": as_of}
                        if mode == "stream" and card["streaming"]:
                            task = self._stream(data, f"brief-{as_of}", rec["events"])
                        else:
                            task = self._poll(data, f"brief-{as_of}", rec["events"], push=(mode == "webhook"))
                        if task.get("status", {}).get("state") != "completed":
                            raise Transient(f"작업 미완료: {task.get('status', {}).get('state')}")
                        outlooks = task["artifacts"][0]["parts"][0]["data"]["outlooks"]
                        self.breaker.success()
                        rec |= {"status": "completed", "card": card, "outlooks": outlooks, "task_id": task["id"]}
                        break
                    except Permanent as e:
                        self.breaker.failure()
                        rec |= {"status": "rejected", "error": str(e)}
                        break
                    except Transient as e:
                        rec["error"] = str(e)
                        if i == attempts - 1:
                            self.breaker.failure()
                            rec["status"] = "failed"
                            break
                        w = 0.2 * 2 ** i
                        rec["waits"].append(w)
                        self.sleep(w)
            rec["ms"] = round((time.perf_counter() - t0) * 1000, 1)
            rec["breaker"] = self.breaker.state()
            attrs.update(status=rec["status"], attempts=rec["attempts"], breaker=rec["breaker"])
        CALLS.append({k: v for k, v in rec.items() if k != "outlooks"})
        del CALLS[:-50]
        return rec
