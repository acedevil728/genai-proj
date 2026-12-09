"""근본 원인 시나리오 S1~S26 (과제정의서 §6.7).

근본 원인을 먼저 정하고 그 결과(기준정보·설정 변경, 수집·파싱·RV·리소스·DB 이상)를 파이프라인이 자연스럽게 만들도록 한다.
- 기준정보·설정 변경은 World 의 시점별 값으로 넣는다 (파이프라인이 "그때의 값"으로 동작).
- 그 밖의 외부 요인(원천 서버 계정 만료, 디스크 Full, 설비 EDI 다운 등)은 훅 함수로 제공한다.
- 정답(원인·카테고리·필수 근거)은 eval/ 에만 기록한다. DB·로그에는 시나리오 ID 가 남지 않는다.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from .common import dt
from .world import World, recipe_by


def W(a: str, b: str) -> tuple[datetime, datetime]:
    return dt(a), dt(b)


# ---------------------------------------------------------------- 시나리오 시간창
S1_FTP_PW = W("2026-11-10 03:00:00", "2026-11-10 07:40:00")
S2_SW = dt("2026-11-12 13:30:00")
S2_SPEC_FIX = dt("2026-11-13 10:00:00")
S3_MOVE = W("2026-11-30 17:20:00", "2026-12-02 11:00:00")
S3_BIG_FILE = (dt("2026-12-01 08:00:00"), "PHT-SCN-02", 4_402_341_478)  # 08시 파일 → 09:00 수집
S4_NET = W("2026-11-15 13:40:00", "2026-11-15 17:10:00")
S5_RETICLE = ("RT-P0522-V1-B1", dt("2026-11-18 08:00:00"), dt("2026-11-18 11:30:00"))
S6_NEW = (dt("2026-12-06 07:41:00"), dt("2026-12-06 11:00:00"))
S7_REJECTS = [(dt("2026-11-20 10:14:00"), "LC01", "07", "ALIGN_FAIL"), (dt("2026-12-03 16:40:00"), "LC03", "19", "WAFER_BROKEN_SUSPECT")]
S8_SPEC = W("2026-11-22 08:00:00", "2026-11-23 09:10:00")
S9_STABLE = W("2026-11-24 09:00:00", "2026-11-24 16:30:00")
S10_DISK = W("2026-11-26 14:20:00", "2026-11-26 16:05:00")
S11_DUP = W("2026-11-28 10:40:00", "2026-11-28 15:10:00")
S12_API = dt("2026-11-29 14:02:05")
S13_SW = dt("2026-12-02 09:30:00")
S13_FIX = dt("2026-12-03 15:00:00")
S14_REPROC = dt("2026-11-28 20:30:00")
S15_FILES = [(dt("2026-12-03 13:00:00"), "PHT-SCN-02", 4_939_212_800), (dt("2026-12-03 13:00:00"), "PHT-SCN-01", 4_831_838_208),
             (dt("2026-12-03 13:00:00"), "PHT-SCN-03", 4_724_464_025)]  # 13시 파일 → 14:00 수집
S16_OOM = (dt("2026-12-04 03:00:00"), "PHT-SCN-04", 5_600_000_000, "PHT-SCN-03", 3_165_708_288)
S17_SPIKE = (dt("2026-12-02 08:00:00"), "PHT-COL-01")
S19_EDI_DOWN = ("PHT-TRK-04", *W("2026-11-21 10:00:00", "2026-11-21 13:30:00"))
S20_SSH = ("PHT-TRK-01", dt("2026-11-19 06:40:00"), dt("2026-11-19 10:20:00"))
S21_BIG = ("PHT-SCN-01", [(dt("2026-11-27 13:00:00"), 4_612_431_872), (dt("2026-11-27 14:00:00"), 4_871_920_640),
                          (dt("2026-11-27 15:00:00"), 4_398_046_511)])
S22_PW = (dt("2026-11-25 08:20:00"), dt("2026-11-25 08:23:30"), dt("2026-11-25 09:35:00"), dt("2026-11-25 10:05:00"))
S23_POOL = (dt("2026-11-29 18:00:00"), dt("2026-11-30 08:40:00"), dt("2026-11-30 09:05:00"), dt("2026-11-30 11:30:00"))
S24_LEAK = ("PHT-PRS-01", "prs-p09", [dt("2026-12-05 13:21:08"), dt("2026-12-05 13:47:33"), dt("2026-12-05 14:30:12"),
                                       dt("2026-12-05 15:12:40")], dt("2026-12-05 16:20:00"))
S25_BACKFILL = (dt("2026-12-02 22:00:00"), dt("2026-12-03 00:38:00"))
S26_MAINT = (dt("2026-12-06 02:00:35"), dt("2026-12-06 02:06:50"))


def apply_master_changes(w: World):
    """시나리오의 기준정보·설정 변경을 World 에 반영 (TB_MASTER_CHANGE_HIST 에도 남는다)"""
    # PRC 역할 (서버별 설정)
    w.set_cfg(dt("2026-03-15 10:00:00"), "prc", "PHT-PRC-02", "prc.role", "STANDBY", "OP-013", "이중화 구성")
    # S2 Track SW 업데이트 → CSV 컬럼 1개 삭제, 다음날 인터페이스 스펙 갱신
    w.set_sw(S2_SW, "PHT-TRK-03", "5.3.0", "OP-021", "설비 SW 업그레이드")
    w.set_iface(S2_SPEC_FIX, "TRK03_SUM", "FIELD_COUNT", 23, "OP-031", "TRK-03 SW 5.3.0 대응")
    w.set_iface(S2_SPEC_FIX, "TRK03_SUM", "SPEC_VERSION", "TRK-SUM-2.4", "OP-031", "TRK-03 SW 5.3.0 대응")
    # S3 집계 배치 서버 이동 → 원복
    w.set_cfg(S3_MOVE[0], "prc", "*", "agg.batch.server", "PHT-PRC-01", "OP-012", "PRC-02 부하 분산")
    w.set_cfg(S3_MOVE[1], "prc", "*", "agg.batch.server", "PHT-PRC-02", "OP-013", "원복")
    # S4 PRC-02 RV network 오입력 → 원복
    w.set_cfg(S4_NET[0], "common", "PHT-PRC-02", "rv.network", ";239.10.12.1", "OP-042", "네트워크 정비 후 설정 반영")
    w.set_cfg(S4_NET[1], "common", "PHT-PRC-02", "rv.network", None, "OP-042", "서버별 설정 삭제 (공통값 사용)")
    # S5 신규 Reticle 등록 지연
    ret, _, reg = S5_RETICLE
    w.reticles[ret] = dict(RETICLE_ID=ret, PRODUCT="P0522", LAYER="V1", STATUS="ACTIVE")
    w.reticle_reg[ret] = reg
    w.change(reg, "TB_RETICLE", ret, "INSERT", None, "STATUS=ACTIVE", "OP-031", "신규 Reticle 등록")
    # S6 신규 Product Recipe 등록 지연
    rid = recipe_by(w, "N3A", "M1")
    w.recipe_reg[rid] = S6_NEW[1]
    w.change(S6_NEW[1], "TB_RECIPE", rid, "INSERT", None, "PRODUCT=N3A,LAYER=M1", "OP-032", "신규 Product 등록")
    w.change(dt("2026-12-04 15:20:00"), "TB_RETICLE", "RT-N3A-M1-A1", "INSERT", None, "STATUS=ACTIVE", "OP-031",
             "신규 Product Reticle 등록")
    # S8 Spec 오입력(USL 하향) → 원복
    r8 = recipe_by(w, "P0418", "M1")
    tgt, lsl, usl = w.spec(r8, "DOSE", S8_SPEC[0])
    w.set_spec(S8_SPEC[0], r8, "DOSE", (tgt, lsl, round(tgt + 0.3, 1)), "OP-031", "Dose Spec 정정")
    w.set_spec(S8_SPEC[1], r8, "DOSE", (tgt, lsl, usl), "OP-031", "오입력 원복")
    # S9 파일 안정화 대기 0 → 원복
    w.set_iface(S9_STABLE[0], "SCN02_RES", "STABLE_WAIT_SEC", 0, "OP-011", "수집 지연 개선")
    w.set_iface(S9_STABLE[1], "SCN02_RES", "STABLE_WAIT_SEC", 30, "OP-011", "원복")
    # S11 배치 중복 등록 → 삭제
    w.set_cfg(S11_DUP[0], "batch", "*", "batch.AGG_HOURLY_2.cron", "0 5 * * * ?", "OP-012", "배치 재등록")
    w.set_cfg(S11_DUP[0], "batch", "*", "batch.AGG_HOURLY_2.server", "PHT-PRC-02", "OP-012", "배치 재등록")
    w.set_cfg(S11_DUP[1], "batch", "*", "batch.AGG_HOURLY_2.cron", None, "OP-013", "중복 등록 삭제")
    w.set_cfg(S11_DUP[1], "batch", "*", "batch.AGG_HOURLY_2.server", None, "OP-013", "중복 등록 삭제")
    # S13 Scanner SW 업그레이드 → 스키마 4.3 지원 추가
    w.set_sw(S13_SW, "PHT-SCN-02", "3.9.0", "OP-022", "설비 SW 업그레이드")
    w.config[("prs", "*", "schema.supported.scn")].values[0] = "4.1,4.2"
    w.set_cfg(S13_FIX, "prs", "*", "schema.supported.scn", "4.1,4.2,4.3", "OP-012", "Scanner 스키마 4.3 지원")
    # S20 설비 PC 교체
    eqp, t0, _ = S20_SSH
    w.change(t0, "TB_EQUIPMENT", f"{eqp}.PC_SERIAL", "UPDATE", w.equipment[eqp]["PC_SERIAL"], "TPC-2290", "OP-021",
             "설비 제어 PC 교체 (HW 노후)")
    w.equipment[eqp]["PC_SERIAL"] = "TPC-2290"
    # S23 풀 최대값 상향 → 원복
    w.config[("common", "*", "db.pool.max")].values[0] = "4"
    w.set_cfg(S23_POOL[0], "common", "*", "db.pool.max", "8", "OP-011", "처리량 개선")
    w.set_cfg(S23_POOL[3], "common", "*", "db.pool.max", "4", "OP-013", "원복")


@dataclass
class Hooks:
    w: World

    # ---------------- 수집
    def ftp_reply(self, kind: str, t: datetime) -> str | None:
        """FTP 로그인/전송 실패 응답 (모든 시도 동일)"""
        if kind.startswith("TRK") and S1_FTP_PW[0] <= t < S1_FTP_PW[1]:
            return "530 Login incorrect."
        return None

    def edi_down(self, eqp: str, t: datetime) -> bool:
        return eqp == S19_EDI_DOWN[0] and S19_EDI_DOWN[1] <= t < S19_EDI_DOWN[2]

    def ssh_hostkey_changed(self, eqp: str, t: datetime) -> bool:
        return eqp == S20_SSH[0] and S20_SSH[1] <= t < S20_SSH[2]

    def disk_full(self, server: str, t: datetime) -> bool:
        return server == "PHT-COL-02" and S10_DISK[0] <= t < S10_DISK[1]

    def evt_size(self, eqp: str, hour: datetime) -> int | None:
        if (hour, eqp) == (S3_BIG_FILE[0], S3_BIG_FILE[1]):
            return S3_BIG_FILE[2]
        for h, e, size in S15_FILES:
            if (h, e) == (hour, eqp):
                return size
        if (hour, eqp) == (S16_OOM[0], S16_OOM[1]):
            return S16_OOM[2]
        if (hour, eqp) == (S16_OOM[0], S16_OOM[3]):
            return S16_OOM[4]
        if eqp == S21_BIG[0]:
            for h, size in S21_BIG[1]:
                if h == hour:
                    return size
        return None

    # ---------------- 설비 데이터
    def trk_field_count(self, eqp: str, t: datetime) -> int:
        return 23 if self.w.sw[eqp].at(t) >= "5.3.0" else 24

    def scn_schema(self, eqp: str, t: datetime) -> str:
        return "4.3" if self.w.sw[eqp].at(t) >= "3.9.0" else "4.2"

    def reject(self, cell: str, t0: datetime, t1: datetime):
        for t, c, wafer, reason in S7_REJECTS:
            if c == cell and t0 <= t < t1:
                return wafer, reason
        return None

    # ---------------- DB
    def db_down_windows(self):
        """(서버 집합 None=전체, 시작, 끝) — 이 구간에는 DB 쓰기·알람 저장 불가"""
        return [(None, S22_PW[0], S22_PW[3]), (None, S26_MAINT[0], S26_MAINT[1])]

    def pool_max(self, t: datetime) -> int:
        return int(self.w.cfg("db.pool.max", t))
