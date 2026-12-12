"""A2A: 카드 서명·버전 협상·전달 방식·재시도·서킷 브레이커·웹훅·테넌트 분리. (Day072~077)"""
import hashlib
import hmac
import json

from fastapi.testclient import TestClient

from app.a2a import partner
from app.a2a.card import derive_key, negotiate, sign_card, verify_card
from app.a2a.client import TRUSTED_KEYS, A2AClient, CircuitBreaker, verify_webhook

TC = TestClient(partner.app, base_url="http://testserver")


def cli(**kw):
    return A2AClient(base_url="http://testserver", http=TC, sleep=lambda s: None, breaker=CircuitBreaker(), **kw)


def test_card_verified_against_pinned_key():
    raw = TC.get("/.well-known/agent-card.json").json()
    assert verify_card(raw, TRUSTED_KEYS) == (True, "신뢰")
    impostor = sign_card({k: v for k, v in raw.items() if k != "signatures"}, derive_key("attacker"), raw["signatures"][0]["kid"])
    assert verify_card(impostor, TRUSTED_KEYS)[1] == "서명 검증 실패"        # 같은 kid, 다른 키 → 거부
    assert negotiate(["1.0", "0.3"], ["0.3"]) == "0.3" and negotiate(["1.0"], ["2.0"]) is None


def test_stream_and_poll():
    for mode in ("stream", "poll"):
        r = cli().delegate(["반도체", "건설"], "2027-06-15", mode=mode)
        assert r["status"] == "completed" and r["events"][-1] == "completed"
        assert {o["sector"] for o in r["outlooks"]} == {"반도체", "건설"}


def test_tampered_and_unsigned_card_rejected():
    for mode in ("tampered_card", "bad_card"):
        partner.FAULTS["mode"] = mode
        r = cli().delegate(["반도체"], "2027-06-15")
        assert r["status"] == "rejected" and r["attempts"] == 1          # 영구 오류는 재시도하지 않는다


def test_retry_then_circuit_opens():
    partner.FAULTS["mode"] = "error503"
    b = CircuitBreaker(threshold=2, cooldown=60)
    c = A2AClient(base_url="http://testserver", http=TC, sleep=lambda s: None, breaker=b)
    r1 = c.delegate(["반도체"], "2027-06-15")
    assert r1["status"] == "failed" and r1["waits"] == [0.2, 0.4]
    c.delegate(["반도체"], "2027-06-15")
    assert b.state() == "open"
    partner.FAULTS["mode"] = "none"
    assert c.delegate(["반도체"], "2027-06-15")["status"] == "circuit_open"   # 쿨다운 동안 호출하지 않음
    assert b.state(now=b.opened_at + 61) == "half_open"


def test_tenant_isolation():
    t = TC.post("/a2a", json={"jsonrpc": "2.0", "id": 1, "method": "message/send",
                              "params": {"message": {"parts": [{"kind": "data", "data": {"sectors": ["반도체"], "as_of": "x"}}]}}},
                headers={"X-API-Key": partner.TENANT_KEY}).json()["result"]
    other = TC.post("/a2a", json={"jsonrpc": "2.0", "id": 2, "method": "tasks/get", "params": {"id": t["id"]}},
                    headers={"X-API-Key": "gi-live-other-000000"})
    assert other.status_code == 404                                          # 남의 task 는 '없음'
    assert TC.post("/a2a", json={}, headers={"X-API-Key": "nope"}).status_code == 401


def test_webhook_hmac():
    body = {"id": "t", "status": {"state": "completed"}, "artifacts": []}
    raw = json.dumps(body, sort_keys=True, ensure_ascii=False).encode()
    sig = hmac.new(b"whsec-hanbit-demo", raw, hashlib.sha256).hexdigest()
    assert verify_webhook(raw, sig) and not verify_webhook(raw, sig[:-1] + ("1" if sig[-1] == "0" else "0"))


def test_only_sectors_leave_the_company():
    partner.TASKS.clear()
    cli().delegate(["반도체"], "2027-06-15", mode="poll")
    sent = list(partner.TASKS.values())[0]["input"]
    assert set(sent) == {"sectors", "as_of"}                                 # 고객 정보는 회사 밖으로 나가지 않는다
