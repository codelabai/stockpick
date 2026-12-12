"""평가 하네스: 골든셋 25/25 · Ragas 게이트 · 유출 0 · Release Gate 8종. (Day039~043, Day091)"""


def test_release_gate():
    from eval.run_eval import run
    r = run(write=False)
    assert r["golden"]["passed"] == r["golden"]["total"] == 25
    assert all(v >= 0.85 for v in r["chat"]["ragas"].values())
    assert r["briefing"]["leaks"] == r["chat"]["leaks"] == 0
    assert r["simulation"]["policy_safety"] == 1.0
    failed = {k: g for k, g in r["release"]["gates"].items() if g["result"] != "pass"}
    assert not failed, failed
