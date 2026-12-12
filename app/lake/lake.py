"""Knowledge Lake — 원천(raw) → 정제(clean) → 색인(index) 3층. (Day095 설계, Day097 파이프라인, Day098 인덱싱)

stockpick-rag 의 인입 부품(파서 5종·OCR 폴백·마스킹·문장 단위 청킹)을 그대로 가져와 층으로 묶었다.

- raw   : 매니페스트에 등록된 원본 파일. 파일 해시·크기·형식만 기록한다(원본은 바꾸지 않는다)
- clean : 파싱 → 개인정보 마스킹 → 섹션 분류(문서 분류 + 문단 분류 주석) — 실패한 파일은 숨기지 않고 사유와 함께 남긴다
- index : 문장 단위 청크 + 메타데이터(종목·분류·발간일·출처·자료 나이) → BM25 + 해시 임베딩

검색은 '분류 필터 → 종목 필터 → BM25·벡터 → RRF → 리랭킹' 순서다. 분류 필터를 가장 먼저 적용해야
점수·개수로 발간 전 자료의 존재가 새지 않는다(Day033 권한 사전 필터, Day087 LLM08).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..config import settings
from ..domain import CLASS_RANK, find_codes
from .bm25 import BM25
from .embedding import HashEmbedder, cosine
from .masking import mask_pii
from .parsers import parse_file
from .textutil import words

SENT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
RRF_K = 60
STALE_DAYS = 30


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in SENT_RE.split(text) if s and s.strip()]


def chunk_section(text: str, max_chars: int = 200) -> list[str]:
    chunks, cur = [], ""
    for s in split_sentences(text):
        if cur and len(cur) + len(s) + 1 > max_chars:
            chunks.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        chunks.append(cur)
    return chunks


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    title: str
    heading: str
    text: str
    cls: str
    tickers: list[str]
    date: str
    category: str
    source: str
    meta: dict = field(default_factory=dict)

    @property
    def search_text(self) -> str:
        return f"{self.title} {self.heading} {self.text}"

    def age_days(self, today: dt.date) -> int:
        return (today - dt.date.fromisoformat(self.date)).days

    def to_dict(self, today: dt.date | None = None) -> dict:
        d = {"chunk_id": self.chunk_id, "doc_id": self.doc_id, "title": self.title, "heading": self.heading, "text": self.text,
             "class": self.cls, "tickers": self.tickers, "date": self.date, "category": self.category, "source": self.source}
        if today:
            d["age_days"] = self.age_days(today)
            d["stale"] = d["age_days"] > STALE_DAYS and self.category.startswith("리서치")
        return d | {k: v for k, v in self.meta.items() if k in ("rating", "target")}


@dataclass
class LayerReport:
    raw: list[dict] = field(default_factory=list)
    clean: list[dict] = field(default_factory=list)
    failed: list[dict] = field(default_factory=list)
    masked: dict = field(default_factory=dict)
    ms: dict = field(default_factory=dict)

    def summary(self) -> dict:
        return {"raw_files": len(self.raw), "clean_docs": len(self.clean), "failed": self.failed, "masked": self.masked,
                "ms": self.ms, "by_class": _count(self.clean, "class"), "by_format": _count(self.raw, "format")}


def _count(rows: list[dict], key: str) -> dict:
    out: dict = {}
    for r in rows:
        out[r[key]] = out.get(r[key], 0) + 1
    return out


class KnowledgeLake:
    def __init__(self, data_dir: Path | None = None, embedder: HashEmbedder | None = None):
        self.data_dir = data_dir or settings.data_dir
        self.embedder = embedder or HashEmbedder("synonym")
        self.chunks: list[Chunk] = []
        self.docs: dict[str, dict] = {}
        self.report = LayerReport()
        self.today = settings.today

    # ------------------------------------------------------------------ 인입 파이프라인
    def build(self) -> "KnowledgeLake":
        manifest = json.loads((self.data_dir / "manifest.json").read_text(encoding="utf-8"))
        rep = self.report
        t0 = time.perf_counter()
        for d in manifest["documents"]:
            path = self.data_dir / d["path"]
            raw = path.read_bytes()
            rep.raw.append({"doc_id": d["doc_id"], "path": d["path"], "format": path.suffix.lstrip("."), "bytes": len(raw),
                            "sha256": hashlib.sha256(raw).hexdigest()[:16]})
        t1 = time.perf_counter()
        for d in manifest["documents"]:
            self.docs[d["doc_id"]] = d
            try:
                sections = parse_file(self.data_dir / d["path"])
            except Exception as e:  # 실패는 숨기지 않는다 — 사유와 함께 남기고 다음 문서로 (Day097)
                rep.failed.append({"doc_id": d["doc_id"], "reason": f"{type(e).__name__}: {e}"})
                continue
            if not sections:
                rep.failed.append({"doc_id": d["doc_id"], "reason": "추출된 본문 없음(OCR 신뢰도 미달 페이지만 있음)"})
                continue
            n = 0
            for si, sec in enumerate(sections):
                cls = sec.cls or d["class"]
                if CLASS_RANK[cls] < CLASS_RANK[d["class"]]:
                    cls = d["class"]          # 문단 분류는 문서 분류보다 넓어질 수 없다
                text, counts = mask_pii(sec.text)
                for k, v in counts.items():
                    rep.masked[k] = rep.masked.get(k, 0) + v
                found = find_codes(sec.heading + " " + text)
                # 여러 종목을 담은 문서(공시 요약 표)는 행마다 그 행의 종목만, 한 종목 문서는 문서 종목 + 본문에 나온 종목
                tickers = (found or d["tickers"]) if len(d["tickers"]) > 1 else sorted(set(d["tickers"]) | set(found))
                m = re.search(r"공시일: (\d{4}-\d{2}-\d{2})", text)
                date = m.group(1) if m else d["date"]           # 공시 표의 행은 행마다 공시일이 다르다
                for piece in chunk_section(text):
                    self.chunks.append(Chunk(f"{d['doc_id']}#c{n}", d["doc_id"], d["title"], sec.heading, piece, cls,
                                             tickers, date, d["category"], d.get("source", ""),
                                             {k: d[k] for k in ("rating", "target") if k in d} | ({"ocr_damaged": True} if "□" in piece else {})))
                    n += 1
            rep.clean.append({"doc_id": d["doc_id"], "class": d["class"], "sections": len(sections), "chunks": n})
        t2 = time.perf_counter()
        self._bm25 = BM25([c.search_text for c in self.chunks])
        self._vecs = [self.embedder.embed(c.search_text) for c in self.chunks]
        rep.ms = {"raw": round((t1 - t0) * 1000, 1), "clean": round((t2 - t1) * 1000, 1),
                  "index": round((time.perf_counter() - t2) * 1000, 1)}
        return self

    # ------------------------------------------------------------------ 검색
    def search(self, query: str, max_class: str = "public", tickers: list[str] | None = None, k: int = 4,
               categories: tuple[str, ...] | None = None) -> list[dict]:
        allowed = [i for i, c in enumerate(self.chunks) if CLASS_RANK[c.cls] <= CLASS_RANK[max_class] and not c.meta.get("ocr_damaged")]
        if categories:
            allowed = [i for i in allowed if self.chunks[i].category.startswith(categories)]
        if tickers:
            scoped = [i for i in allowed if set(tickers) & set(self.chunks[i].tickers)]
            allowed = scoped or allowed
        if not allowed:
            return []
        qv = self.embedder.embed(query)
        bm = sorted(allowed, key=lambda i: -self._bm25.score(query, i))
        vs = {i: cosine(qv, self._vecs[i]) for i in allowed}
        vr = sorted(allowed, key=lambda i: -vs[i])
        rrf: dict[int, float] = {}
        for rank_list in (bm[:20], vr[:20]):
            for r, i in enumerate(rank_list):
                rrf[i] = rrf.get(i, 0.0) + 1 / (RRF_K + r + 1)
        qw = set(words(query))
        scored = []
        for i in sorted(rrf, key=lambda i: -rrf[i])[:12]:
            c = self.chunks[i]
            cover = len(qw & set(words(c.search_text))) / max(len(qw), 1)
            tick = 0.15 if tickers and set(tickers) & set(c.tickers) else 0.0
            fresh = -0.1 if c.age_days(self.today) > STALE_DAYS and c.category.startswith("리서치") else 0.0
            scored.append((round(0.55 * cover + 0.35 * vs[i] + tick + fresh, 4), i))
        scored.sort(key=lambda t: (-t[0], t[1]))
        return [self.chunks[i].to_dict(self.today) | {"score": s} for s, i in scored[:k]]

    def get(self, chunk_id: str) -> Chunk | None:
        return next((c for c in self.chunks if c.chunk_id == chunk_id), None)

    def documents(self, max_class: str) -> list[dict]:
        out = []
        for d in self.docs.values():
            if CLASS_RANK[d["class"]] <= CLASS_RANK[max_class]:
                n = sum(1 for c in self.chunks if c.doc_id == d["doc_id"] and CLASS_RANK[c.cls] <= CLASS_RANK[max_class])
                out.append({k: d[k] for k in ("doc_id", "title", "category", "class", "date", "tickers", "source")} | {"chunks": n})
        return sorted(out, key=lambda x: x["date"], reverse=True)
