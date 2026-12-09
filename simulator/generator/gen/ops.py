"""서버 리소스(1분), 프로세스 상태, DB 커넥션 풀·세션, UI 이벤트.

파이프라인이 남긴 작업 구간(loads)으로 CPU·메모리·swap 을 계산하고, MON 임계값 규칙(ThresholdChecker)으로 알람을 낸다.
DB 시나리오(S22~S26)의 풀·세션·알람도 여기서 만든다.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta

import numpy as np

import contract as C

from . import scenarios as S
from .common import DETAIL_END, DETAIL_START, Out, Rng, dt, ts
from .pipeline import Pipeline

N_MIN = int((DETAIL_END - DETAIL_START).total_seconds() // 60)

BASE_CPU = {"PHT-COL-01": 13, "PHT-COL-02": 15, "PHT-PRS-01": 15, "PHT-PRS-02": 21, "PHT-SND-01": 8,
            "PHT-PRC-01": 23, "PHT-PRC-02": 14, "PHT-MON-01": 6}
BASE_MEM = {"PHT-COL-01": 0.34, "PHT-COL-02": 0.37, "PHT-PRS-01": 0.55, "PHT-PRS-02": 0.78, "PHT-SND-01": 0.29,
            "PHT-PRC-01": 0.49, "PHT-PRC-02": 0.46, "PHT-MON-01": 0.41}


def poisson(rng, lam: float) -> int:
    l, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= l:
            return k
        k += 1


def minute_idx(t: datetime) -> int:
    return int((t - DETAIL_START).total_seconds() // 60)


class Ops:
    def __init__(self, p: Pipeline, out: Out, rng: Rng):
        self.p, self.out, self.rng = p, out, rng
        self.w = p.w
        self.ci = out.code_index

    # ================================================================ 리소스
    def resources(self):
        rng, out = self.rng, self.out
        np_rng = np.random.default_rng(7)
        minutes = np.arange(N_MIN)
        hour_of_day = ((minutes // 60) % 24)
        diurnal = 3.5 * np.sin((hour_of_day - 8) / 24 * 2 * math.pi)
        self.series = {}
        normal_spikes = self._normal_spikes()
        for sid, role, host, cores, mem_gb, swap_gb, procs, _ in C.SERVERS:
            cpu = BASE_CPU[sid] + diurnal + np_rng.normal(0, 2.2, N_MIN)
            mem_mb = np.full(N_MIN, BASE_MEM[sid] * mem_gb * 1024) + np_rng.normal(0, mem_gb * 4, N_MIN)
            busy = np.zeros(N_MIN)
            for l in self.p.loads:
                if l.server != sid:
                    continue
                a, b = max(0, minute_idx(l.start)), min(N_MIN, minute_idx(l.end) + 1)
                if a >= b:
                    continue
                frac = max(0.05, min(1.0, (l.end - l.start).total_seconds() / 60))
                cpu[a:b] += l.cpu * (frac if b - a == 1 else 1)
                mem_mb[a:b] += l.mem_mb
                busy[a:b] += 1
            if role == "COL":
                cpu[(minutes % 60) == 0] += 22  # 정시 이벤트 파일 수집 몰림
                cpu[(minutes % 60) == 1] += 9
            for (srv, start, vals) in normal_spikes:
                if srv == sid:
                    i = minute_idx(start)
                    for k, v in enumerate(vals):
                        if 0 <= i + k < N_MIN:
                            cpu[i + k] = max(cpu[i + k], v)
            total = mem_gb * 1024
            over = mem_mb - total * 0.9
            swap = np.clip(over, 0, None)
            cpu += np.where(swap > 0, 32 + swap / 1024 * 1.6, 0)  # kswapd + Full GC
            swap_used = swap + np.clip(np_rng.normal(260, 60, N_MIN), 80, None)
            mem_pct = np.minimum(mem_mb, total * 0.957) / total * 100
            cpu = np.clip(cpu, 1, 99.5)
            load = cpu / 100 * cores * 1.08 + np_rng.normal(0, 0.3, N_MIN)
            self.series[sid] = dict(cpu=cpu, mem=mem_pct, swap=swap_used, load=np.clip(load, 0.05, None),
                                    busy=np.minimum(busy, procs))
            for i in range(N_MIN):
                self.out.row("TB_SERVER_RESOURCE_HIST", (sid, ts(DETAIL_START + timedelta(minutes=i)), round(float(cpu[i]), 1),
                                                         round(float(mem_pct[i]), 1), int(swap_used[i]),
                                                         round(float(load[i]), 2), int(busy[i])))
            self._mon_alarms(sid, total)
            # pht:mon 5분 샘플 로그
            for i in range(0, N_MIN, 5):
                t = DETAIL_START + timedelta(minutes=i, seconds=rng.uniform(0.1, 0.9))
                out.log("mon.sample", t, sid, "mon-agent", round(float(cpu[i]), 1), round(float(mem_pct[i]), 1),
                        int(swap_used[i]), round(float(load[i]), 2), int(busy[i]))

    def _normal_spikes(self):
        """정상 범위 CPU 초과: 정시 수집 몰림 등으로 1~3분 80% 초과 후 회복 (S17 + 배경 노이즈)"""
        rng = self.rng
        spikes = [(S.S17_SPIKE[1], S.S17_SPIKE[0], [86.4, 83.1, 61.0])]
        d = DETAIL_START
        while d < DETAIL_END:
            if rng.chance(0.55):
                srv = rng.choice(["PHT-COL-01", "PHT-COL-02", "PHT-PRS-01", "PHT-PRC-01"])
                t = d + timedelta(hours=rng.choice([0, 1, 2, 6, 7, 8, 9, 13, 14, 18, 20]), minutes=0)
                n = rng.choice([1, 2, 2, 3])
                spikes.append((srv, t, [rng.uniform(80.5, 91) for _ in range(n)] + [rng.uniform(45, 70)]))
            d += timedelta(days=1)
        return spikes

    def _mon_alarms(self, sid: str, total_mb: float):
        s = self.series[sid]
        out, rng = self.out, self.rng
        last = {"cpu": None, "swap": None, "mem": None}

        def ok_to_raise(kind, t):
            if last[kind] is None or (t - last[kind]) >= timedelta(minutes=30):
                last[kind] = t
                return True
            return False

        cpu, mem, swap = s["cpu"], s["mem"], s["swap"]
        for i in range(1, N_MIN):
            t = DETAIL_START + timedelta(minutes=i, seconds=rng.uniform(0.2, 1.5))
            if cpu[i] > C.CPU_WARN_PCT and cpu[i - 1] > C.CPU_WARN_PCT and ok_to_raise("cpu", t):
                out.alarm("MON-W-6001", t, sid, "mon-agent", (sid, round(float(cpu[i]), 1), C.CPU_WARN_PCT))
            swap_over = swap[i] - 400  # 기본 swap 사용량 제외
            if swap[i] > total_mb * C.SWAP_WARN_PCT_OF_MEM / 100 and ok_to_raise("swap", t):
                out.alarm("MON-W-6002", t, sid, "mon-agent",
                          (sid, int(swap[i]), round(float(swap[i] / total_mb * 100), 1), C.SWAP_WARN_PCT_OF_MEM))
            if mem[i] > C.MEM_WARN_PCT and ok_to_raise("mem", t):
                out.alarm("MON-W-6003", t, sid, "mon-agent", (sid, round(float(mem[i]), 1), C.MEM_WARN_PCT))
            del swap_over

    # ================================================================ 프로세스 상태
    def processes(self):
        out, rng = self.out, self.rng
        ev = list(self.p.events_proc)
        db_servers = C.DB_MODULE_SERVERS

        def restart_all(t, servers, reason):
            for sid in servers:
                for k, pid in enumerate(C.proc_ids(sid)):
                    st = t + timedelta(seconds=k * 4 + rng.uniform(0, 3))
                    ev.append((sid, pid, "STOP", st, int(rng.uniform(900, 4200)), "", "", None))
                    ev.append((sid, pid, "START", st + timedelta(seconds=rng.uniform(6, 14)), int(rng.uniform(180, 320)), "", "", None))

        for sid in [s[0] for s in C.SERVERS]:
            for pid in C.proc_ids(sid):
                ev.append((sid, pid, "START", DETAIL_START - timedelta(days=3), 250, "", "", None))
        restart_all(S.S4_NET[0], ["PHT-PRC-02"], "rv.network")
        restart_all(S.S4_NET[1], ["PHT-PRC-02"], "rv.network")
        restart_all(S.S22_PW[3], db_servers, "password")
        restart_all(S.S23_POOL[0], db_servers, "pool")
        restart_all(S.S23_POOL[3], db_servers, "pool revert")
        restart_all(S.S3_MOVE[1] + timedelta(minutes=5), ["PHT-PRC-01", "PHT-PRC-02"], "agg server")
        restart_all(S.S13_FIX, ["PHT-PRS-01", "PHT-PRS-02"], "schema")
        # S12 API 서버 재기동 (prc-api)
        # API 컴포넌트만 재배포 (prc-p01 프로세스는 유지)
        out.alarm("PRC-W-4301", S.S12_API - timedelta(seconds=1), "PHT-PRC-01", "prc-p01", ("redeploy (release 2026.11.29-1)",))
        out.log("prc.api.start", S.S12_API + timedelta(seconds=67), "PHT-PRC-01", "prc-p01", 8090)
        # S24 prs-p09 수동 재기동
        srv, pid, _, t_restart = S.S24_LEAK
        ev.append((srv, pid, "STOP", t_restart, 3010, "", "", None))
        ev.append((srv, pid, "START", t_restart + timedelta(seconds=11), 240, "", "", None))
        for (sid, pid, event, t, heap, lot, f, size) in sorted(ev, key=lambda e: e[3]):
            module = C.SERVERS[[s[0] for s in C.SERVERS].index(sid)][1] if not pid.startswith("mon") else "MON"
            out.row("TB_PROC_STATUS_HIST", (sid, pid, module, event, ts(t), heap, lot or None, f or None, size))
            if t >= DETAIL_START:
                out.log("mon.proc", t, sid, "mon-agent", pid, event, heap, lot or "-", f or "-")
            if event == "OOM":
                out.alarm("MON-E-6010", t + timedelta(seconds=2), sid, "mon-agent",
                          (pid, 3, "java.lang.OutOfMemoryError: Java heap space", lot or "-", f or "-"), lot=lot, file=f, size=size)
            if event == "RESTART":
                out.alarm("MON-W-6011", t, sid, "mon-agent", (pid, 48))

    # ================================================================ DB 풀·세션
    def db(self):
        out, rng, w = self.out, self.rng, self.w
        procs = [(sid, pid) for sid in C.DB_MODULE_SERVERS for pid in C.proc_ids(sid)]
        leak_server, leak_proc, leak_times, leak_fix = S.S24_LEAK
        leaks = [(t, lot) for (s_, p_, t, lot) in self.p.leaks]
        pool_start = dt(C.POOL_HIST_START)
        s23_on, s23_warn, s23_err, s23_off = S.S23_POOL
        sql_samples = [
            ("6x9q2mz1", "INSERT INTO TB_FILE_COLLECT_HIST (...) VALUES (...)", "COL"),
            ("a1k7d03p", "INSERT INTO TB_PARSE_HIST (...) VALUES (...)", "PRS"),
            ("b8t1xq4n", "INSERT INTO TB_TRK_SUMMARY (LOT_ID, WAFER_ID, ...) VALUES (...)", "PRS"),
            ("c2m9fz7d", "INSERT INTO TB_RV_SEND_HIST (...) VALUES (...)", "SND"),
            ("d5r0hj2k", "SELECT ... FROM TB_RECIPE_SPEC WHERE RECIPE_ID = :1", "PRC"),
            ("e7y3wq8c", "UPDATE TB_AGG_HOURLY SET ... WHERE AGG_HOUR = :1 AND EQP_ID = :2", "PRC"),
            ("f4n6pd1s", "INSERT INTO TB_PROCESS_HIST (...) VALUES (...)", "PRC"),
        ]
        sid_of = {p: 100 + i * 7 for i, p in enumerate(procs)}
        conns = {p: 2 for p in procs}
        t = DETAIL_START
        step = timedelta(minutes=5)
        warned_6022 = None
        while t < DETAIL_END:
            if not self.out.db_writable("PHT-MON-01", t) and S.S26_MAINT[0] <= t < S.S26_MAINT[1]:
                t += step
                continue
            pmax = int(w.cfg("db.pool.max", t))
            hod = t.hour + t.minute / 60
            busy = 0.35 + 0.25 * math.sin((hod - 8) / 24 * 2 * math.pi)
            s22_down = S.S22_PW[0] <= t < S.S22_PW[3]
            per_server = {}
            running = 0
            for done_procs, p in enumerate(procs):
                sid, pid = p
                if s22_down:
                    conns[p] = 0
                    active = 0
                else:
                    if pmax > 4:
                        # 풀 최대값 8: 부하 때 늘어난 커넥션이 유휴로 남는다 (min 이상은 즉시 반납하지 않음)
                        hrs = (t - s23_on).total_seconds() / 3600
                        target = min(pmax, 2 + int(min(6, max(0, hrs - 10) * 0.55 + rng.uniform(0, 1.6))))
                        room = C.DB_SESSION_LIMIT - 4 - running - (len(procs) - done_procs - 1) * 2
                        conns[p] = max(2, min(max(conns[p], target), room))
                    else:
                        conns[p] = max(2, min(conns[p], pmax)) if rng.chance(0.9) else 2
                    active = min(conns[p], poisson(rng, busy))
                    if p == (leak_server, leak_proc):
                        n_leak = sum(1 for lt, _ in leaks if lt <= t) if t < leak_fix else 0
                        active = max(active, n_leak)
                        conns[p] = max(conns[p], n_leak)
                running += conns[p]
                per_server.setdefault(sid, [0, 0])
                per_server[sid][0] += conns[p]
                per_server[sid][1] += active
                if t >= pool_start and t.minute % 10 == 0 and self.out.db_writable(sid, t):
                    wait = timeout = 0
                    if p == (leak_server, leak_proc) and leak_times[-1] < t < leak_fix:
                        wait, timeout = rng.randint(1, 3), rng.randint(1, 2)
                    if s23_err <= t < s23_off and rng.chance(0.25):
                        wait, timeout = rng.randint(1, 4), rng.randint(0, 2)
                    out.row("TB_DB_POOL_HIST", (sid, pid, ts(t), active, max(0, conns[p] - active), pmax, wait, timeout))
            total = sum(v[0] for v in per_server.values()) + 4  # MON/조회 계정 세션
            for sid, (n, a) in per_server.items():
                module = next(s[1] for s in C.SERVERS if s[0] == sid)
                out.row("TB_DB_SESSION_STAT", (ts(t), sid, module, n, a, n - a))
            out.row("TB_DB_SESSION_STAT", (ts(t), "PHT-MON-01", "MON", 4, 1, 3))
            # 주목 세션 스냅샷 (ACTIVE / 열린 트랜잭션 / blocking)
            snap = []
            for _ in range(rng.randint(1, 5)):
                sql_id, sql, mod = rng.choice(sql_samples)
                sid = rng.choice([s for s in C.DB_MODULE_SERVERS if s[4:7] == mod])
                pid = rng.choice(C.proc_ids(sid))
                snap.append((sid_of[(sid, pid)], sid, pid, mod, "ACTIVE", rng.randint(0, 3), sql_id, sql, "db file sequential read"
                             if rng.chance(0.4) else "SQL*Net message from client", None, None))
            # S24 누수 세션 (INACTIVE + 열린 트랜잭션)
            if t < leak_fix:
                for k, (lt, lot) in enumerate(leaks):
                    if lt <= t:
                        snap.append((sid_of[(leak_server, leak_proc)] + 1000 + k, leak_server, leak_proc, "PRS", "INACTIVE",
                                     int((t - lt).total_seconds()), "b8t1xq4n",
                                     "INSERT INTO TB_TRK_SUMMARY (LOT_ID, WAFER_ID, ...) VALUES (...)",
                                     "SQL*Net message from client", None, ts(lt - timedelta(seconds=1))))
            # S25 / S11 blocking
            blocker = None
            bs, be = S.S25_BACKFILL
            if bs <= t < be:
                blocker = (9001, "PHT-PRC-02", "prc-p01", "PRC", "ACTIVE", int((t - bs).total_seconds()), "g9u2kk5x",
                           "DELETE FROM TB_AGG_DAILY WHERE AGG_DATE BETWEEN :1 AND :2 / INSERT INTO TB_AGG_DAILY SELECT ...",
                           "db file scattered read", None, ts(bs))
            for (ls, le) in self.p.lock_windows:
                if ls <= t < le and not (bs <= t < be):
                    blocker = (9002, "PHT-PRC-02", "prc-p01", "PRC", "ACTIVE", int((t - ls).total_seconds()) + 60, "h3c8vv0e",
                               "DELETE FROM TB_AGG_HOURLY WHERE AGG_HOUR = :1 / INSERT INTO TB_AGG_HOURLY SELECT ...",
                               "enq: TX - row lock contention", 9003, ts(ls - timedelta(minutes=1)))
                    snap.append((9003, "PHT-PRC-02", "prc-p01", "PRC", "ACTIVE", int((t - ls).total_seconds()) + 60, "h3c8vv0e",
                                 "DELETE FROM TB_AGG_HOURLY WHERE AGG_HOUR = :1 / INSERT INTO TB_AGG_HOURLY SELECT ...",
                                 "db file scattered read", None, ts(ls - timedelta(minutes=1))))
            if blocker:
                snap.append(blocker)
                waiter_wait = rng.randint(5, 58)
                snap.append((sid_of[("PHT-PRC-01", "prc-p01")], "PHT-PRC-01", "prc-p01", "PRC", "ACTIVE", waiter_wait,
                             "e7y3wq8c", "UPDATE TB_AGG_DAILY SET ... WHERE AGG_DATE = :1 AND EQP_ID = :2"
                             if blocker[0] == 9001 else "UPDATE TB_AGG_HOURLY SET ... WHERE AGG_HOUR = :1 AND EQP_ID = :2",
                             "enq: TX - row lock contention", blocker[0], ts(t - timedelta(seconds=waiter_wait))))
            long_n = 0
            for (s_id, srv, pid, mod, status, lc, sql_id, sql, wait_ev, blk, tx) in snap:
                out.row("TB_DB_SESSION_HIST", (ts(t), s_id, 10000 + s_id % 997, C.DB_USER_APP, srv, pid, mod, status,
                                               ts(t - timedelta(hours=rng.randint(2, 70))), lc, sql_id, sql, wait_ev, blk, tx))
                if lc >= C.LONG_SESSION_MIN * 60 and (status == "ACTIVE" or tx):
                    long_n += 1
                    out.alarm("MON-W-6020", t + timedelta(seconds=4), "PHT-MON-01", "mon-db",
                              (s_id, srv, pid, mod, status, lc, sql_id))
            if blocker:
                out.alarm("MON-E-6021", t + timedelta(seconds=5), "PHT-MON-01", "mon-db",
                          (blocker[0], blocker[1], blocker[2], 1, blocker[10]))
            pct = total / C.DB_SESSION_LIMIT * 100
            if pct > C.SESSION_WARN_PCT and (warned_6022 is None or t - warned_6022 >= timedelta(minutes=30)):
                warned_6022 = t
                out.alarm("MON-W-6022", t + timedelta(seconds=6), "PHT-MON-01", "mon-db", (total, C.DB_SESSION_LIMIT, round(pct, 1)))
            out.log("mon.sess", t + timedelta(seconds=3), "PHT-MON-01", "mon-db", total, sum(v[1] for v in per_server.values()) + 1,
                    total - sum(v[1] for v in per_server.values()) - 1, long_n, 1 if blocker else 0)
            self.session_total = getattr(self, "session_total", {})
            self.session_total[t] = total
            t += step
        self.db_alarms(procs)

    def db_alarms(self, procs):
        out, rng = self.out, self.rng
        url = C.CONFIG_KEYS["common"]["db.url"]
        # S22 계정 비밀번호 만료 → 반복 실패로 잠김. 전 서버·전 모듈 동시
        t0, t_lock, t_unlock, t_restart = S.S22_PW
        for sid, pid in procs:
            # 커넥션이 새로 필요할 때(재연결·풀 확장)만 실패가 드러난다
            t = t0 + timedelta(seconds=rng.uniform(0, 170) if rng.chance(0.35) else rng.uniform(170, 1800))
            while t < t_restart:
                if t < t_lock:
                    code, msg = 28001, "ORA-28001: the password has expired"
                elif t < t_unlock:
                    code, msg = 28000, "ORA-28000: the account is locked"
                else:
                    code, msg = 1017, "ORA-01017: invalid username/password; logon denied"
                out.alarm("COM-F-9002", t, sid, pid, (C.DB_USER_APP, code, msg))
                t += timedelta(seconds=rng.uniform(600, 1500))
        # S23 풀 최대값 8 → 세션 한도 초과
        _, _, t_err, t_off = S.S23_POOL
        victims = rng.sample(procs, 22)
        for sid, pid in victims:
            t = t_err + timedelta(seconds=rng.uniform(0, 1500))
            while t < t_off - timedelta(minutes=rng.uniform(10, 60)):
                out.alarm("COM-E-9004", t, sid, pid, (18, "ORA-00018: maximum number of sessions exceeded"))
                if rng.chance(0.5):
                    out.alarm("COM-E-9003", t + timedelta(seconds=30), sid, pid, (8, 8, 30000))
                t += timedelta(seconds=rng.uniform(600, 1300))
        # S26 DB 정기 점검 (리스너 중단 → 재기동)
        m0, m1 = S.S26_MAINT
        for sid, pid in procs:
            t = m0 + timedelta(seconds=rng.uniform(0, 40))
            while t < m1:
                out.alarm("COM-F-9001", t, sid, pid, (url, "ORA-12541: TNS:no listener"))
                t += timedelta(seconds=rng.uniform(295, 310))
            out.log("pool.reconnect", m1 + timedelta(seconds=rng.uniform(1, 40)), sid, pid, url, int(rng.uniform(4, 30)))
        # 풀 상태 로그: 풀 이력 보존 기간 동안 매시
        t = dt(C.POOL_HIST_START)
        while t < DETAIL_END:
            pmax = int(self.w.cfg("db.pool.max", t))
            for sid, pid in procs:
                out.log("pool.status", t + timedelta(seconds=rng.uniform(0, 50)), sid, pid, rng.randint(0, 2), 2, 0, pmax)
            t += timedelta(hours=1)
        lsrv, lproc, ltimes, lfix = S.S24_LEAK
        t = ltimes[-1] + timedelta(seconds=40)
        while t < lfix:
            out.log("pool.wait", t, lsrv, lproc, 30000, 4, 4)
            t += timedelta(minutes=rng.uniform(6, 11))

    # ================================================================ UI
    def ui(self):
        out, rng = self.out, self.rng
        t = S.S12_API + timedelta(seconds=26)
        out.alarm("UI-E-5001", t, "OPS-PC-02", "PhotoMonitorUI",
                  {"host": "PHT-PRC-01:8090", "timeoutMs": 5000})
        out.alarm("UI-W-5004", t + timedelta(milliseconds=12), "OPS-PC-02", "PhotoMonitorUI",
                  {"message": "API server unavailable"})
        d = DETAIL_START
        while d < DETAIL_END:
            if rng.chance(0.45):
                tt = d + timedelta(hours=rng.uniform(8, 19))
                out.alarm("UI-W-5002", tt, rng.choice(C.UI_HOSTS), "PhotoMonitorUI",
                          {"path": rng.choice(["/api/alarms", "/api/lots/status"]), "elapsedMs": rng.randint(3100, 6800)})
            d += timedelta(days=1)

    def run(self):
        self.resources()
        self.processes()
        self.db()
        self.ui()
