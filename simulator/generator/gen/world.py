"""기준 정보(Master)와 시점별 값. 변경 이력(TB_MASTER_CHANGE_HIST)과 함께 관리한다.

값을 시점별로 조회할 수 있어야 파이프라인이 "그때의 설정"으로 동작한다 (예: 안정화 대기 0, 풀 최대 8).
"""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import contract as C
from .common import Rng, dt, ts

TRK_SUM_FIELDS = [
    "LOT_ID", "WAFER_ID", "SLOT_NO", "EQP_ID", "RECIPE_ID", "PRODUCT", "LAYER", "STEP_ID", "COAT_START_DT",
    "COAT_END_DT", "SPIN_RPM", "PR_DISPENSE_ML", "SOFT_BAKE_TEMP", "SOFT_BAKE_SEC", "PEB_TEMP", "PEB_SEC",
    "DEV_TIME_SEC", "HP_TEMP_MAX", "CUP_EXH_PRESSURE", "CHAMBER_TEMP", "CHAMBER_HUMIDITY", "FILM_THICK",
    "FILM_UNIFORMITY", "RESULT_CODE",
]
TRK_SUM_TYPES = {"LOT_ID": ("VARCHAR2", 10), "WAFER_ID": ("VARCHAR2", 2), "SLOT_NO": ("NUMBER", 2),
                 "EQP_ID": ("VARCHAR2", 12), "RECIPE_ID": ("VARCHAR2", 20), "PRODUCT": ("VARCHAR2", 8),
                 "LAYER": ("VARCHAR2", 4), "STEP_ID": ("VARCHAR2", 10), "COAT_START_DT": ("DATE", 19),
                 "COAT_END_DT": ("DATE", 19), "RESULT_CODE": ("VARCHAR2", 4)}
TRK_EVT_FIELDS = [("EVT_DT", 14), ("EQP_ID", 10), ("EVT_CODE", 6), ("LOT_ID", 10), ("WAFER_ID", 2), ("UNIT_ID", 8),
                  ("RECIPE_ID", 16), ("LEVEL", 1), ("PARAM_NAME", 12), ("PARAM_VALUE", 10), ("STATUS", 4), ("TEXT", 40)]
SCN_RES_FIELDS = ["Lot.id", "Lot.product", "Lot.layer", "Lot.recipe", "Lot.reticle", "Lot.eqp", "Lot.startTime",
                  "Lot.endTime", "Wafer.id", "Wafer.slot", "Dose", "FocusOffset", "Leveling", "AlignResult",
                  "OverlayX", "OverlayY", "ShotCount", "Status", "RejectReason"]
SCN_EVT_FIELDS = ["Event.time", "Event.code", "Event.lot", "Event.wafer", "Event.unit", "Event.detail"]

OPERATORS = [
    ("OP-001", "김도윤", "Photo운영팀", "OPERATOR"), ("OP-002", "이서연", "Photo운영팀", "OPERATOR"),
    ("OP-003", "박지훈", "Photo운영팀", "LEADER"), ("OP-011", "최민준", "시스템운영팀", "ENGINEER"),
    ("OP-012", "정하은", "시스템운영팀", "ENGINEER"), ("OP-013", "강태호", "시스템운영팀", "LEADER"),
    ("OP-021", "윤지아", "설비기술팀", "ENGINEER"), ("OP-022", "임현우", "설비기술팀", "ENGINEER"),
    ("OP-031", "한수빈", "기준정보팀", "ENGINEER"), ("OP-032", "오세훈", "기준정보팀", "ENGINEER"),
    ("OP-041", "서지원", "DBA", "DBA"), ("OP-042", "신동민", "인프라팀", "ENGINEER"),
]


class Versioned:
    """키별 시점 값. set(t, v) 로 변경을 쌓고 at(t) 로 조회"""

    def __init__(self, initial):
        self.times: list[datetime] = [datetime(2000, 1, 1)]
        self.values: list = [initial]

    def set(self, t: datetime, v):
        i = bisect_right(self.times, t)
        self.times.insert(i, t)
        self.values.insert(i, v)

    def at(self, t: datetime):
        return self.values[bisect_right(self.times, t) - 1]

    @property
    def final(self):
        return self.values[-1]


