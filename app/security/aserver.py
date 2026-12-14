"""OAuth 2.1 인가 서버 + OIDC + 토큰 교환. (Day009 PKCE, Day010 OIDC, Day012 Resource Indicator, Day016 step-up, Day017 OBO)

실행: uvicorn app.security.aserver:app --port 8041

발급하는 토큰 세 종류
1) 사용자 토큰 (authorization_code + PKCE S256): 화면 → 리소스 API(aud=API). 고객·임직원 공통
2) 서비스 토큰 (client_credentials): 아침 배치 스케줄러 → API. 사람 없이 도는 작업의 주체를 분리한다
3) 위임 토큰 (token-exchange, RFC 8693 — OBO): API 가 사용자/서비스 토큰을 내고 Gateway(aud=Gateway)용 토큰을 받는다
   - 에이전트 토큰: 브리핑 작성에 필요한 Tool scope 만(kb:public market:read portfolio:read compliance:check partner:delegate)
     발송(notify:send)은 절대 들어가지 않는다 → 프롬프트 인젝션으로 '바로 보내'를 유도해도 Gateway 가 막는다
   - 승인 토큰: PB·준법감시인이 승인한 순간 60초짜리 notify:send 토큰을 받는다. 토큰 안에 승인한 브리핑의 내용 해시가 들어가
     승인 뒤 한 글자라도 바뀐 브리핑은 발송되지 않는다(브리핑 기준 제5조 '승인 뒤 변경 시 무효')
scope 상한은 역할로 정한다. 아무리 넓게 요청해도 상한 밖은 발급되지 않는다.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from urllib.parse import urlencode

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, Form, HTTPException
from fastapi.responses import RedirectResponse

from ..config import settings
from . import pkce

ISSUER = settings.as_url
RESOURCE = settings.resource_uri
GATEWAY = settings.gateway_aud
CLIENT_ID = "stockpick-web"
REDIRECT = "http://localhost:8501/callback"
CLIENTS = {CLIENT_ID: {"redirect_uris": {REDIRECT}}}
# 기밀 클라이언트(서버끼리). 비밀값은 해시만 보관한다(Day087 API Key 원칙). 데모 값은 환경변수로 바꿀 수 있다.
_SALT = b"stockpick-demo-salt"


def _h(v: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", v.encode(), _SALT, 100_000).hex()


SERVICE_SECRET = "scheduler-demo-secret"
API_SECRET = "api-demo-secret"
SERVICES = {
    "stockpick-scheduler": {"secret": _h(SERVICE_SECRET), "scopes": {"run:create", "ops:read"}},
    "stockpick-api": {"secret": _h(API_SECRET), "scopes": set()},   # 토큰 교환만 하는 클라이언트
}

AGENT_SCOPES = {"kb:public", "market:read", "portfolio:read", "compliance:check", "partner:delegate"}
SCOPE_CEILING = {
    "customer": {"openid", "briefing:read", "chat:ask"},
    "pb": {"openid", "briefing:read", "briefing:review", "briefing:approve", "run:create", "chat:ask"},
    "compliance": {"openid", "briefing:read", "briefing:review", "compliance:approve", "audit:read"},
    "ops": {"openid", "briefing:read", "ops:read", "run:create", "ops:admin"},
    "analyst": {"openid", "briefing:read", "lake:read", "ops:read"},
}
STEP_UP = {"ops:admin", "audit:read"}           # 로그인 때는 받지 않고 필요할 때 다시 요청(Day016)
# 위임 상한: 어떤 주체가 Gateway 용으로 무엇을 받을 수 있나
DELEGATION = {"pb": AGENT_SCOPES, "ops": AGENT_SCOPES, "service": AGENT_SCOPES}
APPROVAL_ROLES = {"pb": "briefing:approve", "compliance": "compliance:approve"}

CODE_TTL, TOKEN_TTL, ID_TTL, AGENT_TTL, APPROVAL_TTL = 60, 3600, 600, 900, 60

PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PUBLIC_KEY = PRIVATE_KEY.public_key()
KID = "stockpick-key-1"

app = FastAPI(title="STOCKPICK Authorization Server")
CODES: dict[str, dict] = {}


def hash_pw(pw: str) -> str:
    return _h(pw)


# 시연 계정(비밀번호 demo1234). 계정 원장은 인가 서버만 가진다.
USERS = {
    "dawoon": {"name": "정다운", "role": "customer", "customer_id": "C001"},
    "nuri": {"name": "강누리", "role": "customer", "customer_id": "C002"},
    "jaehee": {"name": "윤재희", "role": "customer", "customer_id": "C003"},
    "haneul": {"name": "서하늘", "role": "customer", "customer_id": "C004"},
    "kim.pb": {"name": "김모란", "role": "pb", "title": "강남PB센터 PB"},
    "hong.pb": {"name": "홍기흥", "role": "pb", "title": "강남PB센터 수석PB"},
    "park.comp": {"name": "박미금", "role": "compliance", "title": "준법감시인"},
    "choi.ops": {"name": "최강남", "role": "ops", "title": "AI플랫폼팀 운영"},
    "lee.analyst": {"name": "이오리", "role": "analyst", "title": "리서치센터 애널리스트"},
}
_PW = hash_pw("demo1234")
ATTRS = ("name", "role", "customer_id", "title")


def authenticate(username: str, password: str) -> dict | None:
    rec = USERS.get(username)
    if rec and hmac.compare_digest(_PW, hash_pw(password)):
        return {"username": username, **rec}
    return None


def oauth_error(error: str, desc: str, status: int = 400):
    raise HTTPException(status, {"error": error, "error_description": desc})


@app.get("/.well-known/oauth-authorization-server")
@app.get("/.well-known/openid-configuration")
def metadata() -> dict:
    return {"issuer": ISSUER, "authorization_endpoint": f"{ISSUER}/authorize", "token_endpoint": f"{ISSUER}/token",
            "jwks_uri": f"{ISSUER}/jwks.json", "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "client_credentials", "urn:ietf:params:oauth:grant-type:token-exchange"],
            "code_challenge_methods_supported": ["S256"], "id_token_signing_alg_values_supported": ["RS256"]}


@app.post("/authorize")
def authorize(response_type: str = Form(), client_id: str = Form(), redirect_uri: str = Form(),
              code_challenge: str = Form(), state: str = Form(), username: str = Form(), password: str = Form(),
              code_challenge_method: str = Form("S256"), scope: str = Form("openid briefing:read"),
              resource: str = Form(""), nonce: str = Form("")):
    client = CLIENTS.get(client_id)
    if not client:
        oauth_error("invalid_client", "등록되지 않은 클라이언트")
    if redirect_uri not in client["redirect_uris"]:
        oauth_error("invalid_request", "redirect_uri 불일치")
    if response_type != "code":
        oauth_error("unsupported_response_type", "OAuth 2.1 은 code 만 지원")
    if code_challenge_method != "S256":
        oauth_error("invalid_request", "PKCE 는 S256 만 허용")
    if resource and resource != RESOURCE:
        oauth_error("invalid_target", f"등록되지 않은 리소스: {resource}")
    user = authenticate(username, password)
    if not user:
        oauth_error("access_denied", "아이디 또는 비밀번호가 올바르지 않습니다", 401)
    requested = set(scope.split())
    allowed = SCOPE_CEILING[user["role"]]
    if not requested <= allowed:
        oauth_error("invalid_scope", f"역할에 허용되지 않은 scope: {' '.join(sorted(requested - allowed))}")
    code = secrets.token_urlsafe(24)
    CODES[code] = {"client_id": client_id, "redirect_uri": redirect_uri, "challenge": code_challenge, "nonce": nonce,
                   "scope": " ".join(sorted(requested)), "user": user, "exp": time.time() + CODE_TTL}
    return RedirectResponse(f"{redirect_uri}?{urlencode({'code': code, 'state': state})}", status_code=302)


def _sign(claims: dict) -> str:
    return jwt.encode(claims, PRIVATE_KEY, algorithm="RS256", headers={"kid": KID})


def issue_token(user: dict, client_id: str, scope: str, aud: str = RESOURCE, ttl: int = TOKEN_TTL, **extra) -> str:
    now = int(time.time())
    claims = {"iss": ISSUER, "sub": user["username"], **{k: user[k] for k in ATTRS if k in user},
              "client_id": client_id, "scope": scope, "aud": aud, "iat": now, "exp": now + ttl, "jti": secrets.token_hex(8)}
    return _sign(claims | extra)


def issue_id_token(user: dict, client_id: str, nonce: str) -> str:
    now = int(time.time())
    return _sign({"iss": ISSUER, "sub": user["username"], "aud": client_id, "nonce": nonce, "name": user["name"],
                  "role": user["role"], "iat": now, "auth_time": now, "exp": now + ID_TTL})


def _client_ok(client_id: str, client_secret: str) -> dict:
    svc = SERVICES.get(client_id)
    if not svc or not hmac.compare_digest(svc["secret"], _h(client_secret)):
        oauth_error("invalid_client", "클라이언트 인증 실패", 401)
    return svc


def _decode_subject(token: str) -> dict:
    try:
        return jwt.decode(token, PUBLIC_KEY, algorithms=["RS256"], audience=RESOURCE, issuer=ISSUER)
    except jwt.InvalidTokenError as e:
        oauth_error("invalid_grant", f"subject_token 검증 실패: {type(e).__name__}")


@app.post("/token")
def token(grant_type: str = Form(), code: str = Form(""), redirect_uri: str = Form(""), client_id: str = Form(""),
          code_verifier: str = Form(""), resource: str = Form(""), client_secret: str = Form(""), scope: str = Form(""),
          subject_token: str = Form(""), audience: str = Form(""), approval: str = Form("")) -> dict:
    if grant_type == "authorization_code":
        if resource and resource != RESOURCE:
            oauth_error("invalid_target", f"등록되지 않은 리소스: {resource}")
        info = CODES.pop(code, None)   # 꺼내는 순간 삭제 — 1회용
        if not info or info["exp"] < time.time():
            oauth_error("invalid_grant", "없거나 만료되었거나 이미 사용된 코드")
        if info["client_id"] != client_id or info["redirect_uri"] != redirect_uri:
            oauth_error("invalid_grant", "client_id 또는 redirect_uri 불일치")
        if not pkce.verify(code_verifier, info["challenge"]):
            oauth_error("invalid_grant", "PKCE 검증 실패")
        out = {"access_token": issue_token(info["user"], client_id, info["scope"]), "token_type": "Bearer",
               "expires_in": TOKEN_TTL, "scope": info["scope"]}
        if "openid" in info["scope"].split():
            out["id_token"] = issue_id_token(info["user"], client_id, info["nonce"])
        return out

    if grant_type == "client_credentials":
        svc = _client_ok(client_id, client_secret)
        requested = set(scope.split()) or svc["scopes"]
        if not requested <= svc["scopes"]:
            oauth_error("invalid_scope", f"서비스에 허용되지 않은 scope: {' '.join(sorted(requested - svc['scopes']))}")
        user = {"username": f"svc:{client_id}", "name": "아침 배치", "role": "service"}
        return {"access_token": issue_token(user, client_id, " ".join(sorted(requested))), "token_type": "Bearer",
                "expires_in": TOKEN_TTL, "scope": " ".join(sorted(requested))}

    if grant_type == "urn:ietf:params:oauth:grant-type:token-exchange":
        _client_ok(client_id, client_secret)              # 교환은 등록된 서버(API)만 요청할 수 있다
        if audience != GATEWAY:
            oauth_error("invalid_target", f"교환 대상이 아닌 audience: {audience}")
        sub = _decode_subject(subject_token)
        role = sub.get("role", "")
        requested = set(scope.split())
        user = {"username": sub["sub"], **{k: sub[k] for k in ATTRS if k in sub}}
        act = {"sub": client_id}                          # 누가 대신 요청했나(actor) — 감사 로그에 남는다
        if requested == {"notify:send"}:                  # 승인 토큰
            need = APPROVAL_ROLES.get(role)
            if not need or need not in sub.get("scope", "").split():
                oauth_error("invalid_scope", "발송 승인 권한이 없는 사용자입니다")
            try:
                appr = json.loads(approval)
                assert appr["run_id"] and len(appr["content_hash"]) == 64
            except Exception:
                oauth_error("invalid_request", "승인 정보(run_id·content_hash)가 필요합니다")
            tok = issue_token(user, client_id, "notify:send", aud=GATEWAY, ttl=APPROVAL_TTL, act=act,
                              approval={"run_id": appr["run_id"], "content_hash": appr["content_hash"], "by": sub["sub"],
                                        "level": role})
            return {"access_token": tok, "issued_token_type": "urn:ietf:params:oauth:token-type:access_token",
                    "token_type": "Bearer", "expires_in": APPROVAL_TTL, "scope": "notify:send"}
        ceiling = DELEGATION.get(role, set())
        if not requested or not requested <= ceiling:
            oauth_error("invalid_scope", f"위임할 수 없는 scope: {' '.join(sorted(requested - ceiling)) or '(없음)'}")
        tok = issue_token(user, client_id, " ".join(sorted(requested)), aud=GATEWAY, ttl=AGENT_TTL, act=act)
        return {"access_token": tok, "issued_token_type": "urn:ietf:params:oauth:token-type:access_token",
                "token_type": "Bearer", "expires_in": AGENT_TTL, "scope": " ".join(sorted(requested))}

    oauth_error("unsupported_grant_type", f"지원하지 않는 grant_type: {grant_type}")


@app.get("/jwks.json")
def jwks() -> dict:
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(PUBLIC_KEY, as_dict=True) | {"kid": KID, "use": "sig", "alg": "RS256"}
    return {"keys": [jwk]}


def _boot_build() -> str:
    try:
        from ..buildsig import code_hash
        return code_hash()
    except Exception:
        return ""


BUILD = _boot_build()  # 기동 시점의 코드 해시(요청마다 계산하면 옛 프로세스가 새 해시를 보고한다)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "issuer": ISSUER, "build": BUILD}


def principal(username: str, scope: str = ""):
    from ..domain import Principal
    u = USERS[username]
    return Principal(username, u["name"], u["role"], u.get("customer_id", ""), frozenset(scope.split()))
