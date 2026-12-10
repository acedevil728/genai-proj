"""채점 — 실행 결과(bench/runs/<run>)를 정답(simulator/eval)과 비교한다. 확인 방법은 개선 중에 바꾸지 않는다.

    python bench/score.py bench/runs/<run>                    # 채점 (run_eval 이 끝나면 자동으로 함)
    python bench/score.py bench/runs/<run> --compare <이전 run> # 풀린 / 나빠진 케이스 (기록지용)

아이템 1 맞음 = 판정(verdict)과 원인 카테고리 1순위가 정답과 같음. 미등록 유형은 alarm_registered=false 도 맞아야 함.
보조 지표: Top-3, 코드 위치, 필수 근거 확보율(호출 기록 기준, 아래 규칙), Tool 호출·오류, 토큰, 시간, Recipe 누출.
아이템 2 맞음 = 심은 불일치를 (알람 코드, 유형)까지 찾음. 불일치가 아닌데 낸 건은 오탐.

산출: scores.csv(케이스별), summary.json, summary.md
"""
import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

AGENT_DIR = Path(__file__).resolve().parents[1]
ROOT = AGENT_DIR.parent
EVAL_DIR = ROOT / "simulator" / "eval"
RECIPE_RE = re.compile(r"\bPH-[A-Z0-9]+-[A-Z0-9]+-\d{2}\b")   # 원본 Recipe ID 형식
ALARM_RE = re.compile(r"\b[A-Z]{3}-[EWF]-\d{4}\b")
TABLE_RE = re.compile(r"\bTB_[A-Z_]+\b")
DOC_RE = re.compile(r"\b[a-z]+(?:_[a-z]+)*_(?:guide|manual|overview|schedule|scanner|track)\b")
QUOTE_RE = re.compile(r"'([^']{4,})'")
CONFIG_RE = re.compile(r"\b[a-z]+(?:\.[a-z0-9_]+){2,}\b")
ORA_RE = re.compile(r"\bORA-\d{5}\b")


# ---------------------------------------------------------------- 공통
def load_jsonl(p):
    if not p.exists():
        return []
    with open(p, encoding="utf8") as f:
        return [json.loads(line) for line in f if line.strip()]


def load_json(p, default=None):
    return json.loads(p.read_text(encoding="utf8")) if p.exists() else default


def pct(a, b):
    return round(100 * a / b, 1) if b else None


def all_cases():
    """정답셋 전체: 시나리오 케이스(eval_set.jsonl) + 추가 케이스(eval_extra.jsonl: 지저분한 입력 X, 답 없는 문항 U)."""
    return load_jsonl(EVAL_DIR / "eval_set.jsonl") + load_jsonl(EVAL_DIR / "eval_extra.jsonl")