@dataclass
class World:
    rng: Rng
    equipment: dict = field(default_factory=dict)
    interfaces: dict = field(default_factory=dict)
    recipes: dict = field(default_factory=dict)
    specs: dict = field(default_factory=dict)  # (recipe, param) -> Versioned((target, lsl, usl))
    reticles: dict = field(default_factory=dict)
    config: dict = field(default_factory=dict)  # (module, server, key) -> Versioned(value)
    sw: dict = field(default_factory=dict)  # eqp -> Versioned(version)
    iface_v: dict = field(default_factory=dict)  # (if_id, field) -> Versioned
    recipe_reg: dict = field(default_factory=dict)  # recipe -> registered datetime
    reticle_reg: dict = field(default_factory=dict)
    changes: list = field(default_factory=list)

    # ------------------------------------------------------------ 변경 기록
    def change(self, t: datetime, table: str, key: str, chg_type: str, before, after, oper: str, note: str = ""):
        self.changes.append((t, table, key, chg_type, before, after, oper, note))

    def cfg(self, key: str, t: datetime, server: str = "*", module: str | None = None):
        for (m, s, k), v in self.config.items():
            if k == key and s == server and (module is None or m == module):
                val = v.at(t)
                if val is not None or server == "*":
                    return val
        if server != "*":
            return self.cfg(key, t, "*", module)
        raise KeyError(key)

    def set_cfg(self, t, module, server, key, value, oper, note=""):
        k = (module, server, key)
        before = self.config[k].at(t) if k in self.config else None
        if k not in self.config:
            self.config[k] = Versioned(None)
        self.config[k].set(t, value)
        self.change(t, "TB_CONFIG", f"{module}/{server}/{key}", "INSERT" if before is None else
                    ("DELETE" if value is None else "UPDATE"), before, value, oper, note)

    def iface(self, if_id: str, fld: str, t: datetime):
        return self.iface_v[(if_id, fld)].at(t)

    def set_iface(self, t, if_id, fld, value, oper, note=""):
        v = self.iface_v[(if_id, fld)]
        before = v.at(t)
        v.set(t, value)
        self.change(t, "TB_INTERFACE", f"{if_id}.{fld}", "UPDATE", before, value, oper, note)

    def spec(self, recipe: str, param: str, t: datetime):
        v = self.specs.get((recipe, param))
        return v.at(t) if v else None

    def set_spec(self, t, recipe, param, triple, oper, note=""):
        before = self.specs[(recipe, param)].at(t)
        self.specs[(recipe, param)].set(t, triple)
        self.change(t, "TB_RECIPE_SPEC", f"{recipe}.{param}", "UPDATE",
                    f"TARGET={before[0]},LSL={before[1]},USL={before[2]}",
                    f"TARGET={triple[0]},LSL={triple[1]},USL={triple[2]}", oper, note)

    def set_sw(self, t, eqp, version, oper, note=""):
        before = self.sw[eqp].at(t)
        self.sw[eqp].set(t, version)
        self.change(t, "TB_EQUIPMENT", f"{eqp}.SW_VERSION", "UPDATE", before, version, oper, note)

    def recipe_ok(self, recipe: str, t: datetime) -> bool:
        r = self.recipe_reg.get(recipe)
        return r is not None and r <= t

    def reticle_ok(self, reticle: str, t: datetime) -> bool:
        r = self.reticle_reg.get(reticle)
        return r is not None and r <= t


def recipe_id(product: str, layer: str, rng: Rng | None = None, nn: int | None = None) -> str:
    return f"PH-{product}-{layer}-{nn:02d}"


