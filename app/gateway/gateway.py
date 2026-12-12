"""MCP Gateway — 모든 에이전트 Tool 호출의 단일 관문. (Day068 Gateway, Day066 MCP 인가, Day069~070, Day071 위협 모델)

에이전트 ──▶ [토큰 검증(aud=Gateway) → 레지스트리 → Attestation → scope → 관계 → 위험도/승인 → 한도 → 호출 → 출력 정화 → 감사] ──▶ MCP 서버

- 신원 주입: Tool 인자의 '누구로서'(on_behalf_of)·'어디까지'(max_class)는 모델이 아니라 Gateway 가 토큰에서 넣는다.
  모델이 max_class='restricted' 를 넣어도 덮어쓴다(confused deputy·권한 상승 차단)
- 관계 검사: portfolio 조회는 토큰 주체가 그 고객의 담당 PB·준법·운영·배치일 때만
- 고위험(notify): 승인 토큰(approval 클레임)의 run_id·content_hash 가 인자와 같아야 한다 → 승인 뒤 바뀐 브리핑은 못 나간다
- 출력 정화: open world(외부 데이터) Tool 결과의 지시문·스크립트를 걷어 내고 이벤트로 남긴다
"""
from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field

from ..config import settings
from ..domain import Principal, can_access_customer
from ..ops import tracing
from ..security.tokens import TokenError, verify
from . import security as sec

SERVER_VERSION = "1.0.0"


@dataclass
class ToolEntry:
    server: str
    name: str
    scopes: set[str]
    capabilities: set[str] = field(default_factory=set)
    open_world: bool = False
    enabled: bool = True
    note: str = ""

    @property
    def key(self) -> str:
        return f"{self.server}.{self.name}"

    @property
    def risk(self) -> tuple[int, str]:
        return sec.risk_score(self.capabilities)


REGISTRY = [
    ToolEntry("knowledge", "search_research", {"kb:public"}),
    ToolEntry("knowledge", "get_chunk", {"kb:public"}),
    ToolEntry("market", "get_quotes", {"market:read"}, open_world=True),
    ToolEntry("market", "get_index", {"market:read"}, open_world=True),
    ToolEntry("market", "get_news", {"market:read"}, open_world=True),
    ToolEntry("portfolio", "get_portfolio", {"portfolio:read"}, {"pii"}),
    ToolEntry("compliance", "check_text", {"compliance:check"}),
    ToolEntry("compliance", "get_rules", {"compliance:check"}),
    ToolEntry("notify", "send_briefing", {"notify:send"}, {"external_send", "pii", "irreversible"}, open_world=True),
    ToolEntry("notify", "retract_briefing", {"notify:send"}, {"write", "external_send"}),
]


class GatewayError(Exception):
    def __init__(self, code: str, desc: str):
        super().__init__(desc)
        self.code, self.desc = code, desc


