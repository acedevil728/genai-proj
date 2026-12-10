"""유사 사례·운영 문서 검색 (RAG v0: BM25 만, 직접 구현).

색인: ① 과거 조치 이력(TB_ACTION_HIST + 해당 알람 정보) ② 운영 문서(docs_ops)의 '##' 섹션 — 문서 제목을 붙여 청크.
토큰: 영문·숫자·알람코드는 단어 그대로, 한글은 단어 + 2글자 조각 (조사가 붙어도 걸리게).
개선 후보(하나씩): 검색어 바꾸기, 임베딩(e5-small) + RRF, 알람 코드·모듈 필터.
"""
import math
import re
import sqlite3
from collections import Counter
from functools import lru_cache

from pht_agent.paths import DB_PATH, DOCS_DIR

TOKEN_RE = re.compile(r"[A-Za-z0-9_]+(?:[-.][A-Za-z0-9_]+)*|[가-힣]+")
K1, B = 1.5, 0.75

SPEC = {
    "name": "search_cases",
    "description": (
        "과거 조치 이력(2026-05~, 원인·원인 카테고리·조치)과 운영 문서 섹션을 키워드 검색(BM25)한다.\n"
        "쓰는 때: 비슷한 알람의 과거 원인·조치를 볼 때, 운영 기준·절차를 찾을 때.\n"
        "source: 'cases'(조치 이력만) / 'docs'(운영 문서만) / null(둘 다). 결과는 점수순 top_k(기본 5, 최대 10).\n"
        "검색어에는 알람 코드, 설비·서버, 증상 핵심어를 넣는다 (예: 'COL-E-1003 FTP Login incorrect').\n"
        "과거 사례는 참고일 뿐이다 — 이번 알람의 로그·DB 근거로 확인하지 않은 원인을 사례만 보고 고르지 말 것. "
        "과거에 없던 유형일 수도 있다."
    ),
    "input_schema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["query", "source", "top_k"],
        "properties": {
            "query": {"type": "string"},
            "source": {"type": ["string", "null"], "description": "cases | docs | null(둘 다)"},
            "top_k": {"type": ["integer", "null"]},
        },
    },
}


def tokenize(text: str) -> list:
    out = []
    for w in TOKEN_RE.findall(text.lower()):
        out.append(w)
        if re.match(r"[가-힣]", w) and len(w) > 2:
            out += [w[i:i + 2] for i in range(len(w) - 1)]
    return out


@lru_cache(maxsize=1)
def corpus() -> list:
    docs = []
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    try:
        rows = con.execute(
            "SELECT a.ACTION_ID, a.ACTION_DT, a.ROOT_CAUSE, a.CAUSE_CATEGORY, a.ACTION_DESC, "
            "h.ALARM_CODE, h.SERVER_ID, h.EQP_ID, h.MESSAGE "
            "FROM TB_ACTION_HIST a LEFT JOIN TB_ALARM_HIST h ON h.ALARM_ID = a.ALARM_ID ORDER BY a.ACTION_ID").fetchall()
    finally:
        con.close()
    for aid, dt, cause, cat, action, code, server, eqp, msg in rows:
        text = f"{code or ''} {msg or ''} 원인: {cause} 카테고리: {cat} 조치: {action} {server or ''} {eqp or ''}"
        docs.append({"id": aid, "source": "cases", "title": f"{code or '?'} 조치 이력 ({dt[:10]})",
                     "meta": {"date": dt, "alarm_code": code, "category": cat, "server": server, "eqp": eqp},
                     "text": text})
    for f in sorted(DOCS_DIR.iterdir()):
        if f.suffix not in (".md", ".txt", ".csv"):
            continue
        body = f.read_text(encoding="utf-8-sig")
        title = body.splitlines()[0].lstrip("# ").strip() if body else f.stem
        parts = re.split(r"(?m)^## ", body) if f.suffix == ".md" else [body]
        for i, part in enumerate(parts):
            sec = part.splitlines()[0].strip() if i else "(머리말)"
            text = f"{title} {sec}\n{part}"
            docs.append({"id": f"{f.name}#{i}", "source": "docs", "title": f"{f.name} — {sec}", "meta": {"file": f.name},
                         "text": text[:3000]})
    for d in docs:
        d["tf"] = Counter(tokenize(d["text"]))
        d["len"] = sum(d["tf"].values())
    return docs


@lru_cache(maxsize=1)
def idf() -> tuple:
    docs = corpus()
    df = Counter()
    for d in docs:
        df.update(d["tf"].keys())
    n = len(docs)
    return {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}, sum(d["len"] for d in docs) / n


def run(query: str, source=None, top_k=None) -> dict:
    if not query or not query.strip():
        return {"error": "query 가 비었음"}
    if source not in (None, "cases", "docs"):
        return {"error": "source 는 cases / docs / null"}
    k = max(1, min(int(top_k or 5), 10))
    idf_map, avg = idf()
    q = tokenize(query)
    scored = []
    for d in corpus():
        if source and d["source"] != source:
            continue
        s = 0.0
        for t in q:
            tf = d["tf"].get(t)
            if tf:
                s += idf_map[t] * tf * (K1 + 1) / (tf + K1 * (1 - B + B * d["len"] / avg))
        if s > 0:
            scored.append((s, d))
    scored.sort(key=lambda x: -x[0])
    results = [{"id": d["id"], "source": d["source"], "title": d["title"], "score": round(s, 2), "meta": d["meta"],
                "text": d["text"][:600]} for s, d in scored[:k]]
    out = {"results": results}
    if not results:
        out["note"] = "검색 결과 없음 — 다른 핵심어로 다시 찾거나, 처음 보는 유형일 수 있음"
    return out


if __name__ == "__main__":
    import sys
    from tools._cli import main
    main(sys.modules[__name__])
