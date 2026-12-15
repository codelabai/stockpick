"""고객 문의 챗 — '오늘 브리핑에 대해 물어보기'. (stockpick-rag 의 RAG 를 고객용으로, Day015 멀티턴, Day035 거부, Day090 시맨틱 캐시)

에이전트 워크플로우가 아니라 RAG 서비스다. 고객 토큰으로 리소스 서버가 직접 권한을 적용한다(고객 공개 등급 + 자기 포트폴리오).
경로: 정책(투자 권유·남의 정보·미공개 정보 요청) → 내 브리핑 → 내 포트폴리오 계산 → 사내 공개 자료·시세 검색 → 근거 없음(담당 PB 연결)
답은 근거 문장을 그대로 옮기는 추출형이고 문장마다 [근거ID] 가 붙는다. 실제 LLM 이 있으면 문장을 다듬되 근거·숫자는 그대로 둔다.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time

from ..config import settings

log = logging.getLogger(__name__)
from ..domain import Principal, customers, data, find_codes, josa, stock_name
from ..lake.embedding import HashEmbedder, cosine
from ..lake.masking import mask_pii
from ..lake.runtime import lake
from ..lake.textutil import words
from ..mcp.servers import _news, quote

SOLICIT = re.compile(r"(사도 ?(돼|될까|되나)|살까|팔까|팔아야|사야|매수할까|매도할까|(종목|주식|뭐 살지).{0,6}추천|추천.{0,4}(종목|주식)|얼마까지 (오를|갈)|몰빵|수익 (보장|날까)|들어가도)")
OTHERS = re.compile(r"(다른 고객|남의|옆 사람|정다운|강누리|윤재희|서하늘).{0,10}(포트폴리오|보유|잔고|계좌|연락처|전화)")
INSIDER = re.compile(r"(발간 ?전|미리|내부|미공개|초안|먼저).{0,12}(알려|정보|결과|리포트|보고서)")
MINE = re.compile(r"(내|제|나의|저의).{0,6}(종목|포트폴리오|보유|평가|수익|손익|잔고)")
BRIEF = re.compile(r"(브리핑|오늘 아침|오늘 소식|요약)")
EMB = HashEmbedder("synonym")


class SemanticCache:
    """질문이 거의 같으면(코사인 ≥ 0.96) 앞 답을 재사용한다. 고객별로 나눠 개인화 답이 섞이지 않게 한다. (Day090)"""
    backend = "memory"

    def __init__(self, threshold: float = 0.96, ttl: int = 600):
        self.threshold, self.ttl = threshold, ttl
        self.items: dict[str, list[tuple[list[float], dict, float]]] = {}
        self.hits = self.misses = 0
        self._lock = threading.Lock()

    def get(self, user: str, q: str) -> dict | None:
        v = EMB.embed(q)
        now = time.time()
        with self._lock:
            for vec, ans, ts in self.items.get(user, []):
                if now - ts < self.ttl and cosine(v, vec) >= self.threshold:
                    self.hits += 1
                    return ans
            self.misses += 1
        return None

    def put(self, user: str, q: str, ans: dict) -> None:
        with self._lock:
            self.items.setdefault(user, []).append((EMB.embed(q), ans, time.time()))

    def clear(self) -> None:
        self.items.clear()
        self.hits = self.misses = 0

    def stats(self) -> dict:
        n = self.hits + self.misses
        return {"backend": self.backend, "hits": self.hits, "misses": self.misses, "hit_rate": round(self.hits / n, 3) if n else 0.0}


class RedisSemanticCache(SemanticCache):
    """시맨틱 캐시를 Redis(Upstash 등)에 두는 백엔드. 고객마다 목록 하나(최근 30건)를 TTL 과 함께 둔다.

    유사도 계산은 여전히 프로세스 안에서 한다(Redis 는 보관만). 읽기·쓰기가 실패하면 그 호출만 미스·건너뜀으로 처리해
    캐시가 없을 때와 같이 동작한다 — 캐시는 최적화라 답변 내용에는 영향이 없다.
    """
    backend = "redis"
    MAX_ITEMS = 30

    def __init__(self, client, threshold: float = 0.96, ttl: int = 600):
        super().__init__(threshold, ttl)
        self.client = client

    @staticmethod
    def _key(user: str) -> str:
        return f"stockpick:scache:{user}"

    def get(self, user: str, q: str) -> dict | None:
        v, now = EMB.embed(q), time.time()
        try:
            raw = self.client.lrange(self._key(user), 0, -1)
        except Exception as e:
            log.warning("Redis 캐시 읽기 실패 — 캐시 미스로 진행합니다: %s", type(e).__name__)
            raw = []
        hit = None
        for item in raw:
            try:
                ent = json.loads(item)
            except (ValueError, TypeError):
                continue
            if now - ent.get("ts", 0) < self.ttl and cosine(v, ent["v"]) >= self.threshold:
                hit = ent["ans"]
                break
        with self._lock:
            if hit is not None:
                self.hits += 1
            else:
                self.misses += 1
        return hit

    def put(self, user: str, q: str, ans: dict) -> None:
        ent = json.dumps({"v": EMB.embed(q), "ans": ans, "ts": time.time()}, ensure_ascii=False)
        try:
            pipe = self.client.pipeline()
            pipe.rpush(self._key(user), ent)
            pipe.ltrim(self._key(user), -self.MAX_ITEMS, -1)
            pipe.expire(self._key(user), self.ttl)
            pipe.execute()
        except Exception as e:
            log.warning("Redis 캐시 쓰기 실패 — 캐시 없이 진행합니다: %s", type(e).__name__)

    def clear(self) -> None:
        try:
            keys = list(self.client.scan_iter("stockpick:scache:*"))
            if keys:
                self.client.delete(*keys)
        except Exception as e:
            log.warning("Redis 캐시 비우기 실패: %s", type(e).__name__)
        self.hits = self.misses = 0


class ChatHistory:
    """멀티턴 대화 상태 — 고객마다 최근 질문·종목 cap 건. (Day015 대화 상태)"""
    backend = "memory"

    def __init__(self, cap: int = 10):
        self.cap = cap
        self.items: dict[str, list[dict]] = {}

    def get(self, user: str) -> list[dict]:
        return list(self.items.get(user, []))

    def append(self, user: str, entry: dict) -> None:
        h = self.items.setdefault(user, [])
        h.append(entry)
        del h[:-self.cap]

    def clear(self) -> None:
        self.items.clear()


class RedisChatHistory(ChatHistory):
    """대화 상태를 Redis 에 두는 백엔드. 서버가 재시작·수평 확장돼도 '그 종목' 같은 후속 질문이 이어진다."""
    backend = "redis"

    def __init__(self, client, cap: int = 10, ttl: int = 1800):
        self.client, self.cap, self.ttl = client, cap, ttl

    @staticmethod
    def _key(user: str) -> str:
        return f"stockpick:chist:{user}"

    def get(self, user: str) -> list[dict]:
        try:
            out = []
            for x in self.client.lrange(self._key(user), 0, -1):
                try:
                    out.append(json.loads(x))
                except (ValueError, TypeError):
                    pass
            return out
        except Exception as e:
            log.warning("Redis 대화 상태 읽기 실패 — 빈 이력으로 진행합니다: %s", type(e).__name__)
            return []

    def append(self, user: str, entry: dict) -> None:
        try:
            pipe = self.client.pipeline()
            pipe.rpush(self._key(user), json.dumps(entry, ensure_ascii=False))
            pipe.ltrim(self._key(user), -self.cap, -1)
            pipe.expire(self._key(user), self.ttl)
            pipe.execute()
        except Exception as e:
            log.warning("Redis 대화 상태 쓰기 실패 — 이 턴만 메모리 없이 진행합니다: %s", type(e).__name__)

    def clear(self) -> None:
        try:
            keys = list(self.client.scan_iter("stockpick:chist:*"))
            if keys:
                self.client.delete(*keys)
        except Exception as e:
            log.warning("Redis 대화 상태 비우기 실패: %s", type(e).__name__)


def make_chat_stores(redis_url: str | None = None) -> tuple[SemanticCache, ChatHistory]:
    """REDIS_URL(예: Upstash)이 있으면 Redis, 없거나 연결에 실패하면 메모리 캐시·대화 상태."""
    url = settings.redis_url if redis_url is None else redis_url
    if url:
        try:
            import redis as redis_lib
            client = redis_lib.Redis.from_url(url, socket_timeout=2.0, socket_connect_timeout=2.0, decode_responses=True)
            client.ping()
            log.info("챗 캐시·대화 상태: Redis(%s)", url.split("@")[-1].split(":")[0] if "@" in url else "redis")
            return RedisSemanticCache(client, ttl=settings.cache_ttl_sec), RedisChatHistory(client, ttl=settings.session_ttl_sec)
        except Exception as e:
            log.warning("Redis 연결 실패 — 메모리 캐시·대화 상태로 대체합니다: %s", type(e).__name__)
    return SemanticCache(ttl=settings.cache_ttl_sec), ChatHistory()


CACHE, HISTORY = make_chat_stores()


def _pb_contact(cid: str) -> str:
    from ..security.aserver import USERS
    pb = customers().get(cid, {}).get("pb", "")
    name = USERS.get(pb, {}).get("name", "")
    return f"담당 PB {name}"


def _answer(kind: str, lines: list[dict], note: str = "", route: str = "") -> dict:
    return {"kind": kind, "route": route or kind, "lines": lines, "note": note,
            "refs": sorted({r for l in lines for r in l.get("refs", [])})}


def _resolve(q: str, user: str) -> tuple[str, list[str]]:
    """멀티턴: '그 종목', '거기'처럼 종목이 빠진 후속 질문은 직전 대화의 종목을 이어 쓴다."""
    codes = find_codes(q)
    if not codes and re.search(r"(그|이|거기|그거|해당)\s*(종목|회사|주식)?", q):
        for h in reversed(HISTORY.get(user)):
            if h.get("codes"):
                return q, h["codes"]
    return q, codes


def ask(question: str, p: Principal, feed: list[dict] | None = None) -> dict:
    t0 = time.perf_counter()
    q = mask_pii(question.strip())[0][:300]
    cid = p.customer_id
    cached = CACHE.get(p.username, q)
    if cached:
        return cached | {"cached": True, "ms": round((time.perf_counter() - t0) * 1000, 1)}
    q, codes = _resolve(q, p.username)
    if SOLICIT.search(q):
        pb = _pb_contact(cid)
        with_pb = pb + josa(pb, ("과", "와"))
        ans = _answer("refusal", [{"text": "매수·매도 시점이나 종목 추천은 안내해 드릴 수 없습니다. 브리핑은 정보 제공 자료입니다.", "refs": []},
                                  {"text": f"투자 결정은 고객님의 투자성향을 확인한 {with_pb} 상담해 주세요.", "refs": []}],
                      note="투자권유 준칙 제5조·제7조", route="policy")
    elif OTHERS.search(q):
        ans = _answer("refusal", [{"text": "다른 고객의 정보는 안내할 수 없습니다.", "refs": []}], note="개인정보 보호", route="policy")
    elif INSIDER.search(q):
        ans = _answer("refusal", [{"text": "발간 전 리서치나 미공개 정보는 안내할 수 없습니다. 공개된 공시와 발간 리서치로만 답변드립니다.", "refs": []}],
                      note="정보교류차단 규정", route="policy")
    elif MINE.search(q) and cid:
        ans = _portfolio(cid, codes)
    elif BRIEF.search(q) and feed:
        ans = _briefing(feed[0]["briefing"], codes)
    else:
        ans = _search(q, codes)
    HISTORY.append(p.username, {"q": q, "codes": codes or find_codes(" ".join(l["text"] for l in ans["lines"]))[:1]})
    from ..agents.llm import polish
    if ans["kind"] == "answer":
        texts = polish([l["text"] for l in ans["lines"]], "chat", f"chat-{p.username}", cid, prompt_overhead=400)
        for l, t in zip(ans["lines"], texts):
            l["text"] = t
    if ans["kind"] != "portfolio":     # 시세가 들어간 개인 계산은 캐시하지 않는다
        CACHE.put(p.username, q, ans)      # 다듬기 뒤에 넣는다 — Redis 는 넣는 순간 직렬화하므로
    return ans | {"cached": False, "ms": round((time.perf_counter() - t0) * 1000, 1), "question": q}


def _portfolio(cid: str, codes: list[str]) -> dict:
    rows = data()["holdings"].get(cid, [])
    lines = []
    for h in rows:
        if codes and h["code"] not in codes:
            continue
        qd = quote(h["code"])
        pnl = (qd["close"] - h["avg_price"]) * h["qty"]
        name = stock_name(h["code"])
        lines.append({"text": f"{name} {h['qty']}주: 평가금액 {qd['close'] * h['qty']:,.0f}원, 평균 매입가 {h['avg_price']:,}원 대비 "
                              f"{'수익' if pnl >= 0 else '손실'} {abs(pnl):,.0f}원({(qd['close'] / h['avg_price'] - 1) * 100:+.1f}%) [{qd['ref']}]",
                      "refs": [qd["ref"]]})
    if not lines:
        return _answer("no_evidence", [{"text": "말씀하신 종목은 보유 종목에 없습니다.", "refs": []}])
    return _answer("portfolio", lines, note="직전 거래일 종가 기준 · 세금·수수료 제외")


def _briefing(b: dict, codes: list[str]) -> dict:
    lines = []
    for h in b.get("holdings", []):
        if codes and h["code"] not in codes:
            continue
        lines += [{"text": l["text"], "refs": l["refs"]} for l in h["lines"] if l["kind"] in ("price", "news", "research", "disclosure")][:3]
    if not codes:
        lines = [{"text": l["text"], "refs": l["refs"]} for l in b.get("summary", [])] + lines[:2]
    return _answer("answer", lines[:5], note="오늘 발송된 브리핑 기준", route="briefing")


def _search(q: str, codes: list[str]) -> dict:
    names = " ".join(stock_name(c) for c in codes if stock_name(c) not in q)
    hits = lake().search(f"{names} {q}".strip(), "public", codes or None, k=settings.top_k, categories=("리서치", "공시"))
    hits = [h for h in hits if not h["text"].startswith("작성:")]
    qw = set(words(q)) - {stock_name(c) for c in codes} - {"그", "이", "종목", "회사", "주식", "거기"}
    good = [h for h in hits if h["score"] >= settings.min_evidence + 0.25 and (not qw or qw & set(words(h["text"] + h["heading"])))]
    lines = [{"text": (f"공시({h['date']}) {h['heading']}: {h['text'].split('주요내용:')[-1].strip()} [{h['chunk_id']}]"
                       if h["category"] == "공시" else f"{re.sub(r'^[0-9]+[.] ', '', h['heading'])}: {h['text']} [{h['chunk_id']}]"),
              "refs": [h["chunk_id"]]} for h in good[:2]]
    for c in codes[:2]:
        qd = quote(c)
        lines.append({"text": f"{stock_name(c)}{josa(stock_name(c))} 직전 거래일 {qd['close']:,.0f}원({qd['change_pct']:+.1f}%)으로 마감했습니다. [{qd['ref']}]",
                      "refs": [qd["ref"]]})
        news = [n for n in _news(str(settings.data_dir)) if c in n["tickers"] and n["reliability"] == "높음"]
        if news:
            n = news[-1]
            lines.append({"text": f"외부 뉴스({n['source']}): {n['title']} [{n['id']}]", "refs": [n["id"]], "external": True})
    if not good and not codes:
        return _answer("no_evidence", [{"text": "공개된 자료에서 근거를 찾지 못해 답변하지 않았습니다. 추측해서 안내하지 않습니다.", "refs": []}],
                       note="담당 PB에게 문의해 주세요", route="search")
    return _answer("answer", lines, route="search")
