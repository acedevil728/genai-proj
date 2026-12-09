"""생성기 공통: 시간·난수·출력 버퍼(Out). DB 행, Splunk 로그, 알람을 한곳에 모은다."""
from __future__ import annotations

import random
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import contract as C

SEED = 20261209
FMT = "%Y-%m-%d %H:%M:%S"


def dt(s: str) -> datetime:
    return datetime.fromisoformat(s)


def ts(d: datetime) -> str:
    """DB 저장 형식 (ISO8601, 초 단위)"""
    return d.strftime(FMT)


def tsl(d: datetime) -> str:
    """로그 형식 (밀리초)"""
    return d.strftime("%Y-%m-%d %H:%M:%S.") + f"{d.microsecond // 1000:03d}"


def daterange(start: str, end: str):
    d = dt(start)
    e = dt(end)
    while d <= e:
        yield d
        d += timedelta(days=1)


DETAIL_START = dt(C.DETAIL_START)
DETAIL_END = dt(C.DETAIL_END) + timedelta(days=1)  # 배타적 끝


def epoch(d: datetime) -> float:
    return (d - DETAIL_START).total_seconds()


def from_epoch(s: float) -> datetime:
    return DETAIL_START + timedelta(seconds=s)


def fmt_slf4j(template: str, args) -> str:
    """SLF4J {} 치환. C# 보간({name}) 템플릿은 dict 인자로 치환."""
    if isinstance(args, dict):
        return re.sub(r"\{(\w+)\}", lambda m: str(args.get(m.group(1), m.group(0))), template)
    out, i = [], 0
    for part in re.split(r"(\{\})", template):
        if part == "{}":
            out.append(str(args[i]) if i < len(args) else "{}")
            i += 1
        else:
            out.append(part)
    return "".join(out)


MODULE_ST = {"COL": "pht:col", "PRS": "pht:prs", "SND": "pht:snd", "PRC": "pht:prc", "MON": "pht:mon", "UI": "pht:ui"}


def module_of_server(server: str) -> str:
    if server.startswith("OPS-PC"):
        return "UI"
    return next(s[1] for s in C.SERVERS if s[0] == server)


@dataclass
class AlarmRec:
    alarm_id: str
    code: str
    occur: datetime
    server: str
    proc: str
    lot: str
    eqp: str
    wafer: str
    txid: str
    file: str
    size: int | None
    message: str
    saved_to_db: bool
    scenario: str | None
    raw: str = ""


