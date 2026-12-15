import os

# 테스트는 항상 모의 LLM 으로 — 환경에 키가 있어도 실제 모델을 부르지 않는다(결과가 결정적이어야 한다).
# DB 주소도 비운다 — .env 에 실제 Neon·Upstash 가 설정돼 있어도 테스트는 파일(SQLite)·메모리 백엔드로 돈다.
# load_dotenv 는 이미 있는 환경 변수를 덮지 않으므로, app 을 import 하기 전에 빈 값으로 고정한다.
for _k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "DATABASE_URL", "REDIS_URL"):
    os.environ[_k] = ""
import shutil
import tempfile

os.environ.setdefault("STOCK_TODAY", "2027-06-15")      # 기준일 고정 — 커밋된 data/raw(기준일 2027-06-15)를 쓴다. app import 전에 정한다
os.environ["STOCK_SCHEDULER"] = "0"
_STATE = tempfile.mkdtemp(prefix="stockpick-test-")
os.environ["STOCK_STATE_DIR"] = _STATE                  # 실행 원장·체크포인트·발송함은 임시 폴더에

from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from fastapi.testclient import TestClient
from jwt import PyJWK

from app.a2a import client as a2a_client
from app.a2a import partner
from app.security import aserver
from app.security.clients import client_for
from app.security.pkce import make_challenge, make_verifier
from app.security.tokens import inject_test_keys, use_as_client, verify

REDIRECT = aserver.REDIRECT
PB_SCOPE = "openid briefing:read briefing:review briefing:approve run:create chat:ask"
SCOPES = {"customer": "openid briefing:read chat:ask", "pb": PB_SCOPE,
          "compliance": "openid briefing:read briefing:review compliance:approve",
          "ops": "openid briefing:read ops:read run:create", "analyst": "openid briefing:read lake:read ops:read"}


@pytest.fixture(scope="session", autouse=True)
def wiring():
    """인가 서버·제휴사 에이전트를 프로세스 안(TestClient)으로 연결한다. 공개키만 심는다."""
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(aserver.PUBLIC_KEY, as_dict=True) | {"kid": aserver.KID, "use": "sig", "alg": "RS256"}
    inject_test_keys({aserver.KID: PyJWK.from_dict(jwk)})
    use_as_client(TestClient(aserver.app))
    a2a_client.TRANSPORT.update(http=TestClient(partner.app, base_url="http://testserver"), base="http://testserver")
    a2a_client.BREAKER.reset()
    yield
    shutil.rmtree(_STATE, ignore_errors=True)


@pytest.fixture(autouse=True)
def partner_ok():
    from app.gateway.gateway import gateway
    gateway()._counts.clear()
    partner.FAULTS["mode"] = "none"
    a2a_client.BREAKER.reset()
    yield
    partner.FAULTS["mode"] = "none"
    a2a_client.BREAKER.reset()


def mint(username: str, scope: str | None = None) -> str:
    u = aserver.USERS[username]
    return aserver.issue_token({"username": username, **u}, client_for(u["role"]), scope or SCOPES[u["role"]])


@pytest.fixture()
def who():
    """(Principal, 토큰) 을 만든다."""
    def _w(username: str, scope: str | None = None):
        t = mint(username, scope)
        p, _ = verify(t)
        return p, t
    return _w


@pytest.fixture(scope="session")
def client():
    from app.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def auth():
    from app.main import bucket
    bucket.reset()

    def _h(username: str, scope: str | None = None):
        return {"Authorization": f"Bearer {mint(username, scope)}"}
    return _h


@pytest.fixture(scope="session")
def as_client():
    return TestClient(aserver.app)


def pkce_flow(as_client, username="kim.pb", scope=PB_SCOPE, nonce="n-1", verifier=None, password=None, client_id=None, **over):
    v = verifier or make_verifier()
    client_id = client_id or client_for(aserver.USERS.get(username, {}).get("role", "customer"))
    data = {"response_type": "code", "client_id": client_id, "redirect_uri": REDIRECT, "state": "s",
            "code_challenge": make_challenge(v), "code_challenge_method": "S256", "scope": scope,
            "resource": aserver.RESOURCE, "username": username, "password": password or aserver.settings.demo_password, "nonce": nonce, **over}
    r = as_client.post("/authorize", data=data, follow_redirects=False)
    if r.status_code != 302:
        return v, r, None
    code = parse_qs(urlparse(r.headers["location"]).query)["code"][0]
    t = as_client.post("/token", data={"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT,
                                       "client_id": client_id, "code_verifier": v, "resource": aserver.RESOURCE})
    return v, r, t
