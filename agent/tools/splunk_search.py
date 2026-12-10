"""앱 로그 조회 (Splunk index=pht_app 를 흉내 냄). 캡스톤 단계에서는 로그 파일(JSONL)을 직접 읽는다.

4단계에서 Splunk REST(search/jobs/export)로 바꿀 때 입력·출력 형식은 그대로 둔다.
"""
import json
import re
from collections import Counter
from datetime import datetime, timedelta

from pht_agent.paths import SPLUNK_DIR

MAX_WINDOW_H = 72
MAX_ROWS = 50
COUNT_BY = ("host", "sourcetype", "code", "eqp", "level", "hour")
FIELD_RE = re.compile(r"\b(code|lot|eqp|txid|file)=([^\s,\"]+)")

SPEC = {
    "name": "splunk_search",
    "description": (
        "앱 로그(Splunk index=pht_app)를 시간 범위로 조회한다. 보존 기간: 2026-11-08 ~ 2026-12-08 (31일). 그 밖은 결과 없음.\n"
        "sourcetype: pht:col(수집) · pht:prs(파싱) · pht:prc(처리·RV 수신) · pht:snd(송신) · pht:mon(리소스·DB 세션 감시).\n"
        "host: PHT-COL-01/02, PHT-PRS-01/02, PHT-PRC-01/02, PHT-SND-01, PHT-MON-01.\n"
        "keywords 는 모두 포함하는 줄만 (대소문자 무시, 예: ['530', 'Login'] 또는 ['L2611100E']). 로그 줄에는 "
        "code=, lot=, eqp=, txid=, file= 필드가 있다.\n"
        "결과: 조건에 맞는 전체 건수, 시간순 앞쪽 최대 max_rows 건(기본 30, 최대 50), count_by 로 고른 필드별 건수.\n"
        "같은 시각 다른 서버·설비도 같은지 보려면 host 를 비우고 count_by='host' 나 'eqp' 를 쓴다. 범위는 최대 72시간."
    ),
    "input_schema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["earliest", "latest", "keywords", "sourcetype", "host", "level", "count_by", "max_rows"],
        "properties": {
            "earliest": {"type": "string", "description": "시작 시각 'YYYY-MM-DD HH:MM[:SS]'"},
            "latest": {"type": "string", "description": "끝 시각 'YYYY-MM-DD HH:MM[:SS]'"},
            "keywords": {"type": ["array", "null"], "items": {"type": "string"}},
            "sourcetype": {"type": ["string", "null"]},
            "host": {"type": ["string", "null"]},
            "level": {"type": ["string", "null"], "description": "INFO / WARN / ERROR / FATAL"},
            "count_by": {"type": ["string", "null"], "description": "host | sourcetype | code | eqp | level | hour 중 하나, 또는 null"},
            "max_rows": {"type": ["integer", "null"]},
        },
    },
}


def _parse(ts: str):
    ts = (ts or "").strip().replace("T", " ")[:19]
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(ts, fmt)
        except ValueError:
            pass
    return None


def run(earliest, latest, keywords=None, sourcetype=None, host=None, level=None, count_by=None, max_rows=None) -> dict:
    t0, t1 = _parse(earliest), _parse(latest)
    if not t0 or not t1:
        return {"error": "earliest/latest 형식: 'YYYY-MM-DD HH:MM[:SS]'"}
    if t1 <= t0:
        return {"error": "latest 가 earliest 보다 뒤여야 함"}
    if t1 - t0 > timedelta(hours=MAX_WINDOW_H):
        return {"error": f"범위가 너무 넓음 (최대 {MAX_WINDOW_H}시간). 나눠서 조회할 것"}
    if count_by and count_by not in COUNT_BY:
        return {"error": f"count_by 는 {COUNT_BY} 중 하나"}
    kws = [k.lower() for k in (keywords or []) if k]
    n_max = min(int(max_rows or 30), MAX_ROWS)
    a, b = t0.strftime("%Y-%m-%d %H:%M:%S"), t1.strftime("%Y-%m-%d %H:%M:%S")

    total, rows, counts = 0, [], Counter()
    day = t0.date()
    while day <= t1.date():
        f = SPLUNK_DIR / f"pht_app_{day.isoformat()}.jsonl"
        day += timedelta(days=1)
        if not f.exists():
            continue
        with open(f, encoding="utf8") as fh:
            for line in fh:
                e = json.loads(line)
                t = e["_time"][:19].replace("T", " ")
                if t < a or t > b:
                    continue
                if sourcetype and e["sourcetype"] != sourcetype:
                    continue
                if host and e["host"] != host:
                    continue
                raw = e["_raw"]
                if level and f" {level.upper()} " not in raw[:40]:
                    continue
                low = raw.lower()
                if kws and not all(k in low for k in kws):
                    continue
                total += 1
                if len(rows) < n_max:
                    rows.append({"_time": e["_time"], "host": e["host"], "sourcetype": e["sourcetype"], "_raw": raw[:400]})
                if count_by:
                    if count_by in ("host", "sourcetype"):
                        counts[e[count_by]] += 1
                    elif count_by == "hour":
                        counts[t[:13]] += 1
                    elif count_by == "level":
                        counts[raw[24:30].strip()] += 1
                    else:
                        fields = dict(FIELD_RE.findall(raw))
                        counts[fields.get(count_by, "(없음)")] += 1
    out = {"total": total, "returned": len(rows), "events": rows}
    if count_by:
        out["count_by"] = {count_by: dict(counts.most_common(30))}
    if total == 0:
        out["note"] = "조건에 맞는 로그 없음 (보존 기간 2026-11-08~2026-12-08, 키워드·host 를 확인)"
    elif total > len(rows):
        out["note"] = f"{total}건 중 앞쪽 {len(rows)}건만 보임. 범위·키워드를 좁히거나 count_by 로 분포를 볼 것"
    return out


if __name__ == "__main__":
    import sys
    from tools._cli import main
    main(sys.modules[__name__])
