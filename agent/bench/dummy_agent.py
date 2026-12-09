"""파이프라인 점검용 가짜 Agent — LLM·Tool 을 부르지 않고 항상 같은 답을 낸다 (점수 바닥값 확인용)."""
import json


def META():
    return {"name": "dummy", "model": None, "note": "항상 fault / OTHER"}


def run_case(item, input_text, out_dir):
    trace = [
        {"type": "system", "text": "dummy"},
        {"type": "message", "role": "user", "text": input_text[:200]},
        {"type": "tool_call", "name": "noop", "input": {}, "ok": True, "output": ""},
        {"type": "usage", "input_tokens": 0, "output_tokens": 0},
    ]
    with open(out_dir / "trace.jsonl", "w", encoding="utf8") as f:
        for ev in trace:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    if item == "alarm":
        result = {"verdict": "fault", "category": "OTHER", "candidates": [], "alarm_registered": None,
                  "code_locations": [], "evidence": [], "root_cause": "", "actions": []}
    else:
        result = {"modules": [input_text], "findings": []}
    return {"result": result, "report_md": "# dummy\n", "usage": {"input_tokens": 0, "output_tokens": 0}, "stop": "end_turn"}
