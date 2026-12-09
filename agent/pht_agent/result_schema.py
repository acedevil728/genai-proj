"""Agent 결과 형식 — Agent 가 내고, 채점(bench/score.py)이 읽는다.

리포트 md 끝의 JSON 블록과 report.json 이 이 형식을 따른다.
"""

VERDICTS = ("fault", "normal_reason", "noise", "undetermined")
CONFIDENCE = ("high", "medium", "low")

# 아이템 1: 알람 원인 분석
ALARM_RESULT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["verdict", "category", "candidates", "alarm_registered", "code_locations", "evidence",
                 "root_cause", "actions"],
    "properties": {
        "verdict": {"enum": list(VERDICTS)},              # 장애 / 정상 사유 / 정상 범위 / 판단 보류
        "category": {"type": ["string", "null"]},         # 원인 분류표(cause_category_table.csv) 값, 모르면 null
        "candidates": {                                    # 원인 후보 Top-3 (1순위 = category)
            "type": "array", "maxItems": 3,
            "items": {"type": "object", "additionalProperties": False,
                      "required": ["category", "cause", "confidence"],
                      "properties": {"category": {"type": "string"}, "cause": {"type": "string"},
                                     "confidence": {"enum": list(CONFIDENCE)}}},
        },
        "alarm_registered": {"type": ["boolean", "null"]},  # 알람 마스터 등록 여부
        "code_locations": {                                  # 알람 발생 코드 위치
            "type": "array",
            "items": {"type": "object", "additionalProperties": False,
                      "required": ["file", "class", "method", "line"],
                      "properties": {"file": {"type": "string"}, "class": {"type": "string"},
                                     "method": {"type": "string"}, "line": {"type": ["integer", "null"]}}},
        },
        "evidence": {                                        # 근거 (ID 는 리포트 본문에서 [E1] 로 인용)
            "type": "array",
            "items": {"type": "object", "additionalProperties": False,
                      "required": ["id", "source", "ref", "summary"],
                      "properties": {"id": {"type": "string"},
                                     "source": {"enum": ["code", "log", "db", "case", "doc", "config"]},
                                     "ref": {"type": "string"}, "summary": {"type": "string"}}},
        },
        "root_cause": {"type": "string"},
        "actions": {"type": "array", "items": {"type": "string"}},
    },
}

# 아이템 2: 코드↔마스터 불일치 점검
MISMATCH_TYPES = ("unregistered", "level_mismatch", "msg_mismatch", "dead", "dup_use")
CONSISTENCY_RESULT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["modules", "findings"],
    "properties": {
        "modules": {"type": "array", "items": {"type": "string"}},
        "findings": {
            "type": "array",
            "items": {"type": "object", "additionalProperties": False,
                      "required": ["alarm_code", "type", "file", "line", "evidence", "action"],
                      "properties": {"alarm_code": {"type": "string"}, "type": {"enum": list(MISMATCH_TYPES)},
                                     "file": {"type": ["string", "null"]}, "line": {"type": ["integer", "null"]},
                                     "evidence": {"type": "string"}, "action": {"type": "string"}}},
        },
    },
}
