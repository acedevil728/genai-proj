"""개발용 Claude Code PreToolUse Hook — 정답 폴더 수정과 .env 열람을 막는다.

Claude Code 가 Tool 을 쓰기 직전에 입력(JSON)을 stdin 으로 넘긴다. exit 2 면 막고, stderr 가 Claude 에 전달된다.
"""
import json
import sys
from pathlib import PurePath

PROTECTED = ("simulator/eval/", "simulator/generator/")


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0
    tool = data.get("tool_name", "")
    inp = data.get("tool_input") or {}
    path = str(inp.get("file_path") or inp.get("path") or "").replace("\\", "/")
    name = PurePath(path).name if path else ""

    if tool in ("Edit", "Write", "MultiEdit", "NotebookEdit") and any(p in path for p in PROTECTED):
        print(f"막음: 정답 폴더는 수정하지 않는다 ({path}). 확인 방법은 개선 중 고정.", file=sys.stderr)
        return 2
    if tool in ("Read", "Edit", "Write") and name == ".env":
        print("막음: .env(API 키)는 읽거나 쓰지 않는다. 키는 사람이 직접 넣는다.", file=sys.stderr)
        return 2
    if tool == "Bash":
        cmd = str(inp.get("command", ""))
        if ".env" in cmd.replace(".env.example", "") and any(w in cmd for w in ("cat ", "type ", "more ", "Get-Content", "echo ")):
            print("막음: .env 내용을 출력하지 않는다.", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
