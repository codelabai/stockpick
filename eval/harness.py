"""평가용 실행 환경: 기준일 고정 데이터 + 임시 상태 폴더 + 프로세스 내 인가 서버·제휴사 에이전트.

평가는 실제 서비스와 같은 코드 경로(토큰 교환 → Gateway → MCP → A2A → LangGraph)를 돈다.
다른 점은 HTTP 대신 같은 프로세스 안의 앱(TestClient)으로 연결한다는 것뿐이다.
"""
from __future__ import annotations

import os
import tempfile

os.environ.setdefault("STOCK_TODAY", "2027-06-15")
os.environ["STOCK_SCHEDULER"] = "0"
if not os.environ.get("STOCK_STATE_DIR"):
    os.environ["STOCK_STATE_DIR"] = tempfile.mkdtemp(prefix="stockpick-eval-")


def wire() -> None:
    import jwt
    from fastapi.testclient import TestClient
    from jwt import PyJWK

    from app.a2a import client as a2a_client
    from app.a2a import partner
    from app.security import aserver
    from app.security.tokens import inject_test_keys, use_as_client
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(aserver.PUBLIC_KEY, as_dict=True) | {"kid": aserver.KID, "use": "sig", "alg": "RS256"}
    inject_test_keys({aserver.KID: PyJWK.from_dict(jwk)})
    use_as_client(TestClient(aserver.app))
    a2a_client.TRANSPORT.update(http=TestClient(partner.app, base_url="http://testserver"), base="http://testserver")


SCOPES = {"customer": "openid briefing:read chat:ask",
          "pb": "openid briefing:read briefing:review briefing:approve run:create chat:ask",
          "compliance": "openid briefing:read briefing:review compliance:approve",
          "ops": "openid briefing:read ops:read run:create", "analyst": "openid briefing:read lake:read ops:read"}


def who(username: str, scope: str | None = None):
    from app.security import aserver
    from app.security.clients import client_for
    from app.security.tokens import verify
    u = aserver.USERS[username]
    t = aserver.issue_token({"username": username, **u}, client_for(u["role"]), scope or SCOPES[u["role"]])
    p, _ = verify(t)
    return p, t
