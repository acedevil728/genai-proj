"""코드 속 알람 정적 추출 (아이템 2, 결정적)."""
from pht_agent import code_index as ci

MODULES = ("COL", "PRS", "SND", "PRC", "MON", "COM", "UI")

SPEC = {
    "name": "extract_alarms",
    "description": (
        "한 모듈의 소스 코드에서 알람을 발생시키는 모든 위치를 뽑는다 (AlarmManager.raise / AlarmClient.Raise 정적 분석). "
        "각 항목: 알람 코드, 코드상 레벨(코드의 두 번째 글자), 상수 이름(문자열 리터럴이면 literal=true), 파일·줄·클래스·메서드, 메시지 템플릿.\n"
        "module: COL · PRS · SND · PRC · MON · COM · UI. 마스터와의 대조는 compare_master 가 한다."
    ),
    "input_schema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["module"],
        "properties": {"module": {"type": "string", "enum": list(MODULES)}},
    },
}


def run(module: str) -> dict:
    mod = (module or "").upper()
    if mod not in MODULES:
        return {"error": f"module 은 {MODULES} 중 하나"}
    items = [{k: s[k] for k in ("code", "level", "const", "literal", "file", "line", "class", "method", "template")}
             for s in ci.sites() if s["module"] == mod]
    return {"module": mod, "count": len(items), "codes": len({i["code"] for i in items}), "sites": items}


if __name__ == "__main__":
    import sys
    from tools._cli import main
    main(sys.modules[__name__])