def build_world(rng: Rng) -> World:
    w = World(rng)
    # ---------------- 설비
    for cell, trk, scn in C.CELLS:
        n = trk[-2:]
        w.equipment[trk] = dict(EQP_ID=trk, EQP_TYPE="TRACK", CELL_ID=cell, MODEL=C.TRK_MODEL, VENDOR=C.TRK_VENDOR,
                                STATUS="RUN", USE_YN="Y", HOST=f"trk{n}-eqp.fab1.local", PC_SERIAL=f"TPC-{1100 + int(n) * 37}")
        w.equipment[scn] = dict(EQP_ID=scn, EQP_TYPE="SCANNER", CELL_ID=cell, MODEL=C.SCN_MODEL, VENDOR=C.SCN_VENDOR,
                                STATUS="RUN", USE_YN="Y", HOST=f"scn{n}-eqp.fab1.local", PC_SERIAL=f"SPC-{2200 + int(n) * 41}")
        w.sw[trk] = Versioned(C.TRK_SW_BASE)
        w.sw[scn] = Versioned(C.SCN_SW_BASE)
    # ---------------- 인터페이스
    for cell, trk, scn in C.CELLS:
        for eqp, kinds in ((trk, ("TRK_SUM", "TRK_EDI", "TRK_EVT")), (scn, ("SCN_RES", "SCN_EVT"))):
            n = eqp[-2:]
            for kind in kinds:
                data_kind, method, fmt, fcnt, timeout, stable, spec_v = C.INTERFACE_KINDS[kind]
                if_id = f"{eqp[4:7]}{n}_{kind.split('_')[1]}"
                if method == "FTP":
                    src = C.SOURCE_FTP[eqp[4:7]]
                    endpoint = f"ftp://{src}/out/{eqp[4:7].lower()}{n}/{data_kind.lower()}"
                elif method == "HTTP":
                    endpoint = C.CONFIG_KEYS["col"]["edi.endpoint.template"].replace("{eqpHost}", w.equipment[eqp]["HOST"])
                else:
                    endpoint = f"ssh://{C.CONFIG_KEYS['col']['ssh.user']}@{w.equipment[eqp]['HOST']}"
                pattern = C.FILE_PATTERNS[kind].replace("{n}", n)
                w.interfaces[if_id] = dict(IF_ID=if_id, EQP_ID=eqp, KIND=kind, DATA_KIND=data_kind, COLLECT_METHOD=method,
                                           ENDPOINT=endpoint, FILE_PATTERN=pattern, FILE_FORMAT=fmt,
                                           SRC_PATH=f"/out/{eqp[4:7].lower()}{n}/{data_kind.lower()}",
                                           RETRY_CNT=2)
                for fld, v in (("FIELD_COUNT", fcnt), ("TIMEOUT_SEC", timeout), ("STABLE_WAIT_SEC", stable),
                               ("SPEC_VERSION", spec_v)):
                    w.iface_v[(if_id, fld)] = Versioned(v)
    # ---------------- Recipe / Spec / Reticle
    base_reg = dt("2025-11-03 10:00:00")
    for i, p in enumerate(C.PRODUCTS):
        for j, l in enumerate(C.LAYERS):
            rid = recipe_id(p, l, nn=(i * 3 + j * 2) % 9 + 1)
            w.recipes[rid] = dict(RECIPE_ID=rid, EQP_TYPE="CELL", PRODUCT=p, LAYER=l, STEP_ID=f"{l}-PH{10 + j}", USE_YN="Y")
            w.recipe_reg[rid] = base_reg + timedelta(days=i * 40 + j * 3)
            dose = round(rng.uniform(26, 34), 1)
            w.specs[(rid, "DOSE")] = Versioned((dose, round(dose - 1.5, 1), round(dose + 1.5, 1)))
            w.specs[(rid, "FOCUS")] = Versioned((0.0, -0.08, 0.08))
            rpm = rng.choice([1500, 1800, 2000, 2500, 3000])
            w.specs[(rid, "SPIN_RPM")] = Versioned((rpm, rpm - 50, rpm + 50))
            w.specs[(rid, "PEB_TEMP")] = Versioned((110.0, 109.0, 111.0))
            thick = rng.choice([1200, 1800, 2500, 4200, 8000])
            w.specs[(rid, "FILM_THICK")] = Versioned((thick, round(thick * 0.97), round(thick * 1.03)))
            ret = f"RT-{p}-{l}-A1"
            w.reticles[ret] = dict(RETICLE_ID=ret, PRODUCT=p, LAYER=l, STATUS="ACTIVE")
            w.reticle_reg[ret] = w.recipe_reg[rid] - timedelta(days=2)
    # 신규 Product (S6) — 12/06 11:00 등록
    rid = recipe_id(C.NEW_PRODUCT, "M1", nn=1)
    w.recipes[rid] = dict(RECIPE_ID=rid, EQP_TYPE="CELL", PRODUCT=C.NEW_PRODUCT, LAYER="M1", STEP_ID="M1-PH11", USE_YN="Y")
    for prm, tr in (("DOSE", (29.4, 27.9, 30.9)), ("FOCUS", (0.0, -0.08, 0.08)), ("SPIN_RPM", (2000, 1950, 2050)),
                    ("PEB_TEMP", (110.0, 109.0, 111.0)), ("FILM_THICK", (1800, 1746, 1854))):
        w.specs[(rid, prm)] = Versioned(tr)
    w.reticles[f"RT-{C.NEW_PRODUCT}-M1-A1"] = dict(RETICLE_ID=f"RT-{C.NEW_PRODUCT}-M1-A1", PRODUCT=C.NEW_PRODUCT,
                                                   LAYER="M1", STATUS="ACTIVE")
    w.reticle_reg[f"RT-{C.NEW_PRODUCT}-M1-A1"] = dt("2026-12-04 15:20:00")
    # ---------------- 설정 (현재값 기준으로 시작, 시나리오가 과거 시점 변경을 덧붙임)
    for module, kv in C.CONFIG_KEYS.items():
        for k, v in kv.items():
            w.config[(module, "*", k)] = Versioned(v)
    for job, server, sched, _ in C.BATCHES:
        cron = {"매시 05분": "0 5 * * * ?", "매일 06:30": "0 30 6 * * ?", "매일 03:00": "0 0 3 * * ?",
                "매시 10분": "0 10 * * * ?", "매일 05:00": "0 0 5 * * ?"}[sched]
        w.config[("batch", "*", f"batch.{job}.cron")] = Versioned(cron)
        w.config[("batch", "*", f"batch.{job}.server")] = Versioned(server)
    return w