class Gateway:
    def __init__(self, per_min: int | None = None):
        self.audience = settings.gateway_aud
        self.per_min = per_min or settings.gateway_per_min
        self.registry = {e.key: e for e in REGISTRY}
        self.audit: list[dict] = []
        self.security_events: list[dict] = []
        self._counts: dict[str, list[float]] = {}
        self._lock = threading.Lock()
        self.approved_fp: dict[str, str] = {}
        self.current_fp: dict[str, str] = {}
        self.attest()

    # ------------------------------------------------------------------ Attestation (Day069)
    def _server_fp(self, server: str, tools: list[dict]) -> str:
        defs = [{"name": t["name"], "description": t["description"], "params": t["params"], "destructive": t["destructive"]}
                for t in tools if t["server"] == server]
        return sec.fingerprint(server, SERVER_VERSION, defs)

    def attest(self) -> dict:
        """보안 검토 기준 지문(approved_servers.json)과 지금 서버 지문을 비교한다. 바뀐 서버의 Tool 은 끈다."""
        from pathlib import Path

        from ..mcp.servers import SERVERS, describe
        tools = describe()
        self.current_fp = {s: self._server_fp(s, tools) for s in SERVERS}
        p = Path(__file__).with_name("approved_servers.json")
        self.approved_fp = json.loads(p.read_text(encoding="utf-8")) if p.exists() else dict(self.current_fp)
        for e in self.registry.values():
            ok = self.approved_fp.get(e.server) == self.current_fp.get(e.server)
            e.enabled = ok
            e.note = "" if ok else "서버 지문 변경 — 보안 재검토 전까지 비활성"
        return self.attestation()

    def attestation(self) -> dict:
        return {s: {"approved": self.approved_fp.get(s, "")[:12], "current": fp[:12],
                    "status": "trusted" if self.approved_fp.get(s) == fp else ("unknown" if s not in self.approved_fp else "changed")}
                for s, fp in self.current_fp.items()}

    # ------------------------------------------------------------------ 목록·한도
    def list_tools(self, token: str) -> list[str]:
        _, claims = verify(token, audience=self.audience)
        granted = set(claims.get("scope", "").split())
        return sorted(k for k, e in self.registry.items() if e.enabled and e.scopes <= granted)

    def _rate_ok(self, user: str, now: float) -> bool:
        with self._lock:
            window = [t for t in self._counts.get(user, []) if now - t < 60]
            if len(window) >= self.per_min:
                self._counts[user] = window
                return False
            window.append(now)
            self._counts[user] = window
            return True

    # ------------------------------------------------------------------ 호출
    def call(self, token: str, tool: str, args: dict, run_id: str = "") -> object:
        from ..mcp.servers import call as mcp_call
        t0 = time.perf_counter()
        entry = self.registry.get(tool)
        user, actor, decision, reason, flags = "anonymous", "", "deny", "", []
        with tracing.span(f"tool:{tool}", "tool", tool=tool) as attrs:
            try:
                try:
                    p, claims = verify(token, audience=self.audience)
                except TokenError as e:
                    raise GatewayError("invalid_token", e.desc) from None
                user, actor = p.username, (claims.get("act") or {}).get("sub", "")
                if not entry:
                    raise GatewayError("unknown_tool", "등록되지 않은 Tool")
                if not entry.enabled:
                    raise GatewayError("disabled", entry.note or "비활성화된 Tool")
                if not entry.scopes <= set(p.scope):
                    raise GatewayError("insufficient_scope", f"권한(scope) 부족: {' '.join(sorted(entry.scopes - set(p.scope)))}")
                args = self._inject(entry, p, args)
                score, level = entry.risk
                if level == "high":
                    self._check_approval(claims, args)
                if not self._rate_ok(user, time.time()):
                    raise GatewayError("rate_limited", f"호출 한도 초과(분당 {self.per_min}회)")
                result = mcp_call(entry.server, entry.name, args)
                if entry.open_world:
                    result = sec.sanitize(result, flags)
                    if flags:
                        self._security("output_sanitized", tool, user, run_id, sorted(set(flags)))
                decision = "allow"
                return result
            except GatewayError as e:
                reason = f"{e.code}: {e.desc}"
                attrs["denied"] = reason
                if e.code in ("insufficient_scope", "approval_mismatch", "relationship", "approval_required"):
                    self._security(e.code, tool, user, run_id, [e.desc])
                raise
            finally:
                attrs.update(decision=decision, risk=entry.risk[1] if entry else "")
                self._log({"ts": time.strftime("%H:%M:%S"), "user": user, "actor": actor, "tool": tool, "decision": decision,
                           "reason": reason, "risk": entry.risk[1] if entry else "-", "args": sorted(k for k in args if not k.startswith("_")),
                           "run_id": run_id, "sanitized": sorted(set(flags)), "ms": round((time.perf_counter() - t0) * 1000, 1)})

    def _inject(self, entry: ToolEntry, p: Principal, args: dict) -> dict:
        args = dict(args)
        if entry.server == "knowledge":
            args["max_class"] = "internal" if "kb:internal" in p.scope else "public"   # 모델이 넣은 값은 무시
        if entry.key == "portfolio.get_portfolio":
            cid = args.get("customer_id", "")
            if not (p.role == "service" or can_access_customer(p, cid)):
                raise GatewayError("relationship", f"{p.username} 은(는) 고객 {cid} 의 담당이 아닙니다")
        return args

    @staticmethod
    def _check_approval(claims: dict, args: dict) -> None:
        appr = claims.get("approval")
        if not appr:
            raise GatewayError("approval_required", "고위험 Tool: 사람 승인 토큰이 필요합니다")
        if "run_id" in args and appr.get("run_id") != args.get("run_id"):
            raise GatewayError("approval_mismatch", "승인한 브리핑과 다른 실행입니다")
        if "content_hash" in args and appr.get("content_hash") != args.get("content_hash"):
            raise GatewayError("approval_mismatch", "승인 뒤 브리핑 내용이 바뀌었습니다 — 다시 승인받아야 합니다")

    def _security(self, kind: str, tool: str, user: str, run_id: str, detail: list) -> None:
        ev = {"ts": time.strftime("%H:%M:%S"), "kind": kind, "tool": tool, "user": user, "run_id": run_id, "detail": detail}
        with self._lock:
            self.security_events.append(ev)
        tracing.event(f"security:{kind}", "guard", tool=tool, detail=", ".join(map(str, detail))[:160])

    def _log(self, rec: dict) -> None:
        with self._lock:
            self.audit.append(rec)
        try:
            with (settings.state_dir / "gateway_audit.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def registry_view(self) -> list[dict]:
        from ..mcp.servers import describe
        meta = {f"{t['server']}.{t['name']}": t for t in describe()}
        out = []
        for k, e in self.registry.items():
            score, level = e.risk
            m = meta.get(k, {})
            out.append({"tool": k, "scopes": " ".join(sorted(e.scopes)), "risk": level, "score": score,
                        "approval": "사람 승인 토큰" if level == "high" else ("기록" if level == "medium" else "자동"),
                        "open_world": e.open_world, "read_only": m.get("read_only", False), "enabled": e.enabled,
                        "description": m.get("description", ""), "note": e.note})
        return out


_gw: dict = {"g": None}


def gateway() -> Gateway:
    if _gw["g"] is None:
        _gw["g"] = Gateway()
    return _gw["g"]