@dataclass
class Out:
    """모든 생성 결과 버퍼"""
    code_index: "object"
    rows: dict = field(default_factory=lambda: defaultdict(list))
    logs: list = field(default_factory=list)  # (datetime, sourcetype, host, source, raw)
    alarms: list = field(default_factory=list)
    alarm_seq: dict = field(default_factory=lambda: defaultdict(int))
    # DB 가 쓰기 불가능한 구간 (서버 집합, 시작, 끝) — 이 구간 알람은 TB_ALARM_HIST 에 저장되지 않음
    db_down: list = field(default_factory=list)
    alarm_reqs: list = field(default_factory=list)

    def db_writable(self, server: str, t: datetime) -> bool:
        return not any(s <= t < e and (servers is None or server in servers) for servers, s, e in self.db_down)

    def row(self, table: str, values: tuple):
        self.rows[table].append(values)

    # ------------------------------------------------------------ logs
    def raw(self, t: datetime, sourcetype: str, host: str, raw: str, source: str | None = None):
        self.logs.append((t, sourcetype, host, source or f"/var/log/pht/{sourcetype.split(':')[1]}.log", raw))

    def line(self, t: datetime, level: str, server: str, proc: str, cls: str, line_no: int, msg: str,
             sourcetype: str | None = None):
        st = sourcetype or MODULE_ST[module_of_server(server)]
        self.raw(t, st, server, f"{tsl(t)} {level:<5} [{server}] [{proc}] [{cls}:{line_no}] {msg}")

    def log(self, key: str, t: datetime, server: str, proc: str, *args, sourcetype: str | None = None):
        cls, level, template = C.LOGS[key]
        line_no = self.code_index.log_line(cls, template)
        self.line(t, level, server, proc, cls, line_no, fmt_slf4j(template, args), sourcetype)

    @staticmethod
    def trace(exc: str, frames: list[str], cause: str | None = None) -> str:
        """예외 stack trace 문자열 (Splunk 다중행 이벤트로 로그 뒤에 붙는다)"""
        body = [exc] + [f"\tat {f}" for f in frames]
        if cause:
            body.append(f"Caused by: {cause}")
        return "\n".join(body)

    def log_with_trace(self, key: str, t: datetime, server: str, proc: str, args: tuple, trace: str):
        cls, level, template = C.LOGS[key]
        line_no = self.code_index.log_line(cls, template)
        st = MODULE_ST[module_of_server(server)]
        self.raw(t, st, server, f"{tsl(t)} {level:<5} [{server}] [{proc}] [{cls}:{line_no}] {fmt_slf4j(template, args)}\n{trace}")

    # ------------------------------------------------------------ alarms
    def alarm(self, code: str, t: datetime, server: str, proc: str, args, *, lot="", eqp="", wafer="", txid="",
              file="", size: int | None = None, scenario: str | None = None, site: int = 0,
              save: bool | None = None, dedup: bool = True, trace: str | None = None):
        """알람 요청을 쌓아 두고 finalize_alarms() 에서 시간순으로 중복 억제(alarm.dedup.sec=300)를 적용한다."""
        self.alarm_reqs.append(dict(code=code, t=t, server=server, proc=proc, args=args, lot=lot, eqp=eqp, wafer=wafer,
                                    txid=txid, file=file, size=size, scenario=scenario, site=site, save=save,
                                    dedup=dedup, trace=trace))

    def finalize_alarms(self):
        last: dict = {}
        for r in sorted(self.alarm_reqs, key=lambda r: r["t"]):
            key = (r["server"], r["proc"], r["code"])
            if r["dedup"] and key in last and (r["t"] - last[key]).total_seconds() < 300:
                continue
            last[key] = r["t"]
            self._emit_alarm(r)
        self.alarm_reqs = []

    def _emit_alarm(self, r: dict) -> AlarmRec:
        code, t, server, proc = r["code"], r["t"], r["server"], r["proc"]
        a = self.code_index.alarm_site(code, r["site"])
        msg = fmt_slf4j(a["template"], r["args"])
        day = t.strftime("%Y%m%d")
        self.alarm_seq[day] += 1
        alarm_id = f"ALM-{day}-{self.alarm_seq[day]:06d}"
        level = {"F": "FATAL", "E": "ERROR", "W": "WARN", "I": "INFO"}[code.split("-")[1]]
        parts = [f"code={code}"]
        for k in ("lot", "eqp", "wafer", "txid", "file"):
            if r[k]:
                parts.append(f"{k}={r[k]}")
        if r["size"] is not None:
            parts.append(f"size={r['size']}")
        q = msg.replace('"', "'")
        parts.append(f'msg="{q}"')
        if a["module"] == "UI":
            raw = (f"{tsl(t)} [{level[:3]}] [{server}] [PhotoMonitorUI] [{a['cls']}.{a['method']}:{a['line']}] ALARM "
                   + " ".join(parts))
            self.raw(t, "pht:ui", server, raw + ("\n" + r["trace"] if r["trace"] else ""),
                     source="C:/PhotoMonitorUI/logs/ui.log")
        else:
            st = MODULE_ST[module_of_server(server)]
            raw = f"{tsl(t)} {level:<5} [{server}] [{proc}] [{a['cls']}:{a['line']}] ALARM " + " ".join(parts)
            self.raw(t, st, server, raw + ("\n" + r["trace"] if r["trace"] else ""))
        saved = self.db_writable(server, t) if r["save"] is None else r["save"]
        rec = AlarmRec(alarm_id, code, t, server, proc, r["lot"], r["eqp"], r["wafer"], r["txid"], r["file"], r["size"],
                       msg, saved, r["scenario"])
        rec.raw = raw
        self.alarms.append(rec)
        return rec


class Rng(random.Random):
    def chance(self, p: float) -> bool:
        return self.random() < p

    def jitter(self, base: float, pct: float = 0.15) -> float:
        return base * (1 + self.uniform(-pct, pct))
