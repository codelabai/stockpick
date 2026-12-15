# 커리큘럼 Day 매핑 — stockpick (최종 프로젝트 Day092~116)

최종 프로젝트는 Day002~091 의 기술을 **주제에 필요한 만큼** 모두 씁니다. 주제와 관계없는 기술(HWP 바이너리·회의 자막 등)은 앞 프로젝트에서 다뤘습니다.
'검증' 열은 그 기술이 동작함을 보여 주는 테스트·평가 항목입니다.

## 백엔드 · 인증 (Day002~022)
| Day | 주제 | stockpick 적용 | 코드 | 검증 |
|---|---|---|---|---|
| 002 | 비동기 | 기동 시 Lake·Gateway 를 `asyncio.to_thread` 로 준비, 스케줄러 루프 | `app/main.py` | `test_health_and_prm` |
| 003 | LLM API | 모의/Gemini/OpenAI 겸용, 다듬기 결과의 근거·숫자 보존 검사 | `app/agents/llm.py` | 평가 Rubric |
| 004 | 골든셋·비용 | 브리핑 8 + 문의 챗 17 골든셋, 원장 비용 | `eval/` `app/ops/ledger.py` | `test_release_gate` |
| 005 | AI 거버넌스 | AI 생성물 고지, 투자 권유 거부 | `mcp/servers.py` DISCLAIMER · `chat/service.py` | B01~B08, Q11~Q15 |
| 006~007 | FastAPI·DI | `require(*scopes)` 의존성, Pydantic 입력 검증 | `app/main.py` | `test_api.py` |
| 008 | SSE | `/runs/stream` 노드 진행 이벤트, A2A `message/stream` | `main.py` `a2a/partner.py` | `test_sse_stream`, `test_stream_and_poll` |
| 009~010 | OAuth 2.1·OIDC·제한 | 인가 코드 + PKCE(S256)·state·nonce, id_token 검증 · 로그인 연속 5회 실패 시 5분 잠금(429) · 계정별 솔트 해시 · 로그인 감사 기록 | `security/aserver.py` `ui/sp_client.py` | `test_pkce_flow_and_reuse` `test_lockout_after_repeated_failures` |
| 011~012 | PRM·Resource Indicator | `/.well-known/oauth-protected-resource`, aud 바인딩(API·Gateway 분리) | `main.py` `tokens.py` | `test_auth_failures` |
| 013 | Confused Deputy | Gateway 용 토큰을 API 에, API 토큰을 Gateway 에 넣으면 거부 · 입구 분리(고객 앱·편집국 콘솔 클라이언트 — 다른 입구 계정·토큰 거부) | `tokens.decode()` `security/clients.py` | `test_scope_and_unknown` `test_entry_binding_customer_app_vs_desk` |
| 015 | 대화·캐시 | 문의 챗 멀티턴(직전 종목), 시맨틱 캐시 | `chat/service.py` | `test_multiturn_resolves_stock` |
| 016 | Step-up | ops:admin(장애 주입)·audit:read(감사) 는 로그인 때 안 받고 403 → 비밀번호 재입력 후 재인가(10분 토큰) | `main.py` `ui/sp_staff.py` | `test_ops_requires_scope_and_stepup` `test_step_up_token_is_short_lived_and_audited` |
| **017** | **OBO** | **token-exchange**: 사용자·서비스 토큰 → 에이전트 위임 토큰(aud=Gateway, `act`), 승인 토큰(내용 해시) | `aserver.token()` `tokens.exchange()` | `test_exchange_*`, `test_approval_token_binds_hash` |
| 019·021 | compose·통합 | 인가·제휴사·API·화면 4개 서비스 compose(미검증), 화면이 세 서버 자동 기동 | `docker-compose.yml` `ui/app.py boot_api` | 화면 캡처 |
| 022 | 인증 실패 | 인가 실패 시험 17종(입구 분리·로그인 잠금 포함) | `eval/run_eval.authz_suite` | 17/17 |

## 지식·RAG (Day023~043) — stockpick-rag 에서 확장
| Day | 주제 | 적용 | 코드 | 검증 |
|---|---|---|---|---|
| 024~027 | 파서·OCR | MD·HTML·XLSX·HWPX·스캔(OCR 폴백) 5종, OCR 손상 청크 제외 | `app/lake/parsers.py` `ocr.py` | `test_layers_report` |
| 028~029 | 청킹·메타데이터·마스킹 | 문장 단위 청크 + 종목·분류·발간일·자료 나이, 행 단위 공시일 | `app/lake/lake.py` | `test_ocr_damaged_excluded_and_disclosure_dates` |
| 030~032 | 임베딩·하이브리드·리랭킹 | 증권 동의어 해시 임베딩, BM25+벡터 RRF, 커버리지·종목·신선도 리랭킹 | `lake.search()` | Ragas precision 1.0 |
| 033~034 | 권한 | 문서·문단 분류(고객 공개·사내·발간 전), 분류 사전 필터 | `domain.py` `lake.py` | `test_classification_filter_first` |
| 035 | 거부·인용 | 근거 없음·권유·타인·미공개 거부, 인용 무결성 | `chat/service.py` · critic | `test_chat.py` |
| 039~043 | 평가 | 골든셋·Ragas 4지표·유출 탐침·품질 게이트 | `eval/run_eval.py` `ragas_lite.py` | Ragas ≥ 0.85 |

