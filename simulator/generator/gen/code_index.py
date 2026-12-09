"""sample_system 코드에서 계약(contract)의 알람·로그 문장 위치(라인 번호)를 찾는다.

생성기가 Splunk 로그의 [Class:line] 을 실제 코드와 맞추고, 알람 정답본(eval/alarm_in_code_truth.csv)을 만드는 데 쓴다.
"""
from __future__ import annotations

import re
import zlib
from pathlib import Path

import contract as C

ROOT = Path(__file__).resolve().parents[2]


class CodeIndex:
    def __init__(self, root: Path = ROOT):
        self.root = root
        self.warnings: list[str] = []
        self.class_files: dict[str, Path] = {}
        for p in list((root / "sample_system").rglob("*.java")) + list((root / "sample_system").rglob("*.cs")):
            self.class_files.setdefault(p.stem, p)
            for m in re.finditer(r"\b(?:class|interface|enum|record)\s+(\w+)", p.read_text(encoding="utf8", errors="replace")):
                self.class_files.setdefault(m.group(1), p)
        self._lines: dict[Path, list[str]] = {}
        self.sites: dict[str, list[dict]] = {}
        for a in C.ALARMS:
            self.sites.setdefault(a["code"], []).append(self._find_alarm(a))
        self._log_cache: dict[tuple[str, str], int] = {}

    def _read(self, p: Path) -> list[str]:
        if p not in self._lines:
            self._lines[p] = p.read_text(encoding="utf8", errors="replace").splitlines() if p.exists() else []
        return self._lines[p]

    def _fallback(self, key: str) -> int:
        return 40 + zlib.crc32(key.encode()) % 160

    def _find_alarm(self, a: dict) -> dict:
        p = self.root / a["file"]
        lines = self._read(p)
        needles = [f'"{a["code"]}"'] + ([f"AlarmCode.{a['const']}"] if a.get("const") else [])
        found = 0
        for i, ln in enumerate(lines):
            if "AlarmManager.raise(" in ln or "AlarmClient.Raise(" in ln:
                window = "\n".join(lines[i:i + 4])
                if any(n in window for n in needles) and a["template"].split("{")[0][:24] in window:
                    found = i + 1
                    break
        if not found:
            # 템플릿이 다음 줄들에 있는 경우: 코드만 일치해도 인정
            for i, ln in enumerate(lines):
                if ("AlarmManager.raise(" in ln or "AlarmClient.Raise(" in ln) and any(n in "\n".join(lines[i:i + 3]) for n in needles):
                    found = i + 1
                    break
        if not found:
            self.warnings.append(f"alarm site not found: {a['code']} in {a['file']}")
            found = self._fallback(a["code"] + a["cls"])
        return {**a, "line": found, "found": bool(lines) and found != self._fallback(a["code"] + a["cls"])}

    def alarm_site(self, code: str, idx: int = 0) -> dict:
        s = self.sites[code]
        return s[min(idx, len(s) - 1)]

    def log_line(self, cls: str, template: str) -> int:
        key = (cls, template)
        if key in self._log_cache:
            return self._log_cache[key]
        p = self.class_files.get(cls)
        line = 0
        if p:
            for i, ln in enumerate(self._read(p)):
                if f'"{template}"' in ln:
                    line = i + 1
                    break
        if not line:
            self.warnings.append(f"log template not found: {cls}: {template}")
            line = self._fallback(cls + template)
        self._log_cache[key] = line
        return line

    def class_line(self, cls: str, pattern: str, default: int = 0) -> int:
        """임의 패턴(메서드 선언 등)의 라인. stack trace 용"""
        p = self.class_files.get(cls)
        if p:
            for i, ln in enumerate(self._read(p)):
                if pattern in ln:
                    return i + 1
        return default or self._fallback(cls + pattern)

    def package_of(self, cls: str) -> str:
        p = self.class_files.get(cls)
        if p and p.suffix == ".java":
            for ln in self._read(p)[:20]:
                m = re.match(r"\s*package\s+([\w.]+);", ln)
                if m:
                    return m.group(1)
        return "com.pht"

    def frame(self, cls: str, method: str, line: int | None = None) -> str:
        ln = line or self.class_line(cls, f" {method}(")
        return f"{self.package_of(cls)}.{cls}.{method}({cls}.java:{ln})"
