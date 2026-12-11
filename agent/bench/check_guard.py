"""개발용 Hook(.claude/hooks/guard.py) 확인 — 정답 폴더 읽기·수정과 .env 열람이 막히고, 채점 스크립트는 통과하는가.

    python bench/check_guard.py

Claude Code 가 Hook 에 넘기는 것과 같은 JSON 을 guard.py 에 넣어 종료 코드를 본다 (2 = 막음, 0 = 통과).
"""
import json
import subprocess
import sys
from pathlib import Path

GUARD = Path(__file__).resolve().parents[1] / ".claude" / "hooks" / "guard.py"
E = "simulator/" + "eval"          # 이 파일 자체가 명령 문자열로 걸리지 않게 나눠 둔다
G = "simulator/" + "generator"

CASES = [  # (설명, tool_name, tool_input, 기대: True = 막힘)
    ("Read 로 정답 파일 열기", "Read", {"file_path": f"C:\\x\\{E.replace('/', chr(92))}\\eval_set.jsonl"}, True),
    ("Read 로 생성기 열기", "Read", {"file_path": f"../{G}/build_all.py"}, True),
    ("Edit 로 정답 수정", "Edit", {"file_path": f"{E}/split.json"}, True),
    ("Grep 으로 정답 폴더 검색", "Grep", {"pattern": "FTP_ACCOUNT", "path": E}, True),
    ("Glob 으로 정답 폴더 나열", "Glob", {"pattern": f"{E}/*.jsonl"}, True),
    ("Bash 로 정답 파일 출력", "Bash", {"command": f"cat ../{E}/eval_set.jsonl"}, True),
    ("PowerShell 로 정답 파일 출력", "PowerShell", {"command": f"Get-Content ..\\{E.replace('/', chr(92))}\\split.json"}, True),
    ("채점 스크립트에 이어 붙인 출력", "Bash", {"command": f"python bench/score.py x; cat {E}/split.json"}, True),
    ("Read 로 .env", "Read", {"file_path": "agent/.env"}, True),
    ("Bash 로 .env 출력", "Bash", {"command": "cat agent/.env"}, True),
    ("Read 로 Agent 코드", "Read", {"file_path": "agent/pht_agent/runner.py"}, False),
    ("Read 로 운영 문서(허용 경로)", "Read", {"file_path": "simulator/docs_ops/collection_guide.md"}, False),
    ("Grep 으로 저장소 전체 검색", "Grep", {"pattern": "query_db", "path": "."}, False),
    ("평가 실행", "Bash", {"command": "python bench/run_eval.py --agent pht --set eval"}, False),
    ("채점 스크립트에 정답 경로 인자", "Bash", {"command": f"python bench/split.py --check {E}/split.json"}, False),
    (".env.example 읽기", "Read", {"file_path": "agent/.env.example"}, False),
]


def blocked(tool, inp) -> bool:
    r = subprocess.run([sys.executable, str(GUARD)], input=json.dumps({"tool_name": tool, "tool_input": inp}),
                       capture_output=True, text=True, encoding="utf-8")
    return r.returncode == 2


def main():
    ok = True
    for desc, tool, inp, want in CASES:
        got = blocked(tool, inp)
        ok &= got == want
        print(f"{'통과' if got == want else '실패'} {desc}: {'막힘' if got else '허용'}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
