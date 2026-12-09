"""데이터 흐름 시뮬레이션: Lot → 파일 → 수집(COL) → 파싱(PRS) → RV 발행(SND) → 수신(PRC) → 처리·판정·저장.

모든 결과는 Out(행·로그·알람)으로 나간다. 리소스 계산용으로 서버별 작업 구간(load)을 남긴다.
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import contract as C
from rv_mock import RvBus, RvMessage, Subscriber, detect_gaps

from . import scenarios as S
from .common import DETAIL_END, DETAIL_START, Out, Rng, epoch, from_epoch, ts
from .world import World, recipe_by

MB = 1024 * 1024
FTP_RATE = 3.2 * MB  # byte/s (운영 문서: 3~4MB/s)
CHUNK_RAW = 20 * MB  # 이벤트 XML 원본 20MB 당 RV 메시지 1건


@dataclass
class Lot:
    lot_id: str
    cell: str
    trk: str
    scn: str
    product: str
    layer: str
    recipe: str
    reticle: str
    wafers: int
    track_in: datetime
    scan_start: datetime
    scan_end: datetime
    track_out: datetime
    reject: tuple | None = None


@dataclass
class FileJob:
    kind: str  # TRK_SUM | TRK_EDI | TRK_EVT | SCN_RES | SCN_EVT
    eqp: str
    if_id: str
    name: str
    size: int
    ready: datetime
    lot: Lot | None = None
    hour: datetime | None = None
    txid: str = ""
    # 결과
    collected_at: datetime | None = None
    collect_ok: bool = False
    parsed_ok: bool = False
    parse_end: datetime | None = None
    records: int = 0


@dataclass
class Load:
    server: str
    start: datetime
    end: datetime
    cpu: float  # %
    mem_mb: float = 0.0
    kind: str = ""


class Pipeline:
    def __init__(self, w: World, hooks: S.Hooks, out: Out, rng: Rng):
        self.w, self.h, self.out, self.rng = w, hooks, out, rng
        self.ci = out.code_index
        self.lots: list[Lot] = []
        self.files: list[FileJob] = []
        self.loads: list[Load] = []
        self.msgs: list[RvMessage] = []
        self.seq = defaultdict(lambda: 100000)
        self.txseq = defaultdict(int)
        self.seqs = defaultdict(int)  # 테이블별 시퀀스
        self.rr = 0  # FileAssigner 라운드로빈 카운터
        self.proc_free: dict[tuple[str, str], datetime] = defaultdict(lambda: DETAIL_START)
        self.oom_at: dict[tuple[str, str], datetime] = {}
        self.lot_by_id: dict[str, Lot] = {}
        self.sent_lot_msgs: dict[tuple[str, str], RvMessage] = {}
        self.batch_runs: list[tuple[str, str, datetime, datetime]] = []  # (job, server, start, end)

    # ================================================================ 유틸
    def next_seq(self, table: str) -> int:
        self.seqs[table] += 1
        return self.seqs[table]

    def txid(self, t: datetime) -> str:
        k = t.strftime("%Y%m%d%H%M%S")
        self.txseq[k[:12]] += 1
        return f"TX{k}-{self.txseq[k[:12]] % 10000:04d}"

    def db_ok(self, server: str, t: datetime) -> bool:
        return self.out.db_writable(server, t)

    def proc_hash(self, key: str, n: int = 16) -> int:
        return sum(ord(c) * (i + 1) for i, c in enumerate(key)) % n + 1

    # ================================================================ 1. Lot / 파일 생성
    def make_lots(self):
        rng = self.rng
        weights = {"P0231": 0.32, "P0418": 0.28, "P0522": 0.22, "P0607": 0.18}
        day_idx = defaultdict(int)
        for cell, trk, scn in C.CELLS:
            t = DETAIL_START - timedelta(minutes=rng.uniform(0, 60))
            while t < DETAIL_END:
                gap = rng.uniform(17, 33)
                # 하루 한 번 정도 설비 PM/대기 (해당 Cell 만 쉼)
                if rng.chance(0.006):
                    gap += rng.uniform(60, 180)
                t += timedelta(minutes=gap)
                if t >= DETAIL_END - timedelta(hours=2):
                    break
                product = rng.choices(list(weights), list(weights.values()))[0]
                layer = rng.choice(C.LAYERS)
                # S6: 신규 Product N3A 첫 투입 (LC01)
                if cell == "LC01" and S.S6_NEW[0] <= t < S.S6_NEW[0] + timedelta(minutes=75):
                    product, layer = C.NEW_PRODUCT, "M1"
                recipe = recipe_by(self.w, product, layer)
                reticle = f"RT-{product}-{layer}-A1"
                if product == "P0522" and layer == "V1" and t >= S.S5_RETICLE[1]:
                    reticle = S.S5_RETICLE[0]
                if (product, layer) in (("P0418", "CT"), ("P0607", "V1")) and t > dt_of(self.w, f"RT-{product}-{layer}-B1") \
                        and rng.chance(0.4):
                    reticle = f"RT-{product}-{layer}-B1"
                wafers = rng.choices([25, 24, 13, 12], [0.86, 0.06, 0.05, 0.03])[0]
                d = t.strftime("%y%m%d")
                i = day_idx[d]
                day_idx[d] += 1
                lot_id = f"L{d}{i // 26}{chr(65 + i % 26)}"
                scan_start = t + timedelta(minutes=rng.uniform(14, 18))
                scan_end = scan_start + timedelta(minutes=wafers * rng.uniform(0.82, 0.95))
                track_out = scan_end + timedelta(minutes=rng.uniform(10, 14))
                lot = Lot(lot_id, cell, trk, scn, product, layer, recipe, reticle, wafers, t, scan_start, scan_end, track_out)
                lot.reject = self.h.reject(cell, t, track_out)
                self.lots.append(lot)
                self.lot_by_id[lot_id] = lot
        self.lots.sort(key=lambda l: l.track_in)

    def make_files(self):
        rng = self.rng
        for lot in self.lots:
            n_t, n_s = lot.trk[-2:], lot.scn[-2:]
            # SCN_RES: 노광 종료 1분 후 생성
            size = int(rng.uniform(180, 900) * 1024 * lot.wafers / 25)
            self.files.append(FileJob("SCN_RES", lot.scn, f"SCN{n_s}_RES", f"SCN{n_s}_RES_{lot.lot_id}.xml", size,
                                      lot.scan_end + timedelta(minutes=1), lot))
            # TRK_SUM: 5분 단위 파일 (Lot 종료가 들어 있는 구간)
            b = lot.track_out + timedelta(minutes=5 - lot.track_out.minute % 5, seconds=-lot.track_out.second)
            name = f"TRK{n_t}_SUM_{b.strftime('%Y%m%d_%H%M')}.csv"
            self.files.append(FileJob("TRK_SUM", lot.trk, f"TRK{n_t}_SUM", name, 1900 * lot.wafers + 620, b, lot))
        for h in hours():
            for cell, trk, scn in C.CELLS:
                n_t, n_s = trk[-2:], scn[-2:]
                ready = h + timedelta(hours=1)
                if ready >= DETAIL_END:
                    continue
                size = int(rng.uniform(0.8, 7.5) * MB)
                self.files.append(FileJob("TRK_EVT", trk, f"TRK{n_t}_EVT", f"TRK{n_t}_EVT_{h.strftime('%Y%m%d_%H')}00.log",
                                          size, ready, hour=h))
                size = self.h.evt_size(scn, h) or self._evt_size(h)
                self.files.append(FileJob("SCN_EVT", scn, f"SCN{n_s}_EVT", f"SCN{n_s}_EVT_{h.strftime('%Y%m%d_%H')}00.xml",
                                          size, ready, hour=h))
        self.files.sort(key=lambda f: f.ready)

    def _evt_size(self, h: datetime) -> int:
        # 대부분 100~600MB, 일부 1~2.5GB (밤 시간 작게)
        r = self.rng
        base = r.lognormvariate(math.log(260), 0.45) * MB
        if 1 <= h.hour <= 5:
            base *= 0.6
        if r.chance(0.07):
            base = r.uniform(1.05, 2.4) * 1024 * MB
        return int(min(base, 2.5 * 1024 * MB))

    # ================================================================ 2. 수집 (COL)
    def collect_all(self):
        for f in list(self.files):
            self.collect(f)
            if f.kind == "TRK_SUM" and f.collect_ok and f.lot:
                self.edi(f.lot, f.collected_at + timedelta(seconds=self.rng.uniform(2, 20)))

    def collect(self, f: FileJob):
        rng, out, w, h = self.rng, self.out, self.w, self.h
        method = w.interfaces[f.if_id]["COLLECT_METHOD"]
        server = C.COLLECT_SERVER[f.kind[:3]]
        proc = f"col-p{self.proc_hash(f.if_id):02d}"
        if f.kind in ("TRK_EVT", "SCN_EVT"):
            start = f.ready + timedelta(seconds=rng.uniform(3, 50))
        else:
            start = f.ready + timedelta(seconds=rng.uniform(5, 58))  # 1분 polling
        f.txid = self.txid(start)
        lot_id = f.lot.lot_id if f.lot else ""
        timeout = w.iface(f.if_id, "TIMEOUT_SEC", start)
        stable = w.iface(f.if_id, "STABLE_WAIT_SEC", start)
        t = start
        attempts, ok, err, elapsed_ms, size = 0, False, "", 0, f.size

        if method == "SSH":
            out.log("ssh.exec", t, server, proc, h_host(w, f.eqp), C.CONFIG_KEYS["col"]["ssh.cmd.trk.event"].replace("{hour}", f.hour.strftime("%H")))
            if h.ssh_hostkey_changed(f.eqp, t):
                attempts = 1
                err = f"HostKey has been changed: {h_host(w, f.eqp)}"
                tr = out.trace("com.jcraft.jsch.JSchException: HostKey has been changed: " + h_host(w, f.eqp),
                               [self.ci.frame("SshCommandExecutor", "connect"), self.ci.frame("SshCommandExecutor", "execute"),
                                self.ci.frame("CollectScheduler", "runCycle")])
                out.alarm("COL-E-1201", t + timedelta(seconds=1.2), server, proc,
                          (h_host(w, f.eqp), "export_evt.sh", -1, "Host key verification failed"), eqp=f.eqp, txid=f.txid,
                          file=f.name, trace=tr)
                t += timedelta(seconds=1.2)
            else:
                attempts = 1
                el = rng.uniform(4, 25) + size / (6 * MB)
                elapsed_ms = int(el * 1000)
                t += timedelta(seconds=el)
                out.log("ssh.done", t, server, proc, h_host(w, f.eqp), 0, elapsed_ms)
                ok = True
        else:  # FTP
            # 파일 안정화 확인
            truncated = False
            if stable <= 0:
                out.alarm("COL-W-1021", t, server, proc, (stable, f.name), lot=lot_id, eqp=f.eqp, txid=f.txid, file=f.name)
                # 원천 서버가 아직 쓰는 중일 수 있음 (Scanner 결과 XML 은 생성 후 수십 초 동안 기록)
                if rng.chance(0.45):
                    truncated = True
                    size = int(f.size * rng.uniform(0.35, 0.9))
            else:
                t += timedelta(seconds=stable)
                out.log("stable.ok", t, server, proc, f.name, f.size, stable)
            out.log("ftp.start", t, server, proc, f.if_id, f.name, size)
            rate = FTP_RATE * rng.uniform(0.85, 1.15)
            if f.eqp == S.S21_BIG[0] and f.kind == "SCN_EVT" and any(f.hour == x for x, _ in S.S21_BIG[1]):
                rate = 2.4 * MB  # 대용량 전송 구간 회선 혼잡
            if f.kind == "SCN_EVT" and self.h.evt_size(f.eqp, f.hour) and f.eqp != S.S21_BIG[0]:
                rate = 4.0 * MB
            for attempt in range(1, 4):
                attempts = attempt
                reply = h.ftp_reply(f.kind, t)
                need = 0.4 + size / rate
                if reply:
                    t += timedelta(seconds=rng.uniform(0.2, 0.6))
                    err = reply
                    out.log("ftp.error", t, server, proc, f.name, attempt, reply.split(".")[0])
                elif need > timeout:
                    t += timedelta(seconds=timeout)
                    err = f"Read timed out after {timeout}s (received {int(timeout * rate)} of {size} bytes)"
                    elapsed_ms = timeout * 1000
                    out.log("ftp.error", t, server, proc, f.name, attempt, "426 Connection closed; transfer aborted")
                else:
                    t += timedelta(seconds=need)
                    elapsed_ms = int(need * 1000)
                    if h.disk_full(server, t):
                        err = "No space left on device"
                        tr = out.trace(f"java.io.IOException: No space left on device",
                                       ["java.base/java.io.FileOutputStream.writeBytes(Native Method)",
                                        self.ci.frame("FtpCollector", "saveLocal"), self.ci.frame("FtpCollector", "download")])
                        out.alarm("COL-E-1010", t, server, proc, (f"/data/pht/collect/{f.if_id}/{f.name}", err),
                                  lot=lot_id, eqp=f.eqp, txid=f.txid, file=f.name, size=size, trace=tr)
                        break
                    ok = True
                    out.log("ftp.done", t, server, proc, f.name, size, elapsed_ms, attempt)
                    break
                if attempt <= 2:
                    out.alarm("COL-W-1002", t, server, proc, (f.name, attempt + 1, err), lot=lot_id, eqp=f.eqp,
                              txid=f.txid, file=f.name)
                    t += timedelta(milliseconds=int(C.CONFIG_KEYS["col"]["collect.retry.backoff.ms"]))
                else:
                    out.alarm("COL-E-1003", t, server, proc, (3, f.name, err), lot=lot_id, eqp=f.eqp, txid=f.txid,
                              file=f.name, size=size)
            if ok and truncated:
                f.size = size
                f.records = -1  # 잘린 파일 표시
        # 리소스: 수집 중 CPU 소량
        self.loads.append(Load(server, start, t, 1.5 if size < 500 * MB else 4.0, kind="collect"))
        if self.db_ok(server, t):
            self.out.row("TB_FILE_COLLECT_HIST", (
                self.next_seq("collect"), f.if_id, lot_id or None, f.txid, method, f.name, size if ok else (size or None),
                attempts, elapsed_ms, server, proc, ts(start), "OK" if ok else "FAIL", None if ok else err[:200]))
        elif ok:
            out.alarm("COL-E-1401", t, server, proc, (f.if_id, f.name, db_down_cause(self, t)), lot=lot_id, eqp=f.eqp,
                      txid=f.txid, file=f.name)
        f.collected_at, f.collect_ok = t, ok

    def edi(self, lot: Lot, t: datetime):
        rng, out, w, h = self.rng, self.out, self.w, self.h
        n = lot.trk[-2:]
        if_id = f"TRK{n}_EDI"
        server, proc = "PHT-COL-01", f"col-p{self.proc_hash(if_id):02d}"
        start = t
        txid = self.txid(t)
        ok, err, attempts = False, "", 0
        for attempt in range(1, 4):
            attempts = attempt
            out.log("edi.req", t, server, proc, lot.trk, lot.lot_id, attempt)
            if h.edi_down(lot.trk, t):
                t += timedelta(seconds=rng.uniform(0.01, 0.05))
                err = "java.net.ConnectException: Connection refused"
            elif rng.chance(0.07):
                kind = rng.choices(["timeout", "reset", "503"], [0.65, 0.2, 0.15])[0]
                if kind == "timeout":
                    t += timedelta(seconds=10)
                    err = "java.net.http.HttpTimeoutException: request timed out"
                elif kind == "reset":
                    t += timedelta(seconds=rng.uniform(0.5, 3))
                    err = "java.io.IOException: Connection reset"
                else:
                    t += timedelta(seconds=rng.uniform(0.2, 1))
                    err = "HTTP 503 Service Unavailable"
            else:
                el = rng.uniform(0.3, 4.5)
                t += timedelta(seconds=el)
                out.log("edi.resp", t, server, proc, lot.trk, 200, rng.randint(2900, 8100), int(el * 1000), attempt)
                ok = True
                break
            out.log("edi.error", t, server, proc, lot.trk, attempt, err.split(": ")[-1])
            if attempt <= 2:
                out.alarm("COL-W-1102", t, server, proc, (lot.trk, attempt + 1, err.split(".")[-1]), lot=lot.lot_id,
                          eqp=lot.trk, txid=txid)
                t += timedelta(seconds=3 * attempt)
            else:
                out.alarm("COL-E-1103", t, server, proc, (lot.trk, 3, err), lot=lot.lot_id, eqp=lot.trk, txid=txid)
        name = f"TRK{n}_EDI_{lot.lot_id}.json"
        if self.db_ok(server, t):
            out.row("TB_FILE_COLLECT_HIST", (self.next_seq("collect"), if_id, lot.lot_id, txid, "HTTP", name,
                                             rng.randint(2900, 8100) if ok else None, attempts,
                                             int((t - start).total_seconds() * 1000), server, proc, ts(start),
                                             "OK" if ok else "FAIL", None if ok else err[:200]))
        if ok:
            fj = FileJob("TRK_EDI", lot.trk, if_id, name, rng.randint(2900, 8100), t, lot, txid=txid)
            fj.collected_at, fj.collect_ok = t, True
            self.files.append(fj)

    # ================================================================ 3. 파싱 (PRS)
    def parse_all(self):
        for f in sorted((f for f in self.files if f.collect_ok), key=lambda f: f.collected_at):
            self.parse(f)
        # 수집 실패로 입력이 오지 않은 Lot → PRS-W-2101 (input.wait.min=30)
        for f in self.files:
            if f.lot and f.kind in ("TRK_SUM", "SCN_RES") and not f.collect_ok:
                t = f.ready + timedelta(minutes=30, seconds=self.rng.uniform(0, 59))
                self.out.alarm("PRS-W-2101", t, "PHT-PRS-01", "prs-p01", (f.if_id, f.lot.lot_id, 30),
                               lot=f.lot.lot_id, eqp=f.eqp)

    def assign(self, f: FileJob) -> tuple[str, str]:
        """FileAssigner: 두 서버를 번갈아, 서버 안에서는 워커를 순서대로 (크기 미고려)"""
        forced = None
        if f.kind == "SCN_EVT" and any((h, e) == (f.hour, f.eqp) for h, e, _ in S.S15_FILES):
            forced = "PHT-PRS-02"
        if f.kind == "SCN_EVT" and f.hour == S.S16_OOM[0] and f.eqp in (S.S16_OOM[1], S.S16_OOM[3]):
            forced = "PHT-PRS-02"
        if f.kind == "TRK_SUM" and f.lot and f.collected_at:
            for i, x in enumerate(S.S24_LEAK[2]):
                if x <= f.collected_at < x + timedelta(minutes=20) and i not in self.leak_used:
                    self.leak_used.add(i)
                    f.leak = True
                    return "PHT-PRS-01", "prs-p09"
        self.rr += 1
        server = forced or ("PHT-PRS-01" if self.rr % 2 else "PHT-PRS-02")
        worker = (self.rr // 2) % 16 + 1
        if getattr(f, "victim", False):
            return "PHT-PRS-02", "prs-p07"
        if f.kind == "SCN_EVT" and f.hour == S.S16_OOM[0] and f.eqp == S.S16_OOM[1]:
            return "PHT-PRS-02", "prs-p07"
        return server, f"prs-p{worker:02d}"

    def parse(self, f: FileJob):
        rng, out, w, h = self.rng, self.out, self.w, self.h
        server, proc = self.assign(f)
        lot_id = f.lot.lot_id if f.lot else ""
        arrive = f.collected_at + timedelta(seconds=rng.uniform(0.5, 3))
        out.log("prs.assign", arrive, "PHT-PRS-01", "prs-p01", f.name, f.size, f"{server}/{proc}")
        start = max(arrive, self.proc_free[(server, proc)])
        # OOM 으로 죽은 프로세스의 대기 큐는 사라진다
        oom = self.oom_at.get((server, proc))
        if oom and arrive < oom <= start:
            return
        queue_ms = int((start - arrive).total_seconds() * 1000)
        size_mb = f.size / MB
        rate = {"TRK_SUM": 2.5, "TRK_EDI": 1.0, "TRK_EVT": 20, "SCN_RES": 8, "SCN_EVT": 25}[f.kind] * MB
        peak = 120 + size_mb * (2.3 if f.kind == "SCN_EVT" else 3.0)
        # 서버 메모리 압박 (동시 처리 중인 작업 + 이번 작업)
        mem_used = self.mem_demand(server, start) + peak
        total_mb = server_mem(server) * 1024
        slow = 1.0
        if mem_used > total_mb * 0.9:
            slow = 6.5  # swap + Full GC 반복
        elapsed = (0.15 + f.size / rate) * slow * rng.uniform(0.9, 1.1)
        end = start + timedelta(seconds=elapsed)
        out.log("prs.start", start, server, proc, f.name, f.size, f.txid, queue_ms)
        if f.size > 100 * MB:
            out.log("prs.load", start, server, proc, f.name, f.size)
        if f.size > C.LARGE_FILE_BYTES:
            out.alarm("PRS-W-2040", start, server, proc, (f.name, f.size, C.LARGE_FILE_BYTES), eqp=f.eqp, txid=f.txid,
                      file=f.name, size=f.size)
        if f.size > 1024 * MB and slow > 1:
            for k in range(int(elapsed // 40)):
                gt = start + timedelta(seconds=20 + 40 * k + rng.uniform(0, 10))
                pause = int(rng.uniform(4200, 9800))
                heap = int(peak * rng.uniform(0.85, 0.98))
                out.log("jvm.gc", gt, server, proc, pause, "Full GC", heap, C.PROC_MAX_HEAP_MB, sourcetype="pht:mon")
                if pause > 5000:
                    out.alarm("MON-W-6030", gt + timedelta(seconds=2), server, "mon-agent", (proc, pause, heap))
        total = succ = fail = 0
        result, err = "OK", None
        # ---------------- 포맷별 검증
        if peak > C.PROC_MAX_HEAP_MB:
            # 힙 초과 → OOM, 프로세스 종료 (ProcessWatcher 가 재기동)
            oom_t = start + timedelta(seconds=elapsed * 0.55)
            # 같은 워커 큐에 들어온 다음 Scanner 결과 파일은 처리되지 못하고 사라진다
            nxt = sorted((x for x in self.files if x.kind == "SCN_RES" and x.collect_ok and x.collected_at and
                          x.collected_at > start), key=lambda x: x.collected_at)
            victim = nxt[0] if nxt else None
            if victim:
                victim.victim = True
                oom_t = max(oom_t, victim.collected_at + timedelta(seconds=6))
            tr = out.trace("java.lang.OutOfMemoryError: Java heap space",
                           ["java.base/java.util.Arrays.copyOf(Arrays.java:3541)",
                            "java.base/java.nio.file.Files.readAllBytes(Files.java:3212)",
                            self.ci.frame("ParseWorker", "run")])
            out.alarm("PRS-E-2302", oom_t, server, proc, (f.name, f.size, C.PROC_MAX_HEAP_MB), eqp=f.eqp, txid=f.txid,
                      file=f.name, size=f.size, trace=tr)
            self.oom_at[(server, proc)] = oom_t
            self.proc_free[(server, proc)] = oom_t + timedelta(seconds=48)
            self.loads.append(Load(server, start, oom_t, 3.5, mem_mb=peak, kind="parse"))
            self.events_proc.append((server, proc, "OOM", oom_t, C.PROC_MAX_HEAP_MB,
                                     victim.lot.lot_id if victim else "", f.name, f.size))
            self.events_proc.append((server, proc, "RESTART", oom_t + timedelta(seconds=48), 610, "", "", None))
            if self.db_ok(server, oom_t):
                out.row("TB_PARSE_HIST", (self.next_seq("parse"), None, None, f.txid, f.if_id, server, proc, f.size,
                                          int(C.PROC_MAX_HEAP_MB), int((oom_t - start).total_seconds() * 1000), 0, 0, 0,
                                          "FAIL", "java.lang.OutOfMemoryError: Java heap space", ts(start)))
            return
        if f.kind == "TRK_SUM":
            produced = h.trk_field_count(f.eqp, f.lot.track_out)
            expected = w.iface(f.if_id, "FIELD_COUNT", start)
            total = f.lot.wafers
            if produced != expected:
                result, err = "FAIL", f"Field count mismatch: expected={expected}, actual={produced}"
                fail = total
                out.alarm("PRS-E-2005", start + timedelta(milliseconds=180), server, proc, (expected, produced, f.name),
                          lot=lot_id, eqp=f.eqp, wafer="01", txid=f.txid, file=f.name, size=f.size)
            else:
                succ = total
        elif f.kind == "SCN_RES":
            supported = w.cfg("schema.supported.scn", start).split(",")
            ver = h.scn_schema(f.eqp, f.lot.scan_end)
            total = f.lot.wafers
            if f.records == -1:
                result, err = "FAIL", "XML document structures must start and end within the same entity."
                fail = total
                tr = out.trace("org.xml.sax.SAXParseException; lineNumber: %d; columnNumber: 1; XML document structures must "
                               "start and end within the same entity." % rng.randint(180, 900),
                               ["java.xml/com.sun.org.apache.xerces.internal.parsers.DOMParser.parse(DOMParser.java:262)",
                                self.ci.frame("ScannerResultXmlParser", "parse"), self.ci.frame("ParseWorker", "run")])
                out.alarm("PRS-E-2010", start + timedelta(milliseconds=90), server, proc,
                          (f.name, f.size, "unexpected end of file"), lot=lot_id, eqp=f.eqp, txid=f.txid, file=f.name,
                          size=f.size, trace=tr)
            elif ver not in supported:
                result, err = "FAIL", f"Unsupported schema version {ver}"
                fail = total
                out.alarm("PRS-E-2015", start + timedelta(milliseconds=40), server, proc,
                          (f.name, ver, ",".join(supported)), lot=lot_id, eqp=f.eqp, txid=f.txid, file=f.name, size=f.size)
            else:
                succ = total
                if f.lot.reject:
                    wafer, reason = f.lot.reject
                    out.log("prs.reject", start + timedelta(milliseconds=60), server, proc, lot_id, wafer, reason)
                    succ = total - 1
        elif f.kind == "TRK_EDI":
            total = succ = 1
        else:
            total = succ = int(f.size / rng.uniform(380, 520))
        if f.kind == "TRK_SUM" and result == "OK" and getattr(f, "leak", False):
            # FILM_UNIFORMITY 값 'N/A' 가 NUMBER 컬럼으로 INSERT → ORA-01722, 예외 경로에서 커넥션 미반환
            result, err = "FAIL", "ORA-01722: invalid number"
            tr = out.trace("java.sql.SQLSyntaxErrorException: ORA-01722: invalid number",
                           ["oracle.jdbc.driver.T4CTTIoer11.processError(T4CTTIoer11.java:629)",
                            "oracle.jdbc.driver.OraclePreparedStatement.executeBatch(OraclePreparedStatement.java:9711)",
                            self.ci.frame("ParseResultDao", "saveSummary"), self.ci.frame("ParseWorker", "run")])
            out.alarm("PRS-E-2050", end, server, proc, (lot_id, f.txid, "ORA-01722: invalid number"), lot=lot_id,
                      eqp=f.eqp, txid=f.txid, file=f.name, trace=tr)
            self.leaks.append((server, proc, end, lot_id))
            succ, fail = 0, total
        if result == "OK" and (server, proc) == (S.S24_LEAK[0], S.S24_LEAK[1]) and \
                len(self.leak_used) == len(S.S24_LEAK[2]) and S.S24_LEAK[2][-1] < start < S.S24_LEAK[3] \
                and not getattr(f, "leak", False):
            # 풀 고갈: 커넥션 획득 30초 대기 후 실패
            end = start + timedelta(seconds=30.2)
            out.alarm("COM-E-9003", end, server, proc, (4, 4, 30000), lot=lot_id, txid=f.txid)
            out.alarm("PRS-E-2050", end + timedelta(milliseconds=5), server, proc,
                      (lot_id, f.txid, "Connection pool exhausted"), lot=lot_id, eqp=f.eqp, txid=f.txid, file=f.name)
            result, err, succ, fail = "FAIL", "Connection pool exhausted: active=4, max=4, waited=30000ms", 0, total
        if (queue_ms + elapsed * 1000) > 300000:
            out.alarm("PRS-W-2301", end, server, proc, (f.name, queue_ms, int(elapsed * 1000)), eqp=f.eqp, txid=f.txid,
                      file=f.name, size=f.size)
        if f.kind == "TRK_SUM" and result == "OK" and rng.chance(0.004):
            out.alarm("PRS-W-2007", start, server, proc, (f.name, 412), eqp=f.eqp, txid=f.txid, file=f.name, size=412)
        out.log("prs.done", end, server, proc, f.name, total, succ, fail, int(elapsed * 1000), int(peak))
        self.proc_free[(server, proc)] = end
        self.loads.append(Load(server, start, end, 3.2 if f.size > 50 * MB else 0.6, mem_mb=peak, kind="parse"))
        if self.db_ok(server, end):
            out.row("TB_PARSE_HIST", (self.next_seq("parse"), None, lot_id or None, f.txid, f.if_id, server, proc, f.size,
                                      int(peak), int(elapsed * 1000), total, succ, fail, result, err, ts(start)))
        elif f.kind in ("TRK_SUM", "SCN_RES"):
            out.alarm("PRS-E-2050", end, server, proc, (lot_id, f.txid, db_down_cause(self, end)), lot=lot_id,
                      eqp=f.eqp, txid=f.txid, file=f.name)
            return
        f.parsed_ok, f.parse_end, f.records = result == "OK", end, succ
        if f.parsed_ok:
            self.publish(f, start, end, server)

    def mem_demand(self, server: str, t: datetime) -> float:
        base = server_mem(server) * 1024 * (0.78 if server == "PHT-PRS-02" else 0.55)
        return base + sum(l.mem_mb for l in self.loads if l.server == server and l.kind == "parse" and l.start <= t < l.end)

    # ================================================================ 4. RV 발행 (SND)
    def publish(self, f: FileJob, pstart: datetime, pend: datetime, prs_server: str):
        subj = {"TRK_SUM": "FAB1.PHT.TRK.SUMMARY", "SCN_RES": "FAB1.PHT.SCN.RESULT", "TRK_EVT": "FAB1.PHT.TRK.EVENT",
                "SCN_EVT": "FAB1.PHT.SCN.EVENT"}.get(f.kind)
        if not subj:
            return
        if f.kind == "SCN_EVT":
            n = max(1, math.ceil(f.size / CHUNK_RAW))
            span = (pend - pstart).total_seconds()
            for i in range(n):
                t = pstart + timedelta(seconds=span * (i + 1) / n + 0.05)
                self._send(subj, t, "", f.txid, int(min(8 * MB, f.size / n / 10)), "EVENT", f, part=(i + 1, n))
        else:
            t = pend + timedelta(seconds=self.rng.uniform(0.05, 0.4))
            self._send(subj, t, f.lot.lot_id if f.lot else "", f.txid,
                       int(f.size * 0.6) if f.kind != "TRK_EVT" else int(min(f.size, 4 * MB)), "LOT" if f.lot else "EVENT", f)

    def _send(self, subj, t, lot_id, txid, size, kind, f: FileJob | None, part=(1, 1), resend: RvMessage | None = None):
        server = "PHT-SND-01"
        proc = "snd-p01"
        m = RvMessage(t, subj, 0, lot_id, txid, size, kind, dict(file=f, part=part, resend=resend))
        self.msgs.append(m)
        if kind == "LOT" and not resend:
            self.sent_lot_msgs[(lot_id, subj)] = m
        return m

    def finalize_sends(self):
        """SND(snd-p01)는 한 프로세스에서 순서대로 발행하므로 subject 별 SEQ_NO 는 시간순. 재전송은 원래 SEQ_NO 유지"""
        server, proc = "PHT-SND-01", "snd-p01"
        self.msgs.sort(key=lambda m: m.t)
        for m in self.msgs:
            if m.payload["resend"] is None:
                self.seq[m.subject] += 1
                m.seq = self.seq[m.subject]
        for m in self.msgs:
            resend = m.payload["resend"]
            if resend is not None:
                m.seq = resend.seq
            part = m.payload["part"]
            if part[0] == 1 or part[0] == part[1] or part[0] % 25 == 0:
                self.out.log("snd.pub", m.t, server, proc, m.subject, m.seq, m.lot_id or "-", m.txid, m.size)
            if self.db_ok(server, m.t):
                self.out.row("TB_RV_SEND_HIST", (self.next_seq("send"), m.subject, m.seq, m.lot_id or None, m.txid, ts(m.t),
                                                 m.size, "OK", None, "Y" if resend is not None else "N"))

    def reprocess_flood(self):
        """S14: 운영자가 한 번에 대량 재전송 요청 → SND 송신 큐 적체"""
        t0 = S.S14_REPROC
        out = self.out
        targets = [l for l in self.lots if dt_days(t0, -5) <= l.track_out < t0 - timedelta(hours=6)]
        targets = targets[:900]
        out.log("snd.reproc", t0, "PHT-SND-01", "snd-p01", f"{targets[0].lot_id}..{targets[-1].lot_id} ({len(targets)} lots)",
                "OPS-PC-01/OP-002", "ALL")
        q = 0
        t = t0
        for i, lot in enumerate(targets):
            for subj in ("FAB1.PHT.TRK.SUMMARY", "FAB1.PHT.SCN.RESULT"):
                orig = self.sent_lot_msgs.get((lot.lot_id, subj))
                if not orig:
                    continue
                t += timedelta(seconds=self.rng.uniform(1.4, 1.9))
                self._send(subj, t, lot.lot_id, orig.txid, orig.size, "LOT", None, resend=orig)
            q = max(0, len(targets) * 2 - int((t - t0).total_seconds() / 1.6) * 1)
            if i % 60 == 0:
                out.log("snd.queue", t, "PHT-SND-01", "snd-p01", 5200 + (len(targets) - i) * 9)
                if 5200 + (len(targets) - i) * 9 > 5000:
                    out.alarm("SND-W-3105", t, "PHT-SND-01", "snd-p01", (5200 + (len(targets) - i) * 9, 5000))
        self.loads.append(Load("PHT-SND-01", t0, t, 22, kind="reprocess"))

    # ================================================================ 5. 수신 (PRC) — RV mock
    def deliver(self):
        w = self.w
        subjects = ("FAB1.PHT.TRK.SUMMARY", "FAB1.PHT.SCN.RESULT", "FAB1.PHT.TRK.EVENT", "FAB1.PHT.SCN.EVENT")
        prc1_batch = [(epoch(s), epoch(e)) for job, srv, s, e in self.batch_runs if srv == "PHT-PRC-01"]
        lock_windows = [(epoch(s), epoch(e)) for s, e in self.lock_windows]

        def svc_primary(t: float, m: RvMessage) -> float:
            base = 0.6 if m.kind == "LOT" else 0.22
            if any(s <= t < e for s, e in prc1_batch):
                return 9.0  # 같은 서버에서 집계 배치 실행 → CPU·Lock 경합으로 콜백 처리 지연
            if m.kind == "LOT" and any(s <= t < e for s, e in lock_windows):
                return 60.0  # saveResult FOR UPDATE WAIT 60
            return base * self.rng.uniform(0.8, 1.25)

        net2 = [(epoch(S.S4_NET[0]), epoch(S.S4_NET[1]))]
        bus = RvBus(C.RV_NETWORK, [
            Subscriber("PHT-PRC-01", subjects, C.RV_NETWORK, C.RV_PENDING_MSG_LIMIT, svc_primary),
            Subscriber("PHT-PRC-02", subjects, C.RV_NETWORK, C.RV_PENDING_MSG_LIMIT,
                       lambda t, m: 0.04 * self.rng.uniform(0.8, 1.3), detached=net2),
        ])
        msgs = [RvMessage(epoch(m.t), m.subject, m.seq, m.lot_id, m.txid, m.size, m.kind, {**m.payload, "orig": m})
                for m in self.msgs if DETAIL_START <= m.t < DETAIL_END]
        self.bus_result = bus.run(msgs)
        gaps = {(id(d), d.subscriber): exp for d, exp in detect_gaps(self.bus_result.deliveries)}
        out = self.out
        last_seen = {}
        for d in self.bus_result.deliveries:
            t = from_epoch(d.recv_t)
            server = d.subscriber
            gap = (id(d), server) in gaps
            dup = False
            key = (server, d.msg.subject)
            if key in last_seen and d.msg.seq <= last_seen[key]:
                dup = True
            last_seen[key] = max(last_seen.get(key, 0), d.msg.seq)
            if self.db_ok(server, t):
                out.row("TB_RV_RECV_HIST", (self.next_seq("recv"), d.msg.subject, d.msg.seq, d.msg.lot_id or None,
                                            d.msg.txid, server, ts(t), "Y" if gap else "N"))
            if gap:
                exp = gaps[(id(d), server)]
                out.alarm("PRC-E-4030", t, server, "prc-p01", (d.msg.subject, exp, d.msg.seq), lot=d.msg.lot_id,
                          txid=d.msg.txid)
            if dup:
                out.alarm("PRC-W-4031", t, server, "prc-p01", (d.msg.subject, d.msg.seq), lot=d.msg.lot_id, txid=d.msg.txid)
        for a in self.bus_result.advisories:
            t = from_epoch(a.t)
            out.log("rv.advisory", t, a.subscriber, "prc-p01", a.name, a.detail, sourcetype="pht:rv")
            out.alarm("PRC-W-4032", t + timedelta(milliseconds=3), a.subscriber, "prc-p01", (a.name, a.detail))
        # 구독 subject idle (SUMMARY/RESULT 만, 두 서버 모두)
        for server in ("PHT-PRC-01", "PHT-PRC-02"):
            for subj in ("FAB1.PHT.TRK.SUMMARY", "FAB1.PHT.SCN.RESULT"):
                times = [from_epoch(d.recv_t) for d in self.bus_result.deliveries if d.subscriber == server and d.msg.subject == subj]
                for a, b in zip(times, times[1:]):
                    if (b - a) > timedelta(minutes=20):
                        t = a + timedelta(minutes=20, seconds=self.rng.uniform(0, 59))
                        while t < b:
                            out.alarm("PRC-W-4105", t, server, "prc-p01", (subj, int((t - a).total_seconds() // 60), "-"))
                            t += timedelta(minutes=20)  # idle 이 계속되면 rv.idle.warn.min 마다 재알람

    # ================================================================ 6. 처리 (PRC-01 primary)
    def process(self):
        out, w, rng = self.out, self.w, self.rng
        server, proc = "PHT-PRC-01", "prc-p01"
        got = defaultdict(dict)  # lot -> subject -> (time, wafers)
        recv = defaultdict(set)  # lot -> 수신한 subject
        for d in self.bus_result.deliveries:
            if d.subscriber != server or d.msg.kind != "LOT" or d.msg.payload.get("resend") is not None:
                continue
            lot = self.lot_by_id.get(d.msg.lot_id)
            if not lot:
                continue
            t0, t1 = from_epoch(d.recv_t), from_epoch(d.done_t)
            subj = d.msg.subject
            recv[lot.lot_id].add(subj)
            job = "TRK_SUMMARY" if "TRK" in subj else "SCN_RESULT"
            result, err = "OK", None
            if not w.recipe_ok(lot.recipe, t0):
                result, err = "FAIL", f"Recipe not found: {lot.recipe}"
                out.alarm("PRC-E-4010", t0 + timedelta(milliseconds=30), server, proc, (lot.recipe, lot.product, lot.layer),
                          lot=lot.lot_id, eqp=lot.scn if "SCN" in subj else lot.trk, txid=d.msg.txid)
            elif "SCN" in subj and not w.reticle_ok(lot.reticle, t0):
                result, err = "FAIL", f"Reticle not found: {lot.reticle}"
                out.alarm("PRC-E-4012", t0 + timedelta(milliseconds=35), server, proc, (lot.reticle, lot.lot_id),
                          lot=lot.lot_id, eqp=lot.scn, txid=d.msg.txid)
            else:
                # Spec 판정 + Wafer 요약값
                wafers = lot.wafers - (1 if ("SCN" in subj and lot.reject) else 0)
                got[lot.lot_id][subj] = (t1, wafers)
                self.judge(lot, subj, t0, d.msg.txid)
                if any(s <= t0 < e for s, e in self.lock_windows):
                    result, err = "FAIL", "ORA-30006: resource busy; acquire with WAIT timeout expired"
                    table = "TB_AGG_DAILY" if S.S25_BACKFILL[0] <= t0 < S.S25_BACKFILL[1] else "TB_AGG_HOURLY"
                    out.alarm("PRC-E-4021", t1, server, proc, (table, lot.lot_id, 60000, "ORA-30006"), lot=lot.lot_id,
                              txid=d.msg.txid)
                other = "FAB1.PHT.SCN.RESULT" if "TRK" in subj else "FAB1.PHT.TRK.SUMMARY"
                if other in got[lot.lot_id]:
                    tw = got[lot.lot_id]["FAB1.PHT.TRK.SUMMARY"][1]
                    sw = got[lot.lot_id]["FAB1.PHT.SCN.RESULT"][1]
                    if tw != sw:
                        out.alarm("PRC-W-4040", t1, server, proc, (lot.lot_id, tw, sw), lot=lot.lot_id, eqp=lot.scn,
                                  txid=d.msg.txid)
            out.log("prc.done", t1, server, proc, subj, d.msg.seq, lot.lot_id, int((t1 - t0).total_seconds() * 1000))
            if self.db_ok(server, t1):
                out.row("TB_PROCESS_HIST", (self.next_seq("proc"), lot.lot_id, d.msg.txid, job, server, proc, ts(t0), ts(t1),
                                            result, err))
            elif result == "OK":
                out.alarm("PRC-E-4250", t1, server, proc, (lot.lot_id, job, db_down_cause(self, t1)), lot=lot.lot_id,
                          txid=d.msg.txid)
        # Lot 단위: TRK.SUMMARY 처리 후 SCN.RESULT 가 20분 안에 없으면 PRC-W-4105
        for lot_id, m in got.items():
            if "FAB1.PHT.TRK.SUMMARY" in m and "FAB1.PHT.SCN.RESULT" not in recv[lot_id]:
                lot = self.lot_by_id[lot_id]
                if not self.w.recipe_ok(lot.recipe, m["FAB1.PHT.TRK.SUMMARY"][0]):
                    continue
                t = m["FAB1.PHT.TRK.SUMMARY"][0] + timedelta(minutes=20)
                out.alarm("PRC-W-4105", t, server, proc, ("FAB1.PHT.SCN.RESULT", 20, lot_id), lot=lot_id, eqp=lot.scn)
        self.got = got

    def judge(self, lot: Lot, subj: str, t: datetime, txid: str):
        out, w, rng = self.out, self.w, self.rng
        param = "DOSE" if "SCN" in subj else "FILM_THICK"
        eqp = lot.scn if "SCN" in subj else lot.trk
        spec = w.spec(lot.recipe, param, t)
        base = w.spec(lot.recipe, param, datetime(2026, 1, 1)) if lot.recipe in w.recipe_reg else spec
        tgt, lsl, usl = base
        sd = (usl - lsl) / 8
        shift = rng.gauss(0, sd * 0.3)
        excursion = rng.chance(0.0008)
        oos = 0
        for wi in range(1, lot.wafers + 1):
            wid = f"{wi:02d}"
            if "SCN" in subj and lot.reject and lot.reject[0] == wid:
                continue
            v = tgt + shift + rng.gauss(0, sd) + (sd * 5 if excursion and wi > lot.wafers // 2 else 0)
            v = round(v, 2 if param == "DOSE" else 0)
            judge = "OK" if spec[1] <= v <= spec[2] else "OOS"
            if judge == "OOS":
                oos += 1
                out.alarm("PRC-W-4201", t + timedelta(milliseconds=50 + wi), "PHT-PRC-01", "prc-p01",
                          (lot.lot_id, wid, param, v, spec[1], spec[2]), lot=lot.lot_id, eqp=eqp, wafer=wid, txid=txid)
            if self.db_ok("PHT-PRC-01", t):
                out.row("TB_WAFER_SUMMARY", (lot.lot_id, wid, eqp, param, v, judge))
        if oos:
            out.log("prc.judge.oos", t + timedelta(milliseconds=80), "PHT-PRC-01", "prc-p01", lot.lot_id, param, oos)

    # ================================================================ 7. 배치
    def batches(self):
        out, w, rng = self.out, self.w, self.rng
        self.lock_windows: list[tuple[datetime, datetime]] = []
        runs = []
        for h in hours():
            for job, _, sched, avg in C.BATCHES:
                if sched == "매시 05분":
                    st = h + timedelta(minutes=5)
                elif sched == "매시 10분":
                    st = h + timedelta(minutes=10)
                elif h.hour == {"매일 06:30": 6, "매일 03:00": 3, "매일 05:00": 5}[sched]:
                    st = h + timedelta(minutes=30 if sched == "매일 06:30" else 0)
                else:
                    continue
                server = w.cfg(f"batch.{job}.server", st)
                if job.startswith("AGG"):
                    server = w.cfg("agg.batch.server", st)
                dur = rng.uniform(0.75, 1.3) * avg
                if server == "PHT-PRC-01" and job.startswith("AGG"):
                    dur *= 3.6  # 수신 리스너와 CPU 경합
                runs.append((job, server, st + timedelta(seconds=rng.uniform(0, 2)), dur, None))
                # S11: 같은 배치가 두 번 등록된 구간
                if job == "AGG_HOURLY" and w.cfg("batch.AGG_HOURLY_2.cron", st) is not None:
                    runs.append((job, server, st + timedelta(seconds=rng.uniform(0.2, 1.5)), dur * 2.1, "dup"))
        # S25: 운영자 수동 backfill (기간 지정, 끝에서 한 번 커밋)
        s, e = S.S25_BACKFILL
        runs.append(("AGG_DAILY", "PHT-PRC-02", s, (e - s).total_seconds() / 60, "backfill"))
        seq = 0
        for job, server, st, dur, tag in sorted(runs, key=lambda r: r[2]):
            if st >= DETAIL_END:
                continue
            en = st + timedelta(minutes=dur)
            seq += 1
            status = "OK"
            proc = "prc-p01" if server.startswith("PHT-PRC") else "mon-agent"
            rows = rng.randint(800, 1500) if job == "AGG_HOURLY" else rng.randint(20000, 45000)
            if tag == "backfill":
                rows = 312_480
                out.log("prc.batch.start", st, server, proc, job, "2026-11-26", "2026-12-02")
            elif job.startswith("AGG"):
                out.log("prc.batch.start", st, server, proc, job, (st - timedelta(hours=1)).strftime("%Y-%m-%d %H:00"),
                        st.strftime("%Y-%m-%d %H:00") if job == "AGG_HOURLY" else st.strftime("%Y-%m-%d"))
            if tag == "dup":
                # 앞선 실행이 잡은 행을 기다리는 동안 처리 경로(saveResult)도 같은 행에서 대기
                self.lock_windows.append((st + timedelta(minutes=1), en - timedelta(minutes=1)))
            if tag == "backfill":
                self.lock_windows.append((st + timedelta(minutes=12), en))
            if job.startswith("AGG"):
                out.log("prc.batch.commit", en - timedelta(seconds=2), server, proc, job, rows)
                out.log("prc.batch.end", en, server, proc, job, rows, int((en - st).total_seconds() * 1000))
            if self.db_ok(server, en):
                out.row("TB_BATCH_JOB_HIST", (seq, job, server, ts(st), ts(en), status, rows))
            self.batch_runs.append((job, server, st, en))
            cpu = {"AGG_HOURLY": 18, "AGG_DAILY": 26, "PURGE_TMP": 6, "RESOURCE_ROLLUP": 4, "SPEC_SYNC": 3}[job]
            self.loads.append(Load(server, st, en, cpu, mem_mb=2500 if job.startswith("AGG") else 300, kind="batch"))

    # ================================================================ 실행
    def run(self):
        self.events_proc: list = []
        self.leak_used: set = set()
        self.leaks: list = []
        self.make_lots()
        self.make_files()
        self.batches()
        self.collect_all()
        self.parse_all()
        self.reprocess_flood()
        self.finalize_sends()
        self.deliver()
        self.process()
        self.lot_rows()

    def lot_rows(self):
        for l in self.lots:
            if True:
                self.out.row("TB_LOT_HIST", (l.lot_id, l.trk, l.cell, l.recipe, l.reticle, l.product, l.layer,
                                             self.w.recipes[l.recipe]["STEP_ID"], l.wafers, ts(l.track_in), ts(l.track_out)))


# ---------------------------------------------------------------- helpers
def hours():
    h = DETAIL_START
    while h < DETAIL_END:
        yield h
        h += timedelta(hours=1)


def server_mem(server: str) -> int:
    return next(s[4] for s in C.SERVERS if s[0] == server)


def h_host(w: World, eqp: str) -> str:
    return w.equipment[eqp]["HOST"]


def dt_of(w: World, reticle: str) -> datetime:
    return w.reticle_reg.get(reticle, datetime(2099, 1, 1))


def dt_days(t: datetime, d: int) -> datetime:
    return t + timedelta(days=d)


def db_down_cause(p: Pipeline, t: datetime) -> str:
    if S.S22_PW[0] <= t < S.S22_PW[3]:
        return "ORA-28000: the account is locked" if t >= S.S22_PW[1] else "ORA-28001: the password has expired"
    return "ORA-12541: TNS:no listener"
