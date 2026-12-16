"""API: 인증 실패·권한 범위·승인 흐름·운영 콘솔·step-up·웹훅·SSE. (Day006~016, Day022)"""
import json

from app.security import aserver
from app.security.tokens import exchange


def test_health_and_prm(client):
    assert client.get("/health").json()["status"] == "ok"
    prm = client.get("/.well-known/oauth-protected-resource").json()
    assert prm["authorization_servers"] == [aserver.ISSUER]


def test_auth_failures(client, auth):
    r = client.get("/me")
    assert r.status_code == 401 and "resource_metadata" in r.headers["www-authenticate"]
    assert client.get("/me", headers={"Authorization": "Bearer abc.def.ghi"}).status_code == 401
    # Gateway 용 위임 토큰을 API 에 넣으면 aud 불일치로 막힌다(confused deputy)
    from tests.conftest import mint
    agent = exchange(mint("kim.pb"), "kb:public market:read")
    assert client.get("/me", headers={"Authorization": f"Bearer {agent}"}).status_code == 401


def test_customer_sees_only_own(client, auth):
    me = client.get("/me", headers=auth("dawoon")).json()
    assert me["customer_id"] == "C001" and me["max_class"] == "public"
    assert client.get("/portfolio", headers=auth("dawoon")).json()["customer_id"] == "C001"
    assert client.get("/runs", headers=auth("dawoon")).status_code == 403
    assert client.post("/runs", json={"customer_id": "C001"}, headers=auth("dawoon")).status_code == 403   # run:create 없음


def test_pb_run_scope_and_hidden_runs(client, auth):
    r = client.post("/runs", json={"customer_id": "C003"}, headers=auth("kim.pb"))
    assert r.status_code == 403                                   # 남의 고객
    v = client.post("/runs", json={"customer_id": "C003"}, headers=auth("hong.pb")).json()
    assert v["status"] == "pending_pb"
    assert client.get(f"/runs/{v['run_id']}", headers=auth("kim.pb")).status_code == 404   # 존재도 숨김
    assert all(r["customer_id"] in ("C001", "C002") for r in client.get("/runs", headers=auth("kim.pb")).json()["runs"])
    d = client.post(f"/runs/{v['run_id']}/decision", json={"action": "approve"}, headers=auth("hong.pb")).json()
    assert d["status"] == "published"
    feed = client.get("/feed", headers=auth("jaehee")).json()["items"]
    assert feed and feed[0]["run_id"] == v["run_id"] and feed[0]["approved_by"] == "hong.pb"
    assert client.get("/feed", headers=auth("dawoon")).json()["items"] == [] or \
        all(f["customer_id"] == "C001" for f in client.get("/feed", headers=auth("dawoon")).json()["items"])
    fb = client.post("/feedback", json={"run_id": v["run_id"], "score": 1, "comment": "읽기 쉬워요"}, headers=auth("jaehee"))
    assert fb.status_code == 200
    assert client.post("/feedback", json={"run_id": v["run_id"], "score": 1}, headers=auth("dawoon")).status_code == 404


def test_ops_requires_scope_and_stepup(client, auth):
    assert client.get("/ops/overview", headers=auth("kim.pb")).status_code == 403
    ov = client.get("/ops/overview", headers=auth("choi.ops")).json()
    assert "cost" in ov and "otel" in ov
    r = client.post("/ops/a2a/mode", json={"mode": "poll"}, headers=auth("choi.ops"))
    assert r.status_code == 403 and 'scope="' in r.headers["www-authenticate"] and "ops:admin" in r.headers["www-authenticate"]
    up = auth("choi.ops", "openid briefing:read ops:read run:create ops:admin")
    assert client.post("/ops/a2a/mode", json={"mode": "stream"}, headers=up).json()["mode"] == "stream"
    gw = client.get("/ops/gateway", headers=auth("choi.ops")).json()
    assert {m["decision"] for m in gw["marketplace"]} == {"격리", "등록 가능"}
    assert all(v["status"] == "trusted" for v in gw["attestation"].values())
    a2a = client.get("/ops/a2a", headers=auth("choi.ops")).json()
    assert a2a["card"]["protocol"] == "1.0" and a2a["breaker"] == "closed"
    assert client.get("/ops/graph", headers=auth("choi.ops")).json()["nodes"][0] == "plan"


def test_audit_stepup(client, auth):
    assert client.get("/audit", headers=auth("park.comp")).status_code == 403
    r = client.get("/audit", headers=auth("park.comp", "openid briefing:read briefing:review compliance:approve audit:read"))
    assert r.status_code == 200 and "decisions" in r.json()


def test_webhook_signature(client):
    from app.a2a.client import WEBHOOK_SECRET
    import hashlib, hmac
    body = {"id": "t1", "status": {"state": "completed"}, "artifacts": []}
    raw = json.dumps(body, sort_keys=True, ensure_ascii=False).encode()
    good = hmac.new(WEBHOOK_SECRET.encode(), raw, hashlib.sha256).hexdigest()
    assert client.post("/a2a/webhook", content=raw, headers={"X-A2A-Signature": "0" * 64}).status_code == 401
    assert client.post("/a2a/webhook", content=raw, headers={"X-A2A-Signature": good}).status_code == 200


def test_sse_stream(client, auth):
    with client.stream("POST", "/runs/stream", json={"customer_id": "C004"}, headers=auth("hong.pb")) as r:
        events = [json.loads(l[6:]) for l in r.iter_lines() if l.startswith("data: ")]
    nodes = [e["node"] for e in events if e["event"] == "node"]
    assert nodes[0] == "plan" and "writer" in nodes and "critic" in nodes and events[-1]["event"] == "done"


def test_chat_and_public(client, auth):
    a = client.post("/chat", json={"question": "누리배터리 지금 사도 돼?"}, headers=auth("dawoon")).json()
    assert a["route"] == "policy"
    assert client.get("/public/overview").json()["customers"] == 4

def test_demo_reset(client, auth):
    """데모 초기화(보관 방식): 오늘 조간을 보관하고 발송분을 내린 뒤 아침 배치를 다시 돌린다 — 운영자 step-up(ops:admin) 필요."""
    from app.domain import customers
    plain = auth("choi.ops")  # ops:admin 없음 — step-up 전
    assert client.post("/ops/demo/reset", headers=plain).status_code == 403
    admin = auth("choi.ops", "openid briefing:read ops:read run:create ops:admin")
    r = client.post("/ops/demo/reset", headers=admin)
    assert r.status_code == 200
    assert r.json()["archived"]["archived"] >= 1                              # 지우지 않고 보관
    assert len(r.json()["batch"]) == len(customers())                         # 전 고객 조간을 다시 작성
    runs = client.get("/runs", headers=admin).json()["runs"]
    assert runs and all(x["status"] != "archived" for x in runs)              # 교정쇄에는 새 조간만(보관분은 숨김)
    assert client.get("/feed", headers=auth("dawoon")).json()["items"] == []  # 고객 앱 피드는 비어 있다(발송 전이라)

