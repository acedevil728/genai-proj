"""개선 5 (반론 검토 단계) 확인.

    python bench/check_imp5.py static                    # API 없이: 가짜 LLM 으로 유지·수정·잘못된 수정 세 경우
    (static 은 반론 검토가 들어 있을 때만 쓴다. 개선 5 는 되돌렸으므로 지금은 run 만 의미가 있다)
    python bench/check_imp5.py run <새 run> <기준 run>    # 실행 결과: 검토가 무엇을 바꿨고 맞게·틀리게 바뀐 것은 몇 건인가
"""
import csv
import json
import re
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pht_agent import runner  # noqa: E402

SAMPLE = Path(__file__).parent / "runs" / "20261211-083243_alarm_eval_imp4-high" / "cases" / "C003" / "report.md"
WATCH = ["C001", "C004", "C005", "X01"]   # 기록지 3-5: 지금 맞는 FTP 문항 (+ 정상 범위·정상 사유는 유형으로 셈)


class FakeProvider:
    """1번째 호출: 리포트, 2번째 호출(검토): 정해 둔 답"""

    def __init__(self, report, review_text):
        self.replies = [report, review_text]

    def chat(self, system, tool_specs, messages):
        text = self.replies.pop(0) if self.replies else "끝"
        return NS(content=[NS(type="text", text=text)], stop_reason="end_turn", model="fake",
                  usage=NS(input_tokens=0, output_tokens=0))


def fake_run(report, review_text):
    runner.ClaudeProvider = lambda *a: FakeProvider(report, review_text)
    with tempfile.TemporaryDirectory() as d:
        out = runner.run_case("alarm", "COL-E-1003 테스트", Path(d))
        events = [json.loads(line) for line in (Path(d) / "trace.jsonl").read_text(encoding="utf8").splitlines()]
    return out, [e for e in events if e.get("type") == "review"]


def static():
    report = SAMPLE.read_text(encoding="utf8")
    fixed = re.sub(r'"category":\s*"OTHER"', '"category": "FTP_ACCOUNT"', report)
    assert fixed != report
    keep, ev_keep = fake_run(report, "검토 결과: 유지\n경쟁 후보 FTP_ACCOUNT 는 계정 변경 근거가 없음")
    change, ev_change = fake_run(report, "검토 결과: 수정\n530 은 인증 실패라 계정 쪽이 더 잘 설명함\n\n" + fixed)
    broken, ev_broken = fake_run(report, "검토 결과: 수정\n바꾸겠다 (리포트 없음)")
    checks = {
        "검토 요청 파일이 있고 설정 지문에 들어감": runner.REVIEW["alarm"].exists() and "review" in runner.META(),
        "유지: 검토 전 리포트(OTHER) 그대로": keep["result"]["category"] == "OTHER" and keep["report_md"] == report,
        "유지: 검토 기록 changed=False": ev_keep and ev_keep[0]["changed"] is False,
        "수정: 새 리포트(FTP_ACCOUNT)로 바뀜": change["result"]["category"] == "FTP_ACCOUNT",
        "수정: 검토 기록 before OTHER → after FTP_ACCOUNT": ev_change and (ev_change[0]["before"], ev_change[0]["after"]) == ("OTHER", "FTP_ACCOUNT"),
        "잘못된 수정(리포트 없음): 검토 전 리포트 유지": broken["result"]["category"] == "OTHER" and ev_broken[0]["changed"] is False,
        "LLM 호출 = 리포트 1 + 검토 1": keep["usage"]["llm_calls"] == 2,
    }
    for k, v in checks.items():
        print(("통과 " if v else "실패 ") + k)
    print("설정 지문", runner.config_hash())
    return all(checks.values())


def rows(run):
    with open(Path(run) / "scores.csv", encoding="utf-8-sig") as f:
        return {r["case_id"]: r for r in csv.DictReader(f)}


def reviews(run, cid):
    p = Path(run) / "cases" / cid / "trace.jsonl"
    return [e for e in map(json.loads, p.read_text(encoding="utf8").splitlines()) if e.get("type") == "review"]


def run(new, base):
    n, b = rows(new), rows(base)
    sn = json.loads((Path(new) / "summary.json").read_text(encoding="utf8"))
    sb = json.loads((Path(base) / "summary.json").read_text(encoding="utf8"))
    meta = json.loads((Path(new) / "run_meta.json").read_text(encoding="utf8"))["agent_meta"]
    ok = lambda rs, c: rs[c]["correct"] == "True"   # noqa: E731
    print(f"effort {meta.get('effort')} · 설정 지문 {meta.get('config_hash')} · 검토 {meta.get('review')}")
    print(f"맞음 {sb['correct']} → {sn['correct']}/{len(n)} · 4칸 {sb['four_box']} → {sn['four_box']}")
    print(f"필수 근거 {sb['evidence_coverage']} → {sn['evidence_coverage']} · Tool 호출/건 {sb['tool_calls_avg']} → {sn['tool_calls_avg']}"
          f" · LLM 호출/건 {sb.get('llm_calls_avg')} → {sn.get('llm_calls_avg')} · 건당 ${sb['cost_per_case']} → ${sn['cost_per_case']}"
          f" · {sb['elapsed_avg_sec']} → {sn['elapsed_avg_sec']}초")
    print("풀림:", [c for c in n if ok(n, c) and not ok(b, c)], "| 나빠짐:", [c for c in n if not ok(n, c) and ok(b, c)])
    done = {c: reviews(new, c) for c in n}
    print(f"검토를 거친 문항 {sum(1 for v in done.values() if v)}/{len(n)} (검증 실패로 검토 못 함: {[c for c, v in done.items() if not v]})")
    changed = {c: v[0] for c, v in done.items() if v and v[0]["changed"]}
    bad_fix = [c for c, v in done.items() if v and "수정" in v[0]["head"] and not v[0]["changed"]]
    print(f"검토로 바뀐 리포트 {len(changed)}건 · '수정'이지만 새 리포트가 검증 실패해 그대로 {bad_fix}")
    for c, e in changed.items():
        exp = n[c]["exp_category"]
        right = lambda cat: (cat or "") == exp   # noqa: E731
        print(f"  {c} {n[c]['type']}: {e['before']} → {e['after']} (정답 {exp}) · "
              f"{'맞게 바뀜' if right(e['after']) and not right(e['before']) else '틀리게 바뀜' if right(e['before']) else '틀림 → 틀림'}")
    normal = [c for c in n if n[c]["type"] in ("정상 사유", "정상 범위")]
    print("정상 범위·정상 사유:", f"{sum(ok(n, c) for c in normal)}/{len(normal)}", "| 지켜볼 FTP:", {c: ok(n, c) for c in WATCH})
    for c in [c for c in n if not ok(n, c)]:
        r = n[c]
        print(f"  틀림 {c} {r['type']}: 낸 것 {r['got_verdict']}/{r['got_category']} (정답 {r['exp_category']}) · Tool {r['tool_calls']} · 근거 {r['evidence_hit']}/{r['evidence_checkable']}")


if __name__ == "__main__":
    if sys.argv[1] == "static":
        sys.exit(0 if static() else 1)
    run(sys.argv[2], sys.argv[3])