## 에이전트 (Day056~063)
| Day | 주제 | 적용 | 검증 |
|---|---|---|---|
| 056 | Plan-and-Execute | `plan` 이 등락 순 작업 목록 → 실행 | Plan 1.0 |
| 057 | State·Reducer | 병렬 노드 키는 리듀서(`operator.add`·`operator.or_`) | `test_trace_tree_and_plan` |
| **058** | **조건 분기·Send** | 보유 종목 수만큼 analyst·scout 를 Send 로 병렬, critic·review 조건 분기 | 실행 트리(analyst×N) |
| 059 | Tool 에이전트 | 노드가 Gateway 경유로 MCP Tool 호출 | Step 1.0 |
| **060** | **체크포인터** | **SqliteSaver** — 재시작 후 승인 대기에서 재개 | `test_durable_resume_after_restart` |
| **061** | **HITL** | interrupt/Command(resume) — PB·준법 2단계, 수정·재작성·반려 | `test_c002_needs_compliance_second_approval` |
| **062** | **Planner-Executor-Critic** | critic 반려 사유 → writer 재작성(최대 2회) | B01·B04 |
| 063 | Tool 미들웨어·회귀 게이트 | Gateway(로그·한도·정화), 기준선 대비 회귀 | Regression 0.0 |

## MCP (Day064~071)
| Day | 주제 | 적용 | 검증 |
|---|---|---|---|
| 064·067 | MCP 서버 | knowledge·market·portfolio·compliance·notify 5종(`MCPServer`), in-memory 클라이언트 | `test_gateway.py` |
| 065 | Primitive | Tool 어노테이션(readOnly·destructive·openWorld), Resource 템플릿 `lake://documents/{class}`, Prompt `briefing_style` | 디스커버리 `describe()` |
| 066 | MCP 인가 | Gateway 가 aud=Gateway 토큰 검증, scope 별 Tool | `test_scope_and_unknown` |
| **068** | **Gateway** | 레지스트리·scope·관계·신원 주입·위험·승인 해시·한도·감사 | `test_gateway.py` 8개 |
| 069 | Tool 위험도·정화·Attestation | 위험 점수(notify high 7), open world 출력 정화, 서버 지문 | `test_attestation_change_disables_server` |
| 070 | Tool Poisoning | 마켓플레이스 Tool 3개 심사 → 2개 격리 | `test_poisoning_and_sanitizer` |
| 071 | 위협 모델 | Confused Deputy·Tool 오염·권한 집중·인젝션 + 금융 특화 | `docs/governance/THREAT_MODEL.md` |

## A2A (Day072~080)
| Day | 주제 | 적용 | 검증 |
|---|---|---|---|
| 072 | Agent Card | Pydantic 카드 검증(HTTPS·스킬·기능) | `client.discover()` |
| **073** | **JWS 서명·버전 협상** | ES256 서명, **사전 등록 공개키**로 검증(카드에 실려 온 키 불신), 1.0/0.3 협상 | `test_card_verified_against_pinned_key` |
| **074** | **전달 방식·멀티테넌트** | 스트리밍(SSE)·폴링·웹훅(HMAC), API 키 → 테넌트, 남의 task 404 | `test_tenant_isolation`, `test_webhook_hmac` |
| **075** | **실패 처리·경계** | 일시 오류만 지수 백오프, 서킷 브레이커, 발송 saga 보상, MCP(수직)/A2A(수평) | `test_retry_then_circuit_opens` |
| 076 | 적용 판단 | 제휴사(다른 조직·자율 판단) = A2A, 사내 시스템 = MCP (ADR-002) | `docs/governance/ADR.md` |
| 077 | 통합 | LangGraph + MCP Gateway + A2A 한 워크플로우 | 골든셋 B01~B08 |
| 078 | 결과 보고서 | 거버넌스 산출물 8종 | Governance 1.0 |

## 운영·평가·보안 (Day081~091)
| Day | 주제 | 적용 | 검증 |
|---|---|---|---|
| **081** | **Step·Plan·E2E·Rubric** | 실행 트리로 과정 채점(승인 전 발송 시도·거부 Tool 감점) | 1.0 / 1.0 / 1.0 / 1.0 |
| 082 | 라벨링·kappa | 3인 라벨 12건 Fleiss κ | 0.748 |
| 083 | judge 보정 | 위치 편향 judge vs 순서 바꿔 두 번 판정 | 0.667 → 1.0 |
| 084 | 시뮬레이션 | 고객 4 × 의도 8 × 변형 7 = 224 | 1.0 |
| 085 | 추적·피드백 | 실행 트리(run tree), 고객 피드백·PB 반려 사유 | 운영 대시보드 |
| 086 | OpenTelemetry | 실행 트리 → OTel 스팬(GenAI 규약) | 스팬 298 |
| 087 | OWASP LLM 10 | 실제 코드로 시나리오 10종 | 10/10 |
| 088 | 인젝션 구조적 방어 | Spotlighting, 출력 정화, 오염(tainted) 표시 → 승인 필수 | B01 |
| 089 | 가드레일·FinOps | 출력 검사(critic), 원장, 예산 라우팅 | Cost $0.0031 |
| 090 | 캐싱·Batch·패키징 | 시맨틱 캐시, Batch·캐싱 절감 추정, 산출물 팩 | `test_no_evidence_and_cache` |
| 091 | 거버넌스·Release Gate | 게이트 8종, 미측정 = 실패 | 8/8 |

## 단순화 (정직하게)
| 항목 | 이 프로젝트 | 실제 서비스라면 |
|---|---|---|
| MCP 전송 | 같은 프로세스 in-memory | Streamable HTTP + 서버별 OAuth(Day066) |
| critic | 규칙 기반 | 규칙 + 보정된 LLM judge |
| 저장 | SQLite·JSONL | Postgres 체크포인터·감사 DB |
| 키 | 데모 결정적 키 | KMS·HSM, 키 회전 |
| 제휴사 | 같은 저장소의 가상 에이전트 | 다른 회사가 운영 |
