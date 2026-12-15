"""실제 DB 백엔드(Neon PostgreSQL · Upstash Redis) 선택·대체 규칙. (Day014, Day090)

DB 주소가 없거나 연결할 수 없으면 파일(SQLite)·메모리 백엔드로 자동 대체돼야 한다 — 테스트는 실제 DB 없이 돌아야 한다.
"""
from app.agents.store import Store, make_store, pg_sql
from app.chat.service import ChatHistory, RedisChatHistory, RedisSemanticCache, SemanticCache, make_chat_stores

DEAD_PG = "postgresql://nobody@127.0.0.1:1/none"       # 1번 포트 — 즉시 거절돼 테스트가 느려지지 않는다
DEAD_REDIS = "redis://127.0.0.1:1/0"


# ------------------------------------------------------------------ PostgreSQL(Neon) — 실행 원장
def test_store_defaults_to_sqlite_without_database_url():
    st = make_store(database_url="")
    assert type(st) is Store and st.backend == "sqlite"


def test_store_falls_back_to_sqlite_when_postgres_unreachable():
    st = make_store(database_url=DEAD_PG)
    assert type(st) is Store and st.backend == "sqlite"
    st.create("rb-1", "C101", "kim.pb", "on_demand", "dawoon")          # 대체된 SQLite 원장은 바로 쓸 수 있어야 한다
    assert st.get("rb-1")["run_id"] == "rb-1"


def test_pg_sql_placeholder_translation():
    assert pg_sql("SELECT * FROM runs WHERE run_id=? AND status=?") == "SELECT * FROM runs WHERE run_id=%s AND status=%s"


def test_checkpointer_falls_back_to_sqlite_when_postgres_unreachable():
    from app.agents.runner import _make_checkpointer
    from app.config import settings
    original = settings.database_url
    object.__setattr__(settings, "database_url", DEAD_PG)
    try:                                                            # 1번 포트는 즉시 거절 — 타임아웃을 기다리지 않는다
        assert type(_make_checkpointer()).__name__ == "SqliteSaver"
    finally:
        object.__setattr__(settings, "database_url", original)


def test_postgres_backends_recover_after_server_drops_connections(tmp_path):
    """Neon 이 유휴 컴퓨트를 멈추며 연결을 끊은 뒤에도 원장·체크포인터가 다시 접속해야 한다(라이브 교정쇄 공백 회귀).

    pgserver(내장 PostgreSQL)가 설치된 환경에서만 실제 서버로 검사한다."""
    import psycopg
    import pytest
    pgserver = pytest.importorskip("pgserver")
    from app.agents.runner import _make_checkpointer
    srv = pgserver.get_server(tmp_path / "pg", cleanup_mode="stop")
    uri = srv.get_uri()
    st, saver = make_store(database_url=uri), _make_checkpointer(uri)
    assert st.backend == "postgres" and type(saver).__name__ == "PostgresSaver"
    cfg = {"configurable": {"thread_id": "BR-drop", "checkpoint_ns": ""}}
    assert saver.get_tuple(cfg) is None and st.list(None, None) == []
    with psycopg.connect(uri, autocommit=True) as c:
        c.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE pid <> pg_backend_pid() AND datname = current_database()")
    assert saver.get_tuple(cfg) is None                     # 예전에는 OperationalError 가 영구히 났다
    assert st.list(None, None) == []
    try:
        st._all("SELECT nope FROM runs")                      # 질의 오류 뒤에도 트랜잭션이 막히지 않아야 한다
    except psycopg.Error:
        pass
    assert st.list(None, None) == []
    saver.conn.close()
    st.conn.close()


# ------------------------------------------------------------------ Redis(Upstash) — 챗 캐시·대화 상태
def test_chat_stores_default_to_memory_without_redis_url():
    cache, history = make_chat_stores(redis_url="")
    assert type(cache) is SemanticCache and cache.backend == "memory"
    assert type(history) is ChatHistory and history.backend == "memory"


def test_chat_stores_fall_back_to_memory_when_redis_unreachable():
    cache, history = make_chat_stores(redis_url=DEAD_REDIS)
    assert type(cache) is SemanticCache and cache.backend == "memory"
    assert type(history) is ChatHistory and history.backend == "memory"


def test_redis_backends_survive_connection_loss_mid_operation():
    """연결은 됐다가 중간에 끊긴 경우: 캐시는 미스·건너뜀으로, 대화 상태는 빈 이력으로 — 예외가 밖으로 새지 않아야 한다."""
    def boom(*a, **k):
        raise ConnectionError("down")
    dead = type("DeadRedis", (), {"lrange": staticmethod(boom), "pipeline": staticmethod(boom)})()
    cache = RedisSemanticCache(dead)
    assert cache.get("dawoon", "한빛반도체 어때?") is None             # 예외 없이 미스
    cache.put("dawoon", "한빛반도체 어때?", {"kind": "answer"})        # 예외 없이 건너뜀
    history = RedisChatHistory(dead)
    assert history.get("dawoon") == []
    history.append("dawoon", {"q": "그 종목 어때?"})