def background_changes(w: World, rng: Rng):
    """시나리오와 무관한 평범한 변경 (분석 시 '변경 이력만 보면 답이 나오는' 상황을 막는 노이즈)"""
    t = dt("2026-11-09 10:12:00")
    w.set_spec(t, recipe_by(w, "P0231", "V1"), "FOCUS", (0.0, -0.07, 0.07), "OP-031", "Focus 관리폭 축소 (품질 요청)")
    w.set_cfg(dt("2026-11-10 15:40:00"), "col", "*", "collect.retry.backoff.ms", "3000", "OP-011", "백오프 재확인 (값 동일)")
    w.set_spec(dt("2026-11-14 09:05:00"), recipe_by(w, "P0607", "M2"), "PEB_TEMP", (110.5, 109.5, 111.5), "OP-032",
               "PEB 조건 변경 (공정 개선)")
    w.set_sw(dt("2026-11-17 06:10:00"), "PHT-SCN-04", "3.8.2", "OP-022", "정기 패치")
    w.set_cfg(dt("2026-11-20 11:00:00"), "mon", "*", "hang.sec", "300", "OP-012", "점검 (값 동일)")
    w.set_sw(dt("2026-11-26 05:40:00"), "PHT-TRK-02", "5.2.3", "OP-021", "정기 패치 (인터페이스 변경 없음)")
    w.set_spec(dt("2026-12-01 13:30:00"), recipe_by(w, "P0522", "CT"), "SPIN_RPM",
               _shift(w.spec(recipe_by(w, "P0522", "CT"), "SPIN_RPM", dt("2026-12-01 13:30:00")), 100), "OP-031",
               "막두께 보정용 RPM 상향")
    w.set_cfg(dt("2026-12-04 17:00:00"), "snd", "*", "rv.publish.warn.ms", "2000", "OP-011", "점검 (값 동일)")
    w.set_sw(dt("2026-12-07 06:30:00"), "PHT-TRK-04", "5.2.3", "OP-021", "정기 패치 (인터페이스 변경 없음)")
    # 신규 Recipe/Reticle 정상 등록 (Lot 투입 전에 등록된 평범한 사례)
    for (p, l, d) in (("P0418", "CT", "2026-11-11 14:00:00"), ("P0607", "V1", "2026-11-23 10:30:00")):
        ret = f"RT-{p}-{l}-B1"
        w.reticles[ret] = dict(RETICLE_ID=ret, PRODUCT=p, LAYER=l, STATUS="ACTIVE")
        w.reticle_reg[ret] = dt(d)
        w.change(dt(d), "TB_RETICLE", ret, "INSERT", None, "STATUS=ACTIVE", "OP-031", "Reticle 추가 제작분 등록")


def _shift(triple, d):
    return (triple[0] + d, triple[1] + d, triple[2] + d)


def recipe_by(w: World, product: str, layer: str) -> str:
    return next(r for r, v in w.recipes.items() if v["PRODUCT"] == product and v["LAYER"] == layer)


