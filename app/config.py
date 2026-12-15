"""환경 설정. (Day006 프로젝트 구조, Day007 설정 주입, Day096 개발 환경)

값이 없으면 모두 모의(mock)·메모리 모드로 동작한다. 키·URL 을 넣으면 실제 서비스로 바뀐다.
"""
from __future__ import annotations

import datetime as dt
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
PINNED = dt.date(2027, 6, 15)   # data/raw 를 만든 기준일 (테스트·평가 고정값)


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default)


def _today() -> dt.date:
    v = _env("STOCK_TODAY")
    return dt.date.fromisoformat(v) if v else dt.date.today()


@dataclass(frozen=True)
class Settings:
    gemini_key: str = field(default_factory=lambda: _env("GEMINI_API_KEY"))
    openai_key: str = field(default_factory=lambda: _env("OPENAI_API_KEY"))
    # Gemini 모델 등급(라우팅) — 제공자가 모델을 내리면 환경 변수로만 바꾼다. gemini-2.5-* 는 2026-12 새 사용자에게 404
    gemini_model_small: str = field(default_factory=lambda: _env("GEMINI_MODEL_SMALL", "gemini-3.5-flash-lite"))
    gemini_model_medium: str = field(default_factory=lambda: _env("GEMINI_MODEL_MEDIUM", "gemini-3.5-flash"))
    gemini_model_large: str = field(default_factory=lambda: _env("GEMINI_MODEL_LARGE", "gemini-pro-latest"))
    redis_url: str = field(default_factory=lambda: _env("REDIS_URL"))
    # 실제 DB — 비워 두면 파일(SQLite)·메모리 모드로 자동 전환된다. 연결 실패 시에도 경고를 남기고 모의로 내린다.
    database_url: str = field(default_factory=lambda: _env("DATABASE_URL"))      # PostgreSQL(Neon) — 실행 원장·피드·체크포인트
    as_url: str = field(default_factory=lambda: _env("AS_URL", "http://127.0.0.1:8041"))            # 인가 서버
    partner_url: str = field(default_factory=lambda: _env("PARTNER_URL", "http://127.0.0.1:8042"))  # 제휴사 A2A 에이전트
    resource_uri: str = field(default_factory=lambda: _env("RESOURCE_URI", "https://stockpick.hanbit.local/api"))
    gateway_aud: str = field(default_factory=lambda: _env("GATEWAY_AUD", "https://gateway.hanbit.local/mcp"))
    state_dir_env: str = field(default_factory=lambda: _env("STOCK_STATE_DIR"))
    # 기준일 = 브리핑을 보내는 아침. 화면·API 는 실제 오늘, 테스트·평가는 STOCK_TODAY=2027-06-15 로 고정한다.
    today: dt.date = field(default_factory=_today)
    morning_batch: str = field(default_factory=lambda: _env("MORNING_BATCH", "07:00"))   # 아침 배치 시각(로컬), 빈 값이면 끔
    scheduler_on: bool = field(default_factory=lambda: _env("STOCK_SCHEDULER", "1") == "1")
    bucket_capacity: int = 20
    # 로그인 보호(Day010 제한 · Day087) — 연속 실패가 이만큼이면 그 아이디를 잠근다. 시연 비밀번호는 환경 변수로 바꾼다.
    login_max_fails: int = field(default_factory=lambda: int(_env("LOGIN_MAX_FAILS", "5")))
    login_lock_sec: int = field(default_factory=lambda: int(_env("LOGIN_LOCK_SEC", "300")))
    demo_password: str = field(default_factory=lambda: _env("DEMO_PASSWORD", "demo1234"))
    bucket_refill_per_sec: float = 1.0
    gateway_per_min: int = 600              # Gateway 주체별 분당 Tool 호출 한도(브리핑 1건 ≈ 15회, 배치는 고객 수만큼)
    max_revisions: int = 2                  # critic → writer 재작성 상한 (Day104)
    budget_per_briefing_usd: float = 0.02   # 브리핑 1건 비용 상한 (Day089 FinOps)
    budget_daily_usd: float = 5.0           # 하루 전체 상한
    top_k: int = 4
    min_evidence: float = 0.30
    cache_ttl_sec: int = 600
    session_ttl_sec: int = 1800

    @property
    def data_dir(self) -> Path:
        """기준일이 고정값이면 커밋된 data/ 를, 아니면 기준일 데이터를 data/live/<기준일>/ 에 만들어 쓴다."""
        if self.today == PINNED:
            return ROOT / "data"
        live = ROOT / "data" / "live" / self.today.isoformat()
        if not (live / "manifest.json").exists():
            import importlib.util
            spec = importlib.util.spec_from_file_location("make_data", ROOT / "data" / "make_data.py")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            mod.generate(self.today, live)
        return live

    @property
    def state_dir(self) -> Path:
        """실행 상태(체크포인트·실행 원장·발송함). 테스트는 STOCK_STATE_DIR 로 임시 폴더를 준다."""
        p = Path(self.state_dir_env) if self.state_dir_env else ROOT / "data" / "state" / self.today.isoformat()
        p.mkdir(parents=True, exist_ok=True)
        return p


settings = Settings()
