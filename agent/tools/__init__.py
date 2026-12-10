"""Agent Tool 모음. Tool 하나 = 모듈 하나: SPEC(이름·설명·입력 스키마) + run(**입력) -> dict.

오류는 예외 대신 {"error": "..."} 로 돌려준다 (LLM 이 읽고 다음 행동을 정하도록).
단독 실행: python -m tools.<이름> 인자...
"""
import importlib

ALARM_TOOLS = ["lookup_alarm", "read_code", "splunk_search", "query_db", "search_cases", "use_skill"]
CONSISTENCY_TOOLS = ["extract_alarms", "compare_master", "read_code", "query_db", "use_skill"]


def load(names):
    """Tool 이름 목록 → 모듈 목록 (필요할 때만 import)."""
    return [importlib.import_module(f"tools.{n}") for n in names]
