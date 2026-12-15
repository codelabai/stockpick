"""인가 서버: PKCE·OIDC·scope 상한·client_credentials·토큰 교환(OBO)·승인 토큰. (Day009~017)"""
import jwt
import pytest

from app.security import aserver
from app.security.tokens import TokenError, exchange, service_token, verify
from tests.conftest import mint, pkce_flow


def test_pkce_flow_and_reuse(as_client):
    v, r, t = pkce_flow(as_client)
    assert t.status_code == 200 and "id_token" in t.json()
    claims = jwt.decode(t.json()["id_token"], aserver.PUBLIC_KEY, algorithms=["RS256"], audience=aserver.DESK_CLIENT)
    assert claims["nonce"] == "n-1" and claims["role"] == "pb"


def test_wrong_verifier_and_scope_ceiling(as_client):
    _, _, t = pkce_flow(as_client, verifier="x" * 50)
    assert t.status_code == 200
    v, r, _ = pkce_flow(as_client, username="dawoon", scope="openid briefing:read run:create")
    assert r.status_code == 400 and r.json()["detail"]["error"] == "invalid_scope"


def test_client_credentials():
    tok = service_token()
    p, c = verify(tok)
    assert p.role == "service" and p.username == "svc:stockpick-scheduler" and "run:create" in p.scope


def test_exchange_agent_token_has_no_send():
    tok = exchange(mint("kim.pb"), "kb:public market:read portfolio:read compliance:check partner:delegate")
    p, c = verify(tok, audience=aserver.GATEWAY)
    assert "notify:send" not in p.scope and c["act"]["sub"] == "stockpick-api"
    with pytest.raises(TokenError):
        verify(tok)                                   # API(aud) 에서는 쓸 수 없다


@pytest.mark.parametrize("user,scope", [("dawoon", "kb:public"), ("park.comp", "kb:public"), ("kim.pb", "kb:internal"),
                                        ("kim.pb", "notify:send market:read")])
def test_exchange_denied(user, scope):
    with pytest.raises(TokenError):
        exchange(mint(user), scope)


def test_approval_token_binds_hash():
    with pytest.raises(TokenError):
        exchange(mint("kim.pb"), "notify:send")                       # 승인 정보 없음
    with pytest.raises(TokenError):
        exchange(mint("lee.analyst"), "notify:send", {"run_id": "R", "content_hash": "a" * 64})
    tok = exchange(mint("kim.pb"), "notify:send", {"run_id": "R1", "content_hash": "b" * 64})
    _, c = verify(tok, audience=aserver.GATEWAY)
    assert c["approval"] == {"run_id": "R1", "content_hash": "b" * 64, "by": "kim.pb", "level": "pb"} and c["exp"] - c["iat"] == 60


# ---------------------------------------------------------------- 상용형 로그인 보호 (Day010 제한 · Day012·013 입구 분리 · Day016 step-up · Day087)
@pytest.fixture()
def fresh_fails():
    aserver.FAILS.clear()
    yield
    aserver.FAILS.clear()


def test_entry_binding_customer_app_vs_desk(as_client, fresh_fails):
    """고객은 고객 앱으로만, 임직원은 편집국 콘솔로만 로그인한다(비밀번호가 맞아도 거부)."""
    _, r, _ = pkce_flow(as_client, username="kim.pb", client_id=aserver.APP_CLIENT)
    assert r.status_code == 403 and r.json()["detail"]["error"] == "access_denied"
    _, r, _ = pkce_flow(as_client, username="dawoon", scope="openid briefing:read", client_id=aserver.DESK_CLIENT)
    assert r.status_code == 403
    _, r, t = pkce_flow(as_client, username="dawoon", scope="openid briefing:read chat:ask")
    assert r.status_code == 302 and t.status_code == 200


def test_lockout_after_repeated_failures(as_client, fresh_fails):
    n = aserver.settings.login_max_fails
    for _ in range(n - 1):
        _, r, _ = pkce_flow(as_client, username="hong.pb", password="wrong")
        assert r.status_code == 401
    _, r, _ = pkce_flow(as_client, username="hong.pb", password="wrong")
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0       # n 번째 실패에서 잠긴다
    _, r, _ = pkce_flow(as_client, username="hong.pb")                       # 잠긴 동안은 맞는 비밀번호도 거부
    assert r.status_code == 429
    aserver.FAILS["hong.pb"]["until"] = 0                                     # 잠금 시간이 지나면
    _, r, _ = pkce_flow(as_client, username="hong.pb")
    assert r.status_code == 302


def test_success_resets_failure_count(as_client, fresh_fails):
    for _ in range(aserver.settings.login_max_fails - 1):
        pkce_flow(as_client, username="kim.pb", password="wrong")
    _, r, _ = pkce_flow(as_client, username="kim.pb")
    assert r.status_code == 302 and "kim.pb" not in aserver.FAILS
    _, r, _ = pkce_flow(as_client, username="kim.pb", password="wrong")
    assert r.status_code == 401                                              # 다시 1회부터 센다


def test_password_hash_salted_per_account():
    (s1, h1), (s2, h2) = aserver.CREDENTIALS["kim.pb"], aserver.CREDENTIALS["hong.pb"]
    assert s1 != s2 and h1 != h2                                             # 같은 비밀번호라도 해시가 다르다
    assert aserver.authenticate("kim.pb", aserver.settings.demo_password)["role"] == "pb"
    assert aserver.authenticate("nobody", aserver.settings.demo_password) is None


def test_step_up_token_is_short_lived_and_audited(as_client, fresh_fails):
    _, r, t = pkce_flow(as_client, username="choi.ops", scope="openid briefing:read ops:read run:create ops:admin")
    assert t.status_code == 200 and t.json()["expires_in"] == aserver.STEPUP_TTL
    c = jwt.decode(t.json()["access_token"], options={"verify_signature": False})
    assert c["exp"] - c["iat"] == aserver.STEPUP_TTL and "ops:admin" in c["scope"].split()
    pkce_flow(as_client, username="park.comp", password="wrong", scope="openid briefing:read")
    events = [(a["event"], a["user"]) for a in aserver.recent_audit(20)]
    assert ("step_up", "choi.ops") in events and ("login_failed", "park.comp") in events
    assert all("password" not in a for a in aserver.recent_audit(20))


def test_api_rejects_token_issued_to_other_entry(client, auth):
    u = aserver.USERS["kim.pb"]
    wrong = aserver.issue_token({"username": "kim.pb", **u}, aserver.APP_CLIENT, "openid briefing:read briefing:review")
    assert client.get("/runs", headers={"Authorization": f"Bearer {wrong}"}).status_code == 401
    assert client.get("/runs", headers=auth("kim.pb")).status_code == 200


def test_empty_scope_gets_role_default_login_scope(as_client, fresh_fails):
    """scope 를 비우면 역할별 기본 로그인 scope — 권한 상승 scope 는 들어가지 않는다."""
    _, r, t = pkce_flow(as_client, username="park.comp", scope="")
    assert t.status_code == 200
    assert set(t.json()["scope"].split()) == {"openid", "briefing:read", "briefing:review", "compliance:approve"}
