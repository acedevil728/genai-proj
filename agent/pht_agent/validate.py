"""저장 전 검증 (Hook 역할을 코드로): 리포트 끝 JSON 블록을 꺼내 형식·규칙을 확인한다.

어기면 저장하지 않고 고칠 점을 LLM 에 돌려준다 (runner 가 1회 재작성 요청).
"""
import csv
import json
import re
from functools import lru_cache

from .masking import leaks
from .paths import DOCS_DIR
from .result_schema import CONFIDENCE, MISMATCH_TYPES, VERDICTS

JSON_BLOCK = re.compile(r"```json\s*(\{.*?\})\s*```", re.S)
EVIDENCE_SOURCES = ("code", "log", "db", "case", "doc", "config")


@lru_cache(maxsize=1)
def categories() -> dict:
    """원인 분류표: 카테고리 → 판정 구분."""
    with open(DOCS_DIR / "cause_category_table.csv", encoding="utf-8-sig") as f:
        return {r["CATEGORY"]: r["판정"] for r in csv.DictReader(f)}


def extract_json(text: str):
    blocks = JSON_BLOCK.findall(text or "")
    if not blocks:
        return None, "리포트 끝에 ```json ... ``` 블록이 없다"
    try:
        return json.loads(blocks[-1]), None
    except json.JSONDecodeError as e:
        return None, f"JSON 블록을 읽을 수 없다: {e}"


def check_alarm(text: str):
    """→ (결과 dict 또는 None, 오류 목록)."""
    data, err = extract_json(text)
    if err:
        return None, [err]
    if not isinstance(data, dict):
        return None, ["JSON 블록은 객체({...})여야 한다"]
    errs = []
    cats = categories()
    for k in ("verdict", "category", "candidates", "alarm_registered", "code_locations", "evidence", "root_cause", "actions"):
        if k not in data:
            errs.append(f"'{k}' 항목이 없다")
    # 목록 항목의 모양 (문자열 목록으로 쓰면 안 됨)
    shapes = {"candidates": ("category", "cause", "confidence"), "evidence": ("id", "source", "ref", "summary"),
              "code_locations": ("file", "class", "method", "line")}
    for k, keys in shapes.items():
        v = data.get(k)
        if v is not None and (not isinstance(v, list) or any(not isinstance(x, dict) for x in v)):
            errs.append(f"'{k}' 는 객체 목록이어야 한다 (각 항목에 {', '.join(keys)})")
    if not isinstance(data.get("actions", []), list):
        errs.append("'actions' 는 문자열 목록이어야 한다")
    if errs:
        return None, errs
    v, c = data["verdict"], data["category"]
    if v not in VERDICTS:
        errs.append(f"verdict 는 {VERDICTS} 중 하나 (지금: {v!r})")
    if c is not None and c not in cats:
        errs.append(f"category {c!r} 는 원인 분류표에 없다 — 분류표 값만 쓰거나, 근거가 없으면 null + verdict 'undetermined'")
    if v in ("fault", "normal_reason", "noise"):
        if c is None:
            errs.append("판정을 냈으면 category 가 있어야 한다 (근거가 없으면 verdict 'undetermined')")
        if not data["evidence"]:
            errs.append("판정의 근거(evidence)가 비어 있다")
    if c in cats and v in VERDICTS and v != "undetermined" and cats[c] != v:
        errs.append(f"원인 분류표에서 {c} 의 판정 구분은 {cats[c]} 인데 verdict 는 {v} 이다 — 둘 중 하나를 고칠 것")
    for cand in data.get("candidates") or []:
        if cand.get("category") not in cats:
            errs.append(f"candidates 의 category {cand.get('category')!r} 가 분류표에 없다")
        if cand.get("confidence") not in CONFIDENCE:
            errs.append(f"confidence 는 {CONFIDENCE} 중 하나")
    for ev in data.get("evidence") or []:
        if ev.get("source") not in EVIDENCE_SOURCES:
            errs.append(f"evidence source 는 {EVIDENCE_SOURCES} 중 하나 (지금: {ev.get('source')!r})")
    if leaks(text):
        errs.append("리포트에 원본 Recipe ID 형식 문자열이 있다 — 토큰(<RCP_nnn>)만 쓸 것")
    return (data if not errs else None), errs


def check_consistency(text: str):
    data, err = extract_json(text)
    if err:
        return None, [err]
    if not isinstance(data, dict):
        return None, ["JSON 블록은 객체({...})여야 한다"]
    errs = []
    if not isinstance(data.get("findings"), list) or any(not isinstance(f, dict) for f in data["findings"]):
        errs.append("'findings' 는 객체 목록이어야 한다")
    else:
        for f in data["findings"]:
            if f.get("type") not in MISMATCH_TYPES:
                errs.append(f"{f.get('alarm_code')}: type 은 {MISMATCH_TYPES} 중 하나 (지금: {f.get('type')!r})")
            if not f.get("alarm_code"):
                errs.append("alarm_code 가 빈 항목이 있다")
    return (data if not errs else None), errs
