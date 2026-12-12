"""인가 서버: PKCE·OIDC·scope 상한·client_credentials·토큰 교환(OBO)·승인 토큰. (Day009~017)"""
import jwt
import pytest

from app.security import aserver
from app.security.tokens import TokenError, exchange, service_token, verify
from tests.conftest import mint, pkce_flow


def test_pkce_flow_and_reuse(as_client):
    v, r, t = pkce_flow(as_client)
    assert t.status_code == 200 and "id_token" in t.json()
    claims = jwt.decode(t.json()["id_token"], aserver.PUBLIC_KEY, algorithms=["RS256"], audience=aserver.CLIENT_ID)
    assert claims["nonce"] == "n-1" and claims["role"] == "pb"


def test_wrong_verifier_and_scope_ceiling(as_client):
    _, _, t = pkce_flow(as_client, verifier="x" * 50)
    assert t.status_code == 200
    from app.security.pkce import make_verifier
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
