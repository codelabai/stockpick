"""도메인 규칙 — 사용자·고객 관계·문서 분류·적합성. (Day033 권한, Day093 요구사항, Day102 역할 분리)

권한은 세 겹이다.
1) 문서 분류(Knowledge Lake): public(고객 공개) < internal(사내) < restricted(발간 전)
   - 고객·브리핑 에이전트는 public 만. PB 는 internal 까지. 리서치센터·준법감시는 restricted 까지(정보교류차단)
2) 고객 관계: PB 는 자기 담당 고객(book)의 포트폴리오·브리핑만. 고객은 자기 것만.
   담당 관계는 고객 원장(profiles.json 의 pb)에서 나온다 — 토큰이 아니라 데이터가 관계를 정한다.
3) Tool scope(Gateway): 에이전트 토큰은 위임받은 scope 만. 발송(notify:send)은 승인 토큰에만 실린다.
"""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from functools import lru_cache

from .config import settings

CLASS_RANK = {"public": 0, "internal": 1, "restricted": 2}
CLASS_LABEL = {"public": "고객 공개", "internal": "사내", "restricted": "발간 전"}
RISK_LEVEL = {"안정형": 1, "안정추구형": 2, "위험중립형": 3, "적극투자형": 4, "공격투자형": 5}
VOL_LEVEL = {"낮음": 1, "보통": 3, "높음": 4, "매우높음": 5}
ROLE_LABEL = {"customer": "고객", "pb": "PB", "compliance": "준법감시인", "ops": "플랫폼 운영", "analyst": "애널리스트"}


@dataclass(frozen=True)
class Principal:
    username: str
    name: str
    role: str                     # customer / pb / compliance / ops / analyst
    customer_id: str = ""         # 고객 계정만
    scope: frozenset = field(default_factory=frozenset)

    @property
    def max_class(self) -> str:
        return {"customer": "public", "pb": "internal", "ops": "public", "service": "public"}.get(self.role, "restricted")

    def can_read_class(self, cls: str) -> bool:
        return CLASS_RANK[cls] <= CLASS_RANK[self.max_class]

    @property
    def is_staff(self) -> bool:
        return self.role != "customer"


@lru_cache(maxsize=4)
def _load(data_dir: str) -> dict:
    from pathlib import Path
    root = Path(data_dir)
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    profiles = json.loads((root / "raw" / "customers" / "profiles.json").read_text(encoding="utf-8"))
    holdings: dict[str, list[dict]] = {}
    with (root / "raw" / "customers" / "holdings.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            holdings.setdefault(r["customer_id"], []).append({"code": r["code"], "qty": int(r["qty"]), "avg_price": int(r["avg_price"])})
    return {"manifest": manifest, "profiles": profiles, "holdings": holdings}


def data() -> dict:
    return _load(str(settings.data_dir))


def stocks() -> dict[str, dict]:
    return data()["manifest"]["stocks"]


def stock_name(code: str) -> str:
    return stocks().get(code, {}).get("name", code)


def customers() -> dict[str, dict]:
    return data()["profiles"]


def book(pb_username: str) -> list[str]:
    """PB 의 담당 고객 — 고객 원장의 pb 필드가 관계의 원천이다."""
    return sorted(cid for cid, c in customers().items() if c["pb"] == pb_username)


def can_access_customer(p: Principal, customer_id: str) -> bool:
    if p.role == "customer":
        return p.customer_id == customer_id
    if p.role == "pb":
        return customer_id in book(p.username)
    return p.role in ("compliance", "ops")


def visible_customers(p: Principal) -> list[str]:
    return sorted(cid for cid in customers() if can_access_customer(p, cid))


def needs_risk_notice(risk_profile: str, code: str) -> bool:
    """적합성(투자권유 준칙 제3조·브리핑 기준 제4조): 종목 변동성이 고객 성향보다 높으면 위험 고지 문장이 필요하다."""
    vol = stocks().get(code, {}).get("volatility", "보통")
    return VOL_LEVEL[vol] > RISK_LEVEL.get(risk_profile, 3)


ALIASES = {"900010": ["한빛반도체", "한빛반도"], "900020": ["누리배터리", "누리"], "900030": ["솔빛바이오", "솔빛"],
           "900040": ["다온모빌리티", "다온"], "900050": ["온새미로푸드", "온새미로"], "900060": ["가람소프트", "가람"],
           "900070": ["한결건설", "한결"]}


def find_codes(text: str) -> list[str]:
    """문장에 나온 종목코드. '한빛'만으로는 한빛증권과 헷갈리므로 별칭 사전으로 찾는다."""
    return [code for code, names in ALIASES.items() if code in text or any(n in text for n in names)]


def josa(word: str, pair: tuple[str, str] = ("은", "는")) -> str:
    """받침이 있으면 앞 조사(은·이·을), 없으면 뒤 조사(는·가·를)."""
    ch = word[-1]
    if "가" <= ch <= "힣":
        return pair[0] if (ord(ch) - 0xAC00) % 28 else pair[1]
    return pair[1]


def risk_notice_text(name: str, risk_profile: str) -> str:
    return (f"{name}{josa(name)} 고객님의 투자성향({risk_profile})보다 변동성이 큰 종목입니다. "
            "투자 위험에 유의하시고 궁금한 점은 담당 PB와 상의하세요.")
