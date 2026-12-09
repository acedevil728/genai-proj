"""채점 스크립트 자체 점검: 정답을 그대로 낸 가짜 실행은 100%, 원본 Recipe ID 를 흘린 실행은 누출로 잡혀야 한다.

    python bench/test_score.py
"""
import csv
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bench import score  # noqa: E402

EVAL = score.EVAL_DIR


def fake_alarm_run(tmp, leak=False):
    split = json.loads((EVAL / "split.json").read_text(encoding="utf8"))
    ids = split["alarm"]["eval"]
    cases = {c["case_id"]: c for c in score.load_jsonl(EVAL / "eval_set.jsonl")}
    reg = score.registered_map()
    run = tmp / "alarm"
    for cid in ids:
        e = cases[cid]["expected"]
        d = run / "cases" / cid
        d.mkdir(parents=True)
        code = score.ALARM_RE.search(cases[cid]["input"]).group(0)
        res = {"verdict": e["verdict"], "category": e["category"],
               "candidates": [{"category": e["category"], "cause": "", "confidence": "high"}],
               "alarm_registered": reg.get(code),
               "code_locations": [{"file": "", "class": c, "method": m, "line": None} for c, m in e["code_locations"]],
               "evidence": [], "root_cause": "", "actions": []}
        (d / "report.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf8")
        (d / "case_meta.json").write_text(json.dumps({"ok": True}), encoding="utf8")
        text = cases[cid]["input"] if leak else "<RCP_001> masked"
        (d / "trace.jsonl").write_text(json.dumps({"type": "message", "role": "user", "text": text}, ensure_ascii=False) + "\n", encoding="utf8")
    (run / "run_meta.json").write_text(json.dumps({"run_id": "selftest", "agent": "oracle", "item": "alarm", "set": "eval",
                                                   "tag": "t", "case_ids": ids}), encoding="utf8")
    return run


def fake_consistency_run(tmp):
    split = json.loads((EVAL / "split.json").read_text(encoding="utf8"))
    with open(EVAL / "alarm_in_code_truth.csv", encoding="utf-8-sig") as f:
        truth = list(csv.DictReader(f))
    run = tmp / "cons"
    for m in split["consistency"]["eval"]:
        d = run / "cases" / m
        d.mkdir(parents=True)
        fs = [{"alarm_code": r["alarm_code"], "type": r["mismatch_tags"], "file": None, "line": None, "evidence": "", "action": ""}
              for r in truth if r["module"] == m and r["mismatch_tags"]]
        (d / "report.json").write_text(json.dumps({"modules": [m], "findings": fs}), encoding="utf8")
    (run / "run_meta.json").write_text(json.dumps({"run_id": "selftest", "agent": "oracle", "item": "consistency", "set": "eval",
                                                   "tag": "t", "case_ids": split["consistency"]["eval"]}), encoding="utf8")
    return run


def main():
    tmp = Path(tempfile.mkdtemp())
    try:
        s = score.score_run(fake_alarm_run(tmp))
        assert s["accuracy"] == 100.0 and s["top3_acc"] == 100.0 and s["code_loc_acc"] == 100.0, s
        assert s["recipe_leaks"] == 0, s
        s2 = score.score_run(fake_alarm_run(tmp / "leak", leak=True))
        assert s2["recipe_leaks"] > 0, s2
        c = score.score_run(fake_consistency_run(tmp))
        assert c["recall"] == 100.0 and c["false_positives"] == 0, c
        print(f"ok: 정답 그대로 → 맞음 {s['accuracy']}%, 코드 위치 {s['code_loc_acc']}%, 누출 0 / "
              f"원본 흘림 → 누출 {s2['recipe_leaks']}건 / 아이템 2 재현율 {c['recall']}% (심은 불일치 {c['truth']}건)")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
