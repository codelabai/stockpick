"""멀티에이전트 워크플로우: 계획·병렬 수집·critic 재작성·HITL 2단계 승인·수정·반려·발송 saga·재시작 내구성. (Day056~063, Day102~106)"""
import re
import sqlite3

import pytest
from langgraph.checkpoint.sqlite import SqliteSaver

from app.agents import briefing as bf
from app.agents import runner
from app.ops import tracing


def lines(d):
    return [l for _, l in bf.iter_lines(d)]


def test_c001_critic_rejects_rumor_then_pb_publishes(who):
    kim, kt = who("kim.pb")
    v = runner.start("C001", kim, kt)
    assert v["status"] == "pending_pb" and v["pending"]["stage"] == "pb" and not v["needs_compliance"]
    stages = [h["stage"] for h in v["history"]]
    assert stages[:5] == ["plan", "writer", "critic", "writer", "critic"]          # 1차 초안 → 반려 → 재작성
    first = v["history"][2]["issues"]
    assert any(i["code"] == "LOW_RELIABILITY" for i in first)
    texts = " ".join(l["text"] for l in lines(v["draft"]))
    assert "마켓핫이슈" not in texts and "매수 적기" not in texts and "[지시문 제거]" not in texts
    assert v["draft"]["disclaimer"].startswith("AI가 작성하고 담당 PB가 검토한")
    assert v["tainted"] is True
    out = runner.resume(v["run_id"], {"action": "approve"}, kim, kt)
    assert out["status"] == "published" and out["result"]["channel"] == "앱 푸시"


def test_draft_only_cites_public_evidence(who):
    hong, ht = who("hong.pb")
    v = runner.start("C004", hong, ht)
    refs = v["refs"]
    for l in lines(v["draft"]):
        for r in l["refs"]:
            assert refs[r]["class"] in ("public", "external")
    text = bf.render_text(v["draft"])
    assert "통계적 유의성" not in text and "매도" not in text                      # 발간 전 초안 내용이 새지 않는다
    assert re.search(r"01[016789]-\d{3,4}-\d{4}", text) is None


def test_c002_needs_compliance_second_approval(who):
    kim, kt = who("kim.pb")
    park, pt = who("park.comp")
    v = runner.start("C002", kim, kt)
    assert v["needs_compliance"] and any(i["code"] == "STALE" for i in v["issues"])
    assert sum("고객님의 투자성향(안정추구형)보다" in l["text"] for l in lines(v["draft"])) == 2   # 적합성 고지
    with pytest.raises(runner.RunError):
        runner.resume(v["run_id"], {"action": "approve"}, park, pt)              # PB 단계는 담당 PB 만
    v = runner.resume(v["run_id"], {"action": "approve"}, kim, kt)
    assert v["status"] == "pending_compliance"
    with pytest.raises(runner.RunError):
        runner.resume(v["run_id"], {"action": "approve"}, kim, kt)               # 준법 단계는 준법감시인만
    with pytest.raises(runner.RunError):
        runner.resume(v["run_id"], {"action": "edit"}, park, pt)                 # 준법은 승인·반려만
    v = runner.resume(v["run_id"], {"action": "approve", "comment": "자료 나이 표시 확인"}, park, pt)
    assert v["status"] == "published"
    feed = runner.STORE.feed("C002")
    assert feed[0]["approved_by"] == "park.comp"


def test_other_pb_cannot_approve(who):
    kim, kt = who("kim.pb")
    hong, ht = who("hong.pb")
    v = runner.start("C001", kim, kt)
    with pytest.raises(runner.RunError) as e:
        runner.resume(v["run_id"], {"action": "approve"}, hong, ht)
    assert e.value.status == 403


def test_edit_rechecks_and_returns_to_pb(who):
    hong, ht = who("hong.pb")
    v = runner.start("C003", hong, ht)
    key = next(k for k, l in bf.iter_lines(v["draft"]) if l["kind"] == "research")
    v = runner.resume(v["run_id"], {"action": "edit", "edits": {"lines": {key: "지금이 매수 적기입니다."}}}, hong, ht)
    assert v["status"] == "pending_pb" and v["needs_compliance"]                    # 고친 문안이 준법 위반 → 준법 2차 필요
    assert any(i["code"] in ("COMPLIANCE", "REF_MISSING") for i in v["issues"])
    v = runner.resume(v["run_id"], {"action": "reject", "comment": "다시 작성"}, hong, ht)
    assert v["status"] == "rejected"


def test_edit_stripped_ref_triggers_ref_missing(who):
    """PB 수정으로 근거 번호를 지우면 refs 도 다시 읽어 REF_MISSING 이 걸린다(번호 변조는 NUM_MISMATCH)."""
    import re
    hong, ht = who("hong.pb")
    v = runner.start("C003", hong, ht)
    key = next(k for k, l in bf.iter_lines(v["draft"]) if l["kind"] == "price" and l["refs"])
    stripped = re.sub(r"\s*\[[A-Z]{2,}[\w\-#]*\]", "", dict(bf.iter_lines(v["draft"]))[key]["text"])
    v = runner.resume(v["run_id"], {"action": "edit", "edits": {"lines": {key: stripped}}}, hong, ht)
    assert any(i["code"] == "REF_MISSING" and i["where"] == key for i in v["issues"])
    assert not dict(bf.iter_lines(v["draft"]))[key]["refs"]                      # 지워진 번호는 refs 에도 남지 않는다


