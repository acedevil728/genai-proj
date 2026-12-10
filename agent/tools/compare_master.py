"""코드 속 알람 ↔ 알람 마스터 대조 (아이템 2).

결정적으로 가를 수 있는 것은 코드가 가른다: 미등록, 코드에 없음(폐기 후보), 레벨 차이, 여러 위치에서 발생.
문구 불일치·한 코드의 다른 의미 사용(중복 사용)은 판단이 필요하므로 근거(코드 템플릿 vs 마스터 이름·설명)를 나란히 준다.
"""
from collections import defaultdict

from pht_agent import code_index as ci
from tools.extract_alarms import MODULES

SPEC = {
    "name": "compare_master",
    "description": (
        "한 모듈의 코드 속 알람과 알람 마스터(alarm_master.csv)를 대조해 불일치 후보를 만든다.\n"
        "결과:\n"
        "- not_in_master: 코드에서 발생하지만 마스터에 없는 코드 (미등록 후보)\n"
        "- not_in_code: 마스터에는 있지만 코드 어디에서도 발생하지 않는 코드 (폐기 후보)\n"
        "- level_diff: 코드의 레벨 글자와 마스터 LEVEL 이 다른 코드\n"
        "- multi_site: 둘 이상의 위치에서 발생하는 코드와 각 위치의 메시지 템플릿 (같은 의미면 정상, 다른 의미면 중복 사용)\n"
        "- pairs: 마스터에 있는 코드마다 코드 메시지 템플릿 vs 마스터 이름·설명 (뜻이 다르면 문구 불일치)\n"
        "후보는 확정이 아니다. 판단은 Agent 가 근거와 함께 한다."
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
    master = {c: r for c, r in ci.master().items() if r["MODULE"] == mod}
    by_code = defaultdict(list)
    for s in ci.sites():
        if s["module"] == mod:
            by_code[s["code"]].append(s)

    not_in_master = [{"code": c, "sites": [f"{s['file']}:{s['line']}" for s in ss], "template": ss[0]["template"]}
                     for c, ss in sorted(by_code.items()) if c not in ci.master()]
    not_in_code = [{"code": c, "name": r["ALARM_NAME"], "use_yn": r["USE_YN"], "upd_dt": r["UPD_DT"]}
                   for c, r in sorted(master.items()) if c not in by_code]
    level_diff = [{"code": c, "code_level": c.split("-")[1], "master_level": r["LEVEL"], "name": r["ALARM_NAME"]}
                  for c, r in sorted(master.items()) if c in by_code and r["LEVEL"] != c.split("-")[1]]
    multi_site = [{"code": c, "sites": [{"where": f"{s['file']}:{s['line']} {s['class']}.{s['method']}",
                                         "template": s["template"]} for s in ss]}
                  for c, ss in sorted(by_code.items()) if len(ss) > 1]
    pairs = [{"code": c, "code_templates": sorted({s["template"] for s in by_code[c]}),
              "master_name": r["ALARM_NAME"], "master_desc": r["DESCRIPTION"]}
             for c, r in sorted(master.items()) if c in by_code]
    return {"module": mod, "code_alarms": len(by_code), "master_alarms": len(master),
            "not_in_master": not_in_master, "not_in_code": not_in_code, "level_diff": level_diff,
            "multi_site": multi_site, "pairs": pairs}


if __name__ == "__main__":
    import sys
    from tools._cli import main
    main(sys.modules[__name__])
