"""알람 정의 조회: 알람 마스터 등록 여부·표준 조치 + 코드 속 발생 위치."""
from pht_agent import code_index as ci

SPEC = {
    "name": "lookup_alarm",
    "description": (
        "알람 코드 하나의 정의를 찾는다. 알람 분석의 첫 단계로 쓴다.\n"
        "들어 있는 것: ① 알람 마스터(운영자 관리 목록) 등록 여부와 이름·레벨·설명·가능 원인·표준 조치 "
        "② 코드에서 이 알람을 발생시키는 위치(파일·줄·클래스·메서드)와 메시지 템플릿 (소스 코드 정적 분석, 결정적).\n"
        "마스터에 없으면 registered=false (= 마스터 미등록 알람). 코드에 없으면 sites 가 비어 있다 (폐기 알람이거나 잘못된 코드).\n"
        "발생 조건을 자세히 보려면 sites 의 파일·줄 근처를 read_code 로 읽는다. 과거 발생 이력·조치는 여기 없다 (query_db, search_cases)."
    ),
    "input_schema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["alarm_code"],
        "properties": {"alarm_code": {"type": "string", "description": "예: COL-E-1003"}},
    },
}


def run(alarm_code: str) -> dict:
    code = (alarm_code or "").strip().upper()
    if not ci.CODE_FMT.match(code):
        return {"error": f"알람 코드 형식이 아님: {alarm_code!r} (예: COL-E-1003)"}
    m = ci.master().get(code)
    sites = [{k: s[k] for k in ("file", "line", "class", "method", "template")} for s in ci.sites_of(code)]
    out = {"alarm_code": code, "registered": m is not None, "sites": sites}
    if m:
        out["master"] = {k: m[k] for k in ("ALARM_NAME", "LEVEL", "MODULE", "ALARM_TYPE", "DESCRIPTION",
                                           "POSSIBLE_CAUSE", "STANDARD_ACTION", "OWNER_TEAM", "USE_YN", "UPD_DT")}
    notes = []
    if not m:
        notes.append("알람 마스터에 없는 코드 (마스터 미등록)")
    if not sites:
        notes.append("코드에서 발생 위치를 찾지 못함")
    if m and m["LEVEL"] != code.split("-")[1]:
        notes.append(f"코드의 레벨({code.split('-')[1]})과 마스터 레벨({m['LEVEL']})이 다름")
    if len(sites) > 1:
        notes.append(f"같은 코드가 {len(sites)}곳에서 발생함 — 입력 알람의 메시지와 템플릿을 비교해 어느 위치인지 고를 것")
    if notes:
        out["notes"] = notes
    return out


if __name__ == "__main__":
    import sys
    sys.path.insert(0, ".")
    from tools._cli import main
    main(sys.modules[__name__])