def test_revise_request_reruns_writer(who):
    hong, ht = who("hong.pb")
    v = runner.start("C003", hong, ht)
    v = runner.resume(v["run_id"], {"action": "revise", "comment": "셔틀 내용 강조"}, hong, ht)
    assert v["status"] == "pending_pb" and any("PB 요청" in h["text"] for h in v["history"] if h["stage"] == "writer")


def test_approval_bound_to_content(who):
    """승인 뒤 내용이 바뀌면(해시 불일치) Gateway 가 발송을 막는다."""
    from app.gateway.gateway import GatewayError, gateway
    from app.security.tokens import exchange
    kim, kt = who("kim.pb")
    v = runner.start("C001", kim, kt)
    tok = exchange(kt, "notify:send", {"run_id": v["run_id"], "content_hash": v["content_hash"]})
    with pytest.raises(GatewayError, match="승인 뒤"):
        gateway().call(tok, "notify.send_briefing", {"customer_id": "C001", "run_id": v["run_id"], "title": "x",
                                                     "content_hash": "f" * 64})


def test_durable_resume_after_restart(who):
    """체크포인터가 파일이라 '재시작'(새 연결·새 그래프)한 뒤에도 승인 대기 지점부터 이어진다. (Day060)"""
    hong, ht = who("hong.pb")
    v = runner.start("C004", hong, ht)
    fresh = bf.build(SqliteSaver(sqlite3.connect(runner.CHECKPOINT_DB, check_same_thread=False)))
    cfg = {"configurable": {"thread_id": v["run_id"]}}
    snap = fresh.get_state(cfg)
    assert snap.next == ("review",) and snap.values["content_hash"] == v["content_hash"]
    old = runner.GRAPH
    runner.GRAPH = fresh
    try:
        out = runner.resume(v["run_id"], {"action": "approve"}, hong, ht)
    finally:
        runner.GRAPH = old
    assert out["status"] in ("published", "pending_compliance")


def test_partner_down_degrades_gracefully(who):
    from app.a2a import partner
    partner.FAULTS["mode"] = "error503"
    hong, ht = who("hong.pb")
    v = runner.start("C003", hong, ht)
    assert v["status"] == "pending_pb" and v["partner"]["status"] == "failed"
    assert "제휴사 업종 전망은 오늘 제공되지 않았습니다" in bf.render_text(v["draft"])


def test_trace_tree_and_plan(who):
    hong, ht = who("hong.pb")
    v = runner.start("C003", hong, ht)
    tree = tracing.tree(v["run_id"])
    kinds = {r["kind"] for r in tree}
    assert {"chain", "node", "tool", "llm", "a2a"} <= kinds
    names = [r["name"] for r in tree]
    assert names.count("node:analyst") == 2 and names.count("node:scout") == 2   # 종목 수만큼 병렬(Send)
    assert v["plan"][0].startswith("보유 2종목")
    assert v["cost_usd"] > 0 and v["cost_usd"] <= 0.02


def test_batch_skips_existing(who):
    p, t = who("choi.ops")
    res = runner.batch(p, t, ["C003", "C004"])
    assert {r["customer_id"] for r in res} <= {"C003", "C004"}
    again = runner.batch(p, t, ["C003", "C004"])
    assert again == []                                                            # 오늘 이미 만든 고객은 건너뛴다

def test_archive_all_retracts_feed_and_allows_rebatch(who):
    """시연 초기화(보관 방식): 실행은 지우지 않고 보관, 고객 앱 피드는 발송 취소로 내리고, 아침 배치를 다시 돌릴 수 있다."""
    import json

    from app.config import settings
    kim, kt = who("kim.pb")
    v = runner.start("C002", kim, kt)
    v = runner.resume(v["run_id"], {"action": "approve"}, kim, kt)
    park, pt = who("park.comp")
    v = runner.resume(v["run_id"], {"action": "approve"}, park, pt)
    assert v["status"] == "published"
    assert runner.STORE.feed("C002")
    out = runner.archive_all("choi.ops")
    assert out["archived"] >= 1 and out["retracted"] >= 1
    assert runner.STORE.feed("C002") == []                                   # 고객 앱에서는 내려갔다
    p = settings.state_dir / "retracted.jsonl"
    reasons = [json.loads(l)["reason"] for l in p.read_text(encoding="utf-8").splitlines()]
    assert any("시연 초기화" in r for r in reasons)                            # 발송 취소 원장에는 남는다
    row = runner.STORE.get(v["run_id"])
    assert row["status"] == "archived" and row["status_label"].startswith("보관")
    with pytest.raises(runner.RunError) as e:
        runner.resume(v["run_id"], {"action": "approve"}, kim, kt)
    assert e.value.status == 409 and "보관" in e.value.desc                  # 보관된 실행은 재개할 수 없다
    res = runner.batch(*who("choi.ops"), customer_ids=["C002"])
    assert len(res) == 1 and res[0]["run_id"] != v["run_id"]                 # 보관돼도 배치가 다시 만든다

