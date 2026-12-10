"""운영 DB 조회 (읽기 전용). 캡스톤 단계에서는 SQLite 를 직접 연다. 4단계에서 DB MCP(read_query)로 바꾼다."""
import re
import sqlite3
import time

from pht_agent.paths import DB_PATH

MAX_ROWS = 50
TIMEOUT_SEC = 8
FORBIDDEN = re.compile(r"\b(insert|update|delete|drop|alter|create|replace|attach|detach|pragma|vacuum|reindex)\b", re.I)


def _table_list() -> str:
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    try:
        rows = con.execute("SELECT TABLE_NAME, TABLE_DESC FROM TB_META_TABLE ORDER BY TABLE_NAME").fetchall()
    finally:
        con.close()
    return "\n".join(f"- {t}: {d}" for t, d in rows)


SPEC = {
    "name": "query_db",
    "description": (
        "운영 DB(Oracle 대체 SQLite, 읽기 전용)를 조회한다.\n"
        "action:\n"
        "- describe: table 의 컬럼 이름·타입·설명 (먼저 컬럼을 확인하고 SQL 을 쓸 것)\n"
        "- query: SELECT/WITH 문 하나 실행, 최대 50행. 날짜는 'YYYY-MM-DD HH:MM:SS' 문자열이라 문자열 비교·substr 로 범위를 건다.\n"
        "건수·분포는 COUNT/GROUP BY 로 DB 에서 집계해 가져온다 (행을 다 가져와 세지 말 것).\n"
        "상세 이력(수집·파싱·RV·처리·리소스·세션)은 2026-11-08~12-08, 커넥션 풀 이력은 2026-11-25~, 알람·조치 이력은 2026-05-01~.\n"
        "테이블:\n" + _table_list()
    ),
    "input_schema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["action", "table", "sql"],
        "properties": {
            "action": {"type": "string", "enum": ["describe", "query"]},
            "table": {"type": ["string", "null"], "description": "describe 일 때 테이블 이름"},
            "sql": {"type": ["string", "null"], "description": "query 일 때 SELECT 문"},
        },
    },
}


def _connect():
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=2)
    deadline = time.time() + TIMEOUT_SEC
    con.set_progress_handler(lambda: 1 if time.time() > deadline else 0, 10000)  # 오래 걸리면 중단
    return con


def run(action: str, table=None, sql=None) -> dict:
    con = _connect()
    try:
        if action == "describe":
            if not table:
                return {"error": "describe 에는 table 이 필요"}
            rows = con.execute(
                "SELECT COLUMN_NAME, ORACLE_TYPE, COLUMN_DESC FROM TB_META_COLUMN WHERE TABLE_NAME=? ORDER BY COLUMN_ID",
                (table.upper(),)).fetchall()
            if not rows:
                return {"error": f"없는 테이블: {table}"}
            n = con.execute(f'SELECT COUNT(*) FROM "{table.upper()}"').fetchone()[0]
            return {"table": table.upper(), "rows": n, "columns": [{"name": c, "type": t, "desc": d} for c, t, d in rows]}
        if action == "query":
            q = (sql or "").strip().rstrip(";")
            if not re.match(r"^(select|with)\b", q, re.I) or ";" in q or FORBIDDEN.search(q):
                return {"error": "SELECT/WITH 문 하나만 허용 (변경·여러 문장 금지)"}
            cur = con.execute(q)
            cols = [d[0] for d in cur.description]
            rows = cur.fetchmany(MAX_ROWS + 1)
            out = {"columns": cols, "rows": [list(r) for r in rows[:MAX_ROWS]], "returned": min(len(rows), MAX_ROWS)}
            if len(rows) > MAX_ROWS:
                out["note"] = f"{MAX_ROWS}행까지만 보임. 조건을 좁히거나 COUNT/GROUP BY 로 집계할 것"
            if not rows:
                out["note"] = "결과 없음"
            return out
        return {"error": f"알 수 없는 action: {action}"}
    except sqlite3.OperationalError as e:
        msg = str(e)
        if "interrupted" in msg:
            msg = f"{TIMEOUT_SEC}초 넘게 걸려 중단됨. 조건(시간 범위·키)을 좁힐 것"
        return {"error": f"SQL 오류: {msg}"}
    finally:
        con.close()


if __name__ == "__main__":
    import sys
    from tools._cli import main
    main(sys.modules[__name__])
