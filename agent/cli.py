"""명령줄 실행.

    python cli.py check                         설정·데이터·Tool 확인 (API 호출 없음)
    python cli.py analyze "<알람 로그 한 줄 또는 JSON>"
    python cli.py analyze --file alarm.txt
    python cli.py consistency COL
결과는 out/<시각>_<아이템>/ 에 report.md, report.json, trace.jsonl 로 남는다.
"""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8")

OUT = Path(__file__).resolve().parent / "out"


def cmd_check():
    import tools
    from pht_agent import code_index
    from pht_agent.config import settings
    from pht_agent.paths import DB_PATH, SPLUNK_DIR
    from pht_agent.runner import config_hash
    s = settings()  # 키가 없으면 여기서 멈춤 (값은 출력 안 함)
    print(f"Provider {s.provider} · 모델 {s.model} · effort {s.effort} · Recipe 마스킹 {'켬' if s.mask_recipe else '끔'}")
    print("API 키: 있음 (값은 표시하지 않음)")
    print(f"DB {'있음' if DB_PATH.exists() else '없음 — python ../simulator/generator/build_all.py'} · "
          f"Splunk 로그 {len(list(SPLUNK_DIR.glob('*.jsonl')))}일치")
    print(f"코드 속 알람 발생 위치 {len(code_index.sites())}곳 · 알람 마스터 {len(code_index.master())}건")
    print(f"아이템 1 Tool: {', '.join(tools.ALARM_TOOLS)}")
    print(f"아이템 2 Tool: {', '.join(tools.CONSISTENCY_TOOLS)}")
    print(f"설정 지문(config_hash): {config_hash()}")


def show_trace(out_dir: Path):
    for line in (out_dir / "trace.jsonl").read_text(encoding="utf8").splitlines():
        ev = json.loads(line)
        if ev["type"] == "tool_call":
            inp = json.dumps(ev["input"], ensure_ascii=False)
            print(f"  · {ev['name']} {inp[:110]}{'' if ev['ok'] else '  [오류]'}")


def run(item: str, text: str):
    from pht_agent import runner
    out = OUT / f"{datetime.now():%Y%m%d-%H%M%S}_{item}"
    out.mkdir(parents=True)
    print(f"분석 중… (호출 기록: {out / 'trace.jsonl'})")
    r = runner.run_case(item, text, out)
    (out / "report.md").write_text(r["report_md"], encoding="utf8")
    (out / "report.json").write_text(json.dumps(r["result"], ensure_ascii=False, indent=2), encoding="utf8")
    show_trace(out)
    res, u = r["result"], r["usage"]
    if item == "alarm":
        print(f"\n판정 {res['verdict']} · 원인 {res['category']} · 마스터 등록 {res['alarm_registered']}")
        print(f"원인: {res['root_cause']}")
    else:
        print(f"\n불일치 {len(res['findings'])}건: " + ", ".join(f"{f['alarm_code']}({f['type']})" for f in res["findings"]))
    print(f"LLM {u['llm_calls']}회 · Tool {u['tool_calls']}회 · 토큰 입력 {u.get('input_tokens', 0):,} "
          f"(캐시 읽기 {u.get('cache_read', 0):,}) / 출력 {u.get('output_tokens', 0):,} · 종료 {r['stop']}")
    if r["validation_errors"]:
        print("검증 오류:", r["validation_errors"])
    print(f"리포트: {out / 'report.md'}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    a = sub.add_parser("analyze")
    a.add_argument("alarm", nargs="?")
    a.add_argument("--file")
    c = sub.add_parser("consistency")
    c.add_argument("module")
    args = ap.parse_args()
    if args.cmd == "check":
        cmd_check()
    elif args.cmd == "analyze":
        text = Path(args.file).read_text(encoding="utf-8-sig") if args.file else args.alarm
        if not text:
            sys.exit("알람 문장이나 --file 이 필요")
        run("alarm", text)
    else:
        run("consistency", args.module.upper())


if __name__ == "__main__":
    main()