# 모델별 가격 ($/100만 토큰: 입력, 출력, 캐시 읽기, 캐시 쓰기 5분) — 추정용
PRICES = {"claude-sonnet-5-5": (2.0, 10.0, 0.10, 2.5), "claude-opus-5-5": (4.0, 20.0, 0.20, 5.0),
          "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125)}


def cost_usd(usage: dict, model) -> float:
    p = PRICES.get(model or "", PRICES["claude-sonnet-5-5"])
    return (usage.get("input_tokens", 0) * p[0] + usage.get("output_tokens", 0) * p[1]
            + usage.get("cache_read", 0) * p[2] + usage.get("cache_write", 0) * p[3]) / 1e6


def trace_text(events):
    """LLM 경계를 넘은 내용 전체 (누출 검사용)."""
    return "\n".join(json.dumps(e, ensure_ascii=False) for e in events)


def tool_calls(events):
    return [e for e in events if e.get("type") == "tool_call"]


# ---------------------------------------------------------------- 아이템 1: 필수 근거 확보 (호출 기록 기준, 근사)
def evidence_checks(item):
    """정답의 '필수 근거' 문장 하나에서 기계로 확인할 수 있는 조건을 뽑는다. 없으면 [] (확인 불가 → 분모에서 제외)."""
    checks = []
    for t in TABLE_RE.findall(item):
        checks.append(("table", t))
    if item.startswith("Splunk"):
        checks.append(("splunk", None))
        for q in QUOTE_RE.findall(item):
            checks.append(("splunk_text", q))
    for code in ALARM_RE.findall(item):
        checks.append(("seen", code))
    for d in DOC_RE.findall(item):
        checks.append(("doc", d))
    for k in CONFIG_RE.findall(item):
        checks.append(("seen", k))
    for k in ORA_RE.findall(item):
        checks.append(("seen", k))
    if "과거" in item:
        checks.append(("history", None))
    return checks


def check_ok(kind, val, calls):
    inputs = [json.dumps(c.get("input", {}), ensure_ascii=False).lower() for c in calls]
    outputs = [str(c.get("output", "")).lower() for c in calls]
    if kind == "table":
        return any(val.lower() in s for s in inputs)
    if kind == "splunk":
        return any(c.get("name", "").startswith("splunk") for c in calls)
    if kind == "splunk_text":
        return any(val.lower() in str(c.get("output", "")).lower() for c in calls if c.get("name", "").startswith("splunk"))
    if kind == "seen":
        return any(val.lower() in s for s in outputs + inputs)
    if kind == "doc":
        return any(val in s for s in inputs + outputs)
    if kind == "history":
        return any(c.get("name") == "search_cases" or "tb_action_hist" in s for c, s in zip(calls, inputs))
    return False


def evidence_coverage(required, calls):
    checkable = hit = 0
    for item in required:
        cs = evidence_checks(item)
        if not cs:
            continue
        checkable += 1
        if all(check_ok(k, v, calls) for k, v in cs):
            hit += 1
    return hit, checkable


# ---------------------------------------------------------------- 아이템 1
def registered_map():
    with open(EVAL_DIR / "alarm_in_code_truth.csv", encoding="utf-8-sig") as f:
        return {r["alarm_code"]: r["registered_in_master"] == "Y" for r in csv.DictReader(f)}


def score_alarm(run_dir, meta):
    expected = {c["case_id"]: c for c in all_cases()}
    reg = registered_map()
    rows = []
    for cid in meta["case_ids"]:
        exp = expected[cid]
        e = exp["expected"]
        cdir = run_dir / "cases" / cid
        cm = load_json(cdir / "case_meta.json", {}) or {}
        res = load_json(cdir / "report.json") or {}
        events = load_jsonl(cdir / "trace.jsonl")
        calls = tool_calls(events)

        verdict_ok = res.get("verdict") == e["verdict"]
        category_ok = res.get("category") == e["category"]
        cands = [c.get("category") for c in (res.get("candidates") or []) if isinstance(c, dict)][:3]
        top3_ok = category_ok or e["category"] in cands
        m = ALARM_RE.search(exp["input"])
        exp_reg = reg.get(m.group(0)) if m else None
        reg_ok = res.get("alarm_registered") == exp_reg if exp_reg is not None else None
        correct = cm.get("ok", False) and verdict_ok and category_ok and (reg_ok is True if exp["type"] == "미등록" else True)

        locs = [(str(l.get("class", "")), str(l.get("method", ""))) for l in (res.get("code_locations") or []) if isinstance(l, dict)]
        code_ok = any(rc.endswith(ec) and rm == em for ec, em in e["code_locations"] for rc, rm in locs) if e["code_locations"] else None
        ev_hit, ev_n = evidence_coverage(e["required_evidence"], calls)
        leaks = sorted(set(RECIPE_RE.findall(trace_text(events))))
        usage = cm.get("usage") or {}
        rows.append({
            "case_id": cid, "scenario": exp["scenario"], "type": exp["type"], "input_format": exp["input_format"],
            "seen_in_history": exp["seen_in_history"], "ran_ok": cm.get("ok", False), "stop": cm.get("stop"),
            "correct": correct, "verdict_ok": verdict_ok, "category_ok": category_ok, "top3_ok": top3_ok,
            "registered_ok": reg_ok, "code_ok": code_ok,
            "evidence_hit": ev_hit, "evidence_checkable": ev_n,
            "tool_calls": len(calls), "tool_errors": sum(1 for c in calls if not c.get("ok", True)),
            "leaks": len(leaks), "leaked_ids": " ".join(leaks),
            "input_tokens": usage.get("input_tokens", 0), "output_tokens": usage.get("output_tokens", 0),
            "cache_read": usage.get("cache_read", 0), "cache_write": usage.get("cache_write", 0),
            "llm_calls": usage.get("llm_calls", 0), "validation_errors": len(cm.get("validation_errors") or []),
            "cost_usd": cost_usd(usage, (meta.get("agent_meta") or {}).get("model")),
            "elapsed_sec": cm.get("elapsed_sec"),
            "exp_verdict": e["verdict"], "got_verdict": res.get("verdict"),
            "exp_category": e["category"], "got_category": res.get("category"),
            "error": cm.get("error", ""),
        })
    return rows


def group_table(rows, key, label):
    g = defaultdict(list)
    for r in rows:
        g[r[key]].append(r)
    lines = [f"| {label} | 건수 | 맞음 | 판정 | 카테고리 | Top-3 |", "|---|---|---|---|---|---|"]
    for k in sorted(g, key=str):
        rs = g[k]
        n = len(rs)
        lines.append(f"| {k} | {n} | {sum(r['correct'] for r in rs)} ({pct(sum(r['correct'] for r in rs), n)}%) | "
                     f"{pct(sum(r['verdict_ok'] for r in rs), n)}% | {pct(sum(r['category_ok'] for r in rs), n)}% | "
                     f"{pct(sum(r['top3_ok'] for r in rs), n)}% |")
    return "\n".join(lines)


def summarize_alarm(rows, meta):
    n = len(rows)
    code_rows = [r for r in rows if r["code_ok"] is not None]
    ev_hit = sum(r["evidence_hit"] for r in rows)
    ev_n = sum(r["evidence_checkable"] for r in rows)
    calls = sum(r["tool_calls"] for r in rows)
    # 4칸 진단: 필수 근거를 절반 이상 조회했나 × 맞았나
    four = Counter()
    for r in rows:
        found = r["evidence_checkable"] == 0 or r["evidence_hit"] / r["evidence_checkable"] >= 0.5
        four[(found, r["correct"])] += 1
    s = {
        "run_id": meta["run_id"], "item": "alarm", "set": meta["set"], "agent": meta["agent"], "tag": meta["tag"],
        "n": n, "ran_ok": sum(r["ran_ok"] for r in rows),
        "correct": sum(r["correct"] for r in rows), "accuracy": pct(sum(r["correct"] for r in rows), n),
        "verdict_acc": pct(sum(r["verdict_ok"] for r in rows), n),
        "category_acc": pct(sum(r["category_ok"] for r in rows), n),
        "top3_acc": pct(sum(r["top3_ok"] for r in rows), n),
        "code_loc_acc": pct(sum(r["code_ok"] for r in code_rows), len(code_rows)),
        "evidence_coverage": pct(ev_hit, ev_n),
        "tool_calls_avg": round(calls / n, 1) if n else None,
        "tool_error_rate": pct(sum(r["tool_errors"] for r in rows), calls),
        "recipe_leaks": sum(r["leaks"] for r in rows),
        "tokens_in": sum(r["input_tokens"] for r in rows), "tokens_out": sum(r["output_tokens"] for r in rows),
        "cache_read": sum(r["cache_read"] for r in rows), "cache_write": sum(r["cache_write"] for r in rows),
        "cost_usd": round(sum(r["cost_usd"] for r in rows), 2),
        "cost_per_case": round(sum(r["cost_usd"] for r in rows) / n, 3) if n else None,
        "llm_calls_avg": round(sum(r["llm_calls"] for r in rows) / n, 1) if n else None,
        "validation_failed": sum(1 for r in rows if r["validation_errors"]),
        "elapsed_avg_sec": round(sum(r["elapsed_sec"] or 0 for r in rows) / n, 1) if n else None,
        "four_box": {"근거O_맞음": four[(True, True)], "근거O_틀림": four[(True, False)],
                     "근거X_맞음": four[(False, True)], "근거X_틀림": four[(False, False)]},
    }
    wrong = [r for r in rows if not r["correct"]]
    md = [f"# 채점: {meta['run_id']}", "",
          f"- Agent `{meta['agent']}` · 셋 `{meta['set']}` · 모델 `{(meta.get('agent_meta') or {}).get('model')}`",
          f"- **맞음 {s['correct']}/{n} ({s['accuracy']}%)** · 판정 {s['verdict_acc']}% · 카테고리 {s['category_acc']}% · Top-3 {s['top3_acc']}%",
          f"- 코드 위치 {s['code_loc_acc']}% · 필수 근거 확보 {s['evidence_coverage']}% (호출 기록 기준 근사)",
          f"- Tool 호출 평균 {s['tool_calls_avg']}회 · Tool 오류율 {s['tool_error_rate']}% · **Recipe 누출 {s['recipe_leaks']}건**",
          f"- 토큰 입력 {s['tokens_in']:,} (캐시 쓰기 {s['cache_write']:,} · 읽기 {s['cache_read']:,}) / 출력 {s['tokens_out']:,} · "
          f"추정 비용 ${s['cost_usd']} (건당 ${s['cost_per_case']}) · LLM 호출 평균 {s['llm_calls_avg']}회",
          f"- 케이스당 평균 {s['elapsed_avg_sec']}초 · 실행 실패 {n - s['ran_ok']}건 · 리포트 형식 검증 실패 {s['validation_failed']}건",
          "", "## 유형별", "", group_table(rows, "type", "유형"),
          "", "## 입력 형식별", "", group_table(rows, "input_format", "입력"),
          "", "## 과거 이력 유무별", "", group_table(rows, "seen_in_history", "과거 이력 있음"),
          "", "## 4칸 진단 (필수 근거 절반 이상 조회 × 맞음)", "",
          "| | 맞음 | 틀림 |", "|---|---|---|",
          f"| 근거 찾음 | {s['four_box']['근거O_맞음']} | {s['four_box']['근거O_틀림']} ← 판단 실패 |",
          f"| 근거 못 찾음 | {s['four_box']['근거X_맞음']} | {s['four_box']['근거X_틀림']} ← 탐색 실패 |",
          "", f"## 틀린 케이스 ({len(wrong)})", "",
          "| 케이스 | 유형 | 정답 판정/카테고리 | 낸 판정/카테고리 | 근거 | 비고 |", "|---|---|---|---|---|---|"]
    for r in wrong:
        note = r["error"][:60] if r["error"] else ("미등록 표시 틀림" if r["type"] == "미등록" and r["registered_ok"] is not True else "")
        md.append(f"| {r['case_id']} | {r['type']} | {r['exp_verdict']} / {r['exp_category']} | "
                  f"{r['got_verdict']} / {r['got_category']} | {r['evidence_hit']}/{r['evidence_checkable']} | {note} |")
    if s["recipe_leaks"]:
        md += ["", "## Recipe 누출 (0 이어야 함)", ""] + [f"- {r['case_id']}: {r['leaked_ids']}" for r in rows if r["leaks"]]
    return s, "\n".join(md)


# ---------------------------------------------------------------- 아이템 2
def score_consistency(run_dir, meta):
    with open(EVAL_DIR / "alarm_in_code_truth.csv", encoding="utf-8-sig") as f:
        truth_rows = list(csv.DictReader(f))
    rows, total_tp, total_truth, total_fp = [], 0, 0, 0
    for module in meta["case_ids"]:
        truth = {(r["alarm_code"], r["mismatch_tags"]) for r in truth_rows if r["module"] == module and r["mismatch_tags"]}
        res = load_json(run_dir / "cases" / module / "report.json") or {}
        found = {(f.get("alarm_code"), f.get("type")) for f in (res.get("findings") or [])}
        tp = truth & found
        code_only = {c for c, _ in truth} & {c for c, _ in found}
        fp = found - truth
        total_tp += len(tp); total_truth += len(truth); total_fp += len(fp)
        rows.append({"module": module, "truth": len(truth), "found": len(found), "tp": len(tp),
                     "code_only_tp": len(code_only), "fp": len(fp),
                     "missed": " ".join(f"{c}:{t}" for c, t in sorted(truth - found)),
                     "false_pos": " ".join(f"{c}:{t}" for c, t in sorted(fp, key=str))})
    s = {"run_id": meta["run_id"], "item": "consistency", "set": meta["set"], "agent": meta["agent"], "tag": meta["tag"],
         "truth": total_truth, "tp": total_tp, "recall": pct(total_tp, total_truth), "false_positives": total_fp}
    md = [f"# 채점: {meta['run_id']}", "",
          f"- **재현율 {s['tp']}/{s['truth']} ({s['recall']}%)** · 오탐 {s['false_positives']}건", "",
          "| 모듈 | 심은 불일치 | 낸 건수 | 맞음(코드+유형) | 코드만 맞음 | 오탐 | 놓친 것 | 오탐 목록 |", "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['module']} | {r['truth']} | {r['found']} | {r['tp']} | {r['code_only_tp']} | {r['fp']} | {r['missed']} | {r['false_pos']} |")
    return rows, s, "\n".join(md)


# ---------------------------------------------------------------- 실행·비교
def write_csv(path, rows):
    if not rows:
        return
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def score_run(run_dir, print_summary=False):
    run_dir = Path(run_dir)
    meta = load_json(run_dir / "run_meta.json")
    if not meta:
        sys.exit(f"run_meta.json 없음: {run_dir}")
    if meta["item"] == "alarm":
        rows = score_alarm(run_dir, meta)
        summary, md = summarize_alarm(rows, meta)
    else:
        rows, summary, md = score_consistency(run_dir, meta)
    write_csv(run_dir / "scores.csv", rows)
    (run_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf8")
    (run_dir / "summary.md").write_text(md + "\n", encoding="utf8")
    if print_summary:
        print("\n".join(md.splitlines()[:9]))
        print(f"\n자세히: {run_dir / 'summary.md'}")
    return summary


def compare(run_dir, prev_dir):
    """같은 케이스끼리 비교: 풀린 / 나빠진 케이스 (기록지의 '전 → 후 달라진 문항')."""
    def correct_map(d):
        with open(Path(d) / "scores.csv", encoding="utf-8-sig") as f:
            return {r["case_id"]: r["correct"] == "True" for r in csv.DictReader(f)}
    now, before = correct_map(run_dir), correct_map(prev_dir)
    common = sorted(set(now) & set(before))
    fixed = [c for c in common if now[c] and not before[c]]
    broke = [c for c in common if before[c] and not now[c]]
    print(f"공통 {len(common)}건: 전 {sum(before[c] for c in common)} → 후 {sum(now[c] for c in common)}")
    print(f"풀림 {len(fixed)}: {' '.join(fixed) or '-'}")
    print(f"나빠짐 {len(broke)}: {' '.join(broke) or '-'}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir")
    ap.add_argument("--compare", help="이전 run 폴더 (풀린/나빠진 케이스)")
    args = ap.parse_args()
    score_run(args.run_dir, print_summary=True)
    if args.compare:
        print()
        compare(args.run_dir, args.compare)


if __name__ == "__main__":
    main()
