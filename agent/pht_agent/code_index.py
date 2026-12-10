"""코드 속 알람 발생 위치 정적 추출 (결정적, LLM 없음).

Java: AlarmManager.raise(AlarmCode.CONST | "코드", ctx, "메시지 템플릿", ...)
C#  : AlarmClient.Raise("코드", ctx, $"메시지 템플릿")
상수 → 코드 대응은 common/alarm/AlarmCode.java 에서 읽는다.
"""
import csv
import re
from functools import lru_cache

from .paths import ALARM_MASTER, CODE_DIR, rel

CONST_RE = re.compile(r'public\s+static\s+final\s+String\s+(\w+)\s*=\s*"([A-Z]{2,3}-[FEWI]-\d{4})"')
RAISE_RE = re.compile(r'(?:AlarmManager\.raise|AlarmClient\.Raise)\(\s*(?:AlarmCode\.(\w+)|"([A-Z]{2,3}-[FEWI]-\d{4})")')
STRING_RE = re.compile(r'\$?"((?:[^"\\]|\\.)*)"')
# 메서드 선언 (Java/C#): [접근자] 반환형 이름( ... — 접근자가 없는 package-private 메서드도 잡는다
METHOD_RE = re.compile(
    r'^\s*(?:@\w+(?:\([^)]*\))?\s+)*(?:(?:public|private|protected|internal|static|final|synchronized|async|override|virtual|abstract)\s+)*'
    r'([\w.]+(?:<[^()]*>)?(?:\[\])?\??)\s+(\w+)\s*\(')
NOT_TYPES = {"return", "new", "else", "throw", "if", "for", "while", "switch", "catch", "case", "await", "using", "lock", "do"}
CLASS_RE = re.compile(r'\b(?:class|record|enum|interface)\s+(\w+)')
CODE_FMT = re.compile(r"^([A-Z]{2,3})-([FEWI])-(\d{4})$")


@lru_cache(maxsize=1)
def constants() -> dict:
    """상수명 → 알람 코드."""
    out = {}
    for p in CODE_DIR.rglob("AlarmCode.java"):
        for m in CONST_RE.finditer(p.read_text(encoding="utf8")):
            out[m.group(1)] = m.group(2)
    return out


def _enclosing(lines, idx):
    """idx 줄을 감싸는 메서드·클래스 이름 (위로 올라가며 찾음)."""
    method = cls = None
    cls_indent = None
    for j in range(idx, -1, -1):
        line = lines[j]
        if method is None:
            m = METHOD_RE.match(line)
            head = line.split("(", 1)[0]
            if (m and m.group(1) not in NOT_TYPES and m.group(2) not in NOT_TYPES
                    and "=" not in head and not line.rstrip().endswith(";")):
                method = m.group(2)
        c = CLASS_RE.search(line)
        if c and not line.strip().startswith(("//", "*", "/*")):
            indent = len(line) - len(line.lstrip())
            # 가장 바깥(들여쓰기가 가장 작은) 클래스 — 파일 안의 중첩 record 등은 건너뜀
            if cls_indent is None or indent < cls_indent:
                cls, cls_indent = c.group(1), indent
    return cls, method


@lru_cache(maxsize=1)
def sites() -> tuple:
    """모든 알람 발생 위치. (code, module, level, const, file, line, class, method, template)"""
    consts = constants()
    out = []
    for p in sorted(list(CODE_DIR.rglob("*.java")) + list(CODE_DIR.rglob("*.cs"))):
        text = p.read_text(encoding="utf-8-sig")
        lines = text.splitlines()
        for m in RAISE_RE.finditer(text):
            const, literal = m.group(1), m.group(2)
            code = consts.get(const) if const else literal
            if not code:
                continue
            line_no = text.count("\n", 0, m.start()) + 1
            # 메시지 템플릿: 호출 뒤 첫 번째 문자열 리터럴 (호출이 여러 줄이어도 됨)
            tail = text[m.end(): m.end() + 600]
            sm = STRING_RE.search(tail)
            template = sm.group(1) if sm else ""
            cls, method = _enclosing(lines, line_no - 1)
            mod, lvl, _ = CODE_FMT.match(code).groups()
            out.append({"code": code, "module": mod, "level": lvl, "const": const, "literal": bool(literal),
                        "file": rel(p), "line": line_no, "class": cls or p.stem, "method": method,
                        "template": template})
    return tuple(out)


@lru_cache(maxsize=1)
def master() -> dict:
    """알람 마스터 (alarm_master.csv): 코드 → 행."""
    with open(ALARM_MASTER, encoding="utf-8-sig") as f:
        return {r["ALARM_CODE"]: r for r in csv.DictReader(f)}


def sites_of(code: str) -> list:
    return [s for s in sites() if s["code"] == code]
