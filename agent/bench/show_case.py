"""케이스 하나 들여다보기: 입력 → Tool 호출 순서 → 판정 → 정답과 비교.

    python bench/show_case.py bench/runs/<run 폴더> C001
    python bench/show_case.py bench/runs/<run 폴더> C001 --full    # Tool 결과도 앞부분 출력
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")
from bench import score  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir")
    ap.add_argument("case_id")
    ap.add_argument("--full", action="store_true")
    a = ap.parse_args()
    d = Path(a.run_dir) / "cases" / a.case_id
    events = score.load_jsonl(d / "trace.jsonl")
    res = score.load_json(d / "report.json", {}) or {}
    meta = score.load_json(d / "case_meta.json", {}) or {}
    exp = next((c for c in score.all_cases() if c["case_id"] == a.case_id), None)

    if exp:
        print(f"[{a.case_id}] {exp['scenario']} · {exp['type']} · 입력 {exp['input_format']}")
        print("입력:", exp["input"][:400], "\n")
    calls = [e for e in events if e["type"] == "tool_call"]
    print(f"Tool 호출 {len(calls)}회")
    for i, e in enumerate(calls, 1):
        inp = {k: v for k, v in e["input"].items() if v not in (None, "", [])}
        print(f" {i:2d}. {e['name']:<14} {json.dumps(inp, ensure_ascii=False)[:150]}{'' if e['ok'] else '  ← 오류'}")
        if a.full or not e["ok"]:
            print("      →", e["output"][:300].replace("\n", " "))
    print()
    print(f"판정 {res.get('verdict')} · 카테고리 {res.get('category')} · 마스터 등록 {res.get('alarm_registered')}")
    print(f"원인: {res.get('root_cause', '')[:300]}")
    for c in res.get("candidates") or []:
        print(f"  후보 {c.get('category')} ({c.get('confidence')}) {c.get('cause', '')[:80]}")
    if exp:
        e = exp["expected"]
        ok = res.get("verdict") == e["verdict"] and res.get("category") == e["category"]
        print(f"\n정답: {e['verdict']} · {e['category']} → {'맞음' if ok else '틀림'}")
        print(f"정답 원인: {e['root_cause'][:200]}")
        hit, n = score.evidence_coverage(e["required_evidence"], calls)
        print(f"필수 근거 확보 {hit}/{n} (호출 기록 기준)")
        for item in e["required_evidence"]:
            cs = score.evidence_checks(item)
            mark = "-" if not cs else ("O" if all(score.check_ok(k, v, calls) for k, v in cs) else "X")
            print(f"  [{mark}] {item}")
    u = meta.get("usage") or {}
    print(f"\nLLM {u.get('llm_calls')}회 · 시간 {meta.get('elapsed_sec')}초 · 종료 {meta.get('stop')}"
          f"{' · 검증 오류 ' + str(meta.get('validation_errors')) if meta.get('validation_errors') else ''}")


if __name__ == "__main__":
    main()
