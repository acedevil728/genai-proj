"""평가셋 질문(입력만)을 화면용으로 내보낸다 → agent/examples/eval_questions.jsonl

정답(원인·카테고리·근거)은 넣지 않는다. 테스트셋은 개선을 마칠 때까지 열지 않으므로 넣지 않는다.
Agent 서비스는 이 파일만 읽어 /v1/examples 로 보여 준다 (정답 폴더를 읽지 않음).

    python bench/export_questions.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bench.score import EVAL_DIR, all_cases  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "examples" / "eval_questions.jsonl"


def main():
    split = json.loads((EVAL_DIR / "split.json").read_text(encoding="utf8"))
    ids = set(split["alarm"]["eval"])
    rows = [{"case_id": c["case_id"], "type": c["type"], "input_format": c["input_format"], "input": c["input"]}
            for c in all_cases() if c["case_id"] in ids]
    rows.sort(key=lambda r: r["case_id"])
    with open(OUT, "w", encoding="utf8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"{OUT}: 평가셋 질문 {len(rows)}건 (정답·테스트셋 제외)")


if __name__ == "__main__":
    main()