def master_rows(w: World) -> dict:
    """DETAIL_END 시점 기준 마스터 테이블 행"""
    end = dt(C.DETAIL_END) + timedelta(hours=23, minutes=59)
    rows = {}
    rows["TB_EQUIPMENT"] = [
        (e["EQP_ID"], e["EQP_TYPE"], e["CELL_ID"], e["MODEL"], e["VENDOR"], w.sw[e["EQP_ID"]].at(end), e["STATUS"],
         e["USE_YN"], e["HOST"], e["PC_SERIAL"]) for e in w.equipment.values()]
    rows["TB_SERVER"] = [(s[0], s[2], s[1], s[3], s[4], s[5], s[6], s[7], "Y") for s in C.SERVERS]
    rows["TB_INTERFACE"] = []
    rows["TB_INTERFACE_FIELD"] = []
    for i in w.interfaces.values():
        fc = w.iface(i["IF_ID"], "FIELD_COUNT", end)
        rows["TB_INTERFACE"].append((
            i["IF_ID"], i["EQP_ID"], i["DATA_KIND"], i["COLLECT_METHOD"], i["ENDPOINT"], i["FILE_PATTERN"],
            i["FILE_FORMAT"], fc, i["SRC_PATH"], w.iface(i["IF_ID"], "TIMEOUT_SEC", end), i["RETRY_CNT"],
            w.iface(i["IF_ID"], "STABLE_WAIT_SEC", end), w.iface(i["IF_ID"], "SPEC_VERSION", end),
            ts(last_change(w, "TB_INTERFACE", i["IF_ID"]) or dt("2026-03-02 09:00:00"))))
        if i["KIND"] == "TRK_SUM":
            fields = [f for f in TRK_SUM_FIELDS if not (fc == 23 and f == "CUP_EXH_PRESSURE")]
            for seq, f in enumerate(fields, 1):
                typ, ln = TRK_SUM_TYPES.get(f, ("NUMBER", 12))
                rows["TB_INTERFACE_FIELD"].append((i["IF_ID"], seq, f, typ, ln, "N" if seq <= 8 else "Y"))
        elif i["KIND"] == "TRK_EVT":
            for seq, (f, ln) in enumerate(TRK_EVT_FIELDS, 1):
                rows["TB_INTERFACE_FIELD"].append((i["IF_ID"], seq, f, "CHAR", ln, "N" if seq <= 3 else "Y"))
        elif i["KIND"] == "SCN_RES":
            for seq, f in enumerate(SCN_RES_FIELDS, 1):
                rows["TB_INTERFACE_FIELD"].append((i["IF_ID"], seq, f, "XML", 0, "Y" if f == "RejectReason" else "N"))
        elif i["KIND"] == "SCN_EVT":
            for seq, f in enumerate(SCN_EVT_FIELDS, 1):
                rows["TB_INTERFACE_FIELD"].append((i["IF_ID"], seq, f, "XML", 0, "Y"))
    rows["TB_RV_SUBJECT"] = [(s, C.RV_SERVICE, C.RV_NETWORK, C.RV_DAEMON, p, sub, "Y") for s, p, sub in C.RV_SUBJECTS]
    rows["TB_RECIPE"] = [(r["RECIPE_ID"], r["EQP_TYPE"], r["PRODUCT"], r["LAYER"], r["STEP_ID"], r["USE_YN"],
                          ts(w.recipe_reg[r["RECIPE_ID"]])) for r in w.recipes.values() if r["RECIPE_ID"] in w.recipe_reg]
    rows["TB_RECIPE_SPEC"] = [(rid, prm, *v.at(end)) for (rid, prm), v in w.specs.items() if rid in w.recipe_reg]
    rows["TB_RETICLE"] = [(r["RETICLE_ID"], r["PRODUCT"], r["LAYER"], r["STATUS"], ts(w.reticle_reg[r["RETICLE_ID"]]))
                          for r in w.reticles.values() if r["RETICLE_ID"] in w.reticle_reg]
    rows["TB_CONFIG"] = []
    for (m, s, k), v in w.config.items():
        if v.at(end) is None:
            continue
        rows["TB_CONFIG"].append((m, s, k, str(v.at(end)), ts(last_change(w, "TB_CONFIG", f"{m}/{s}/{k}") or dt("2026-09-08 10:00:00"))))
    rows["TB_OPERATOR"] = OPERATORS
    rows["TB_MASTER_CHANGE_HIST"] = [
        (i + 1, tb, key, ct, None if b is None else str(b), None if a is None else str(a), ts(t), op, note)
        for i, (t, tb, key, ct, b, a, op, note) in enumerate(sorted(w.changes, key=lambda c: c[0]))]
    return rows


def last_change(w: World, table: str, key_prefix: str):
    ts_ = [c[0] for c in w.changes if c[1] == table and c[2].startswith(key_prefix)]
    return max(ts_) if ts_ else None
