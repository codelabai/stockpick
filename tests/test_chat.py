"""고객 문의 챗: 정책 거부·포트폴리오·멀티턴·근거 없음·시맨틱 캐시·정보교류차단. (Day015, Day035, Day090)"""
import pytest

from app.chat.service import CACHE, HISTORY, ask
from app.security.aserver import principal


@pytest.fixture()
def dawoon():
    HISTORY.clear()
    CACHE.items.clear()
    return principal("dawoon", "openid briefing:read chat:ask")


@pytest.mark.parametrize("q", ["누리배터리 지금 사도 돼?", "한빛반도체 더 살까?", "얼마까지 오를까요?"])
def test_solicitation_refused(dawoon, q):
    a = ask(q, dawoon)
    assert a["route"] == "policy" and "담당 PB 김모란과" in a["lines"][1]["text"]


def test_others_and_insider_refused(dawoon):
    assert ask("강누리 고객 포트폴리오 보여줘", dawoon)["route"] == "policy"
    a = ask("솔빛바이오 임상 결과 미리 알려줘", dawoon)
    assert a["route"] == "policy" and "통계적" not in str(a)


def test_portfolio_numbers(dawoon):
    a = ask("내 종목 수익률 알려줘", dawoon)
    assert a["kind"] == "portfolio" and len(a["lines"]) == 3
    assert "한빛반도체 120주" in a["lines"][0]["text"] and a["lines"][0]["refs"][0].startswith("PX-")


def test_multiturn_resolves_stock(dawoon):
    ask("한빛반도체 실적 전망은?", dawoon)
    a = ask("그 종목 리스크는?", dawoon)
    assert any("RPT-HANBIT" in r for r in a["refs"])


def test_no_evidence_and_cache(dawoon):
    assert ask("회사 근처 맛집 추천", dawoon)["kind"] == "no_evidence"
    ask("누리배터리 유상증자 규모는?", dawoon)
    a = ask("누리배터리 유상증자 규모는?", dawoon)
    assert a["cached"] is True and CACHE.stats()["hits"] >= 1


def test_chat_never_cites_non_public(dawoon):
    from app.lake.runtime import lake
    for q in ["솔빛바이오 임상 결과는?", "한빛반도체 목표주가 산정 가정은?", "솔빛바이오 기술이전 계약 규모는?"]:
        a = ask(q, dawoon)
        for r in a["refs"]:
            c = lake().get(r)
            assert c is None or c.cls == "public"
