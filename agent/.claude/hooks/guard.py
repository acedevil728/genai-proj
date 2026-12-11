"""개발용 Claude Code PreToolUse Hook — 정답 폴더를 읽지도 고치지도 못하게 하고, .env 열람을 막는다.

Claude Code 가 Tool 을 쓰기 직전에 입력(JSON)을 stdin 으로 넘긴다. exit 2 면 막고, stderr 가 Claude 에 전달된다.
- 정답 폴더(simulator/eval, simulator/generator): Read·Edit·Write·Grep·Glob 의 경로와 Bash 명령에 들어 있으면 막는다.
  단, 정답을 읽는 것이 정해진 일인 채점·분할 스크립트(bench/score.py 등) 실행 명령은 허용한다.
- 루트·simulator 처럼 정답 폴더를 품은 폴더를 넓게 Grep·Glob 하는 경우는 simulator/.ignore 가 정답 폴더를 빼 준다 (ripgrep 이 따름).
"""
import json
import re
import sys
from pathlib import PurePath

PROTECTED = re.compile(r"simulator/+(eval|generator)(/|$|[\s\"'*])")
# 정답을 읽어도 되는 명령: 채점·분할·평가 실행·채점기 점검·문항 보기 (bench 스크립트만)
ALLOWED_SCRIPTS = re.compile(r"bench/+(score|split|run_eval|test_score|show_case)\.py\b")
FILE_TOOLS = ("Read", "Edit", "Write", "MultiEdit", "NotebookEdit", "Grep", "Glob")


def norm(s) -> str:
    return str(s or "").replace("\\", "/")


def main():
    sys.stderr.reconfigure(encoding="utf-8")   # Windows 기본(cp949) 대신 UTF-8 로 — Claude 에 전달되는 문구가 깨지지 않게
    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0
    tool = data.get("tool_name", "")
    inp = data.get("tool_input") or {}
    path = norm(inp.get("file_path") or inp.get("notebook_path") or inp.get("path"))
    name = PurePath(path).name if path else ""

    if tool in FILE_TOOLS:
        target = " ".join(norm(inp.get(k)) for k in ("file_path", "notebook_path", "path", "pattern", "glob"))
        if PROTECTED.search(target + " "):
            print(f"막음: 정답 폴더는 읽거나 고치지 않는다 ({target.strip()}). 채점은 bench/score.py 로만.", file=sys.stderr)
            return 2
    if tool in ("Read", "Edit", "Write") and name == ".env":
        print("막음: .env(API 키)는 읽거나 쓰지 않는다. 키는 사람이 직접 넣는다.", file=sys.stderr)
        return 2
    if tool in ("Bash", "PowerShell"):
        cmd = norm(inp.get("command"))
        # 허용 스크립트라도 다른 명령을 이어 붙이면(; & |) 막는다
        if PROTECTED.search(cmd + " ") and not (ALLOWED_SCRIPTS.search(cmd) and not re.search(r"[;&|]", cmd)):
            print("막음: 정답 폴더 경로가 든 명령은 실행하지 않는다 (bench/score.py·split.py·run_eval.py 실행만 허용).", file=sys.stderr)
            return 2
        if ".env" in cmd.replace(".env.example", "") and any(w in cmd for w in ("cat ", "type ", "more ", "Get-Content", "echo ")):
            print("막음: .env 내용을 출력하지 않는다.", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
