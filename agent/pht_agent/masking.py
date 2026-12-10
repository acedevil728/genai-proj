"""Recipe ID 마스킹 (LLM 호출 경계, 과제 정의서 §7.8).

LLM 으로 가는 모든 글(입력 알람, Tool 결과)에서 Recipe ID 를 <RCP_001> 같은 토큰으로 바꾼다.
LLM 이 Tool 입력에 토큰을 쓰면 실행 전에 원래 값으로 되돌리고, 리포트를 저장할 때도 되돌린다.
대응표는 이 케이스 안에서만, 로컬에만 둔다.
"""
import json
import re

RECIPE_RE = re.compile(r"\bPH-[A-Z0-9]+-[A-Z0-9]+-\d{2}\b")   # PH-<제품>-<층>-<번호>
TOKEN_RE = re.compile(r"<RCP_\d{3}>")


class Masker:
    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self.to_token: dict = {}
        self.to_raw: dict = {}

    def _token(self, raw: str) -> str:
        if raw not in self.to_token:
            tok = f"<RCP_{len(self.to_token) + 1:03d}>"
            self.to_token[raw] = tok
            self.to_raw[tok] = raw
        return self.to_token[raw]

    def mask(self, text: str) -> str:
        if not self.enabled or not text:
            return text
        return RECIPE_RE.sub(lambda m: self._token(m.group(0)), text)

    def unmask(self, text: str) -> str:
        if not text:
            return text
        return TOKEN_RE.sub(lambda m: self.to_raw.get(m.group(0), m.group(0)), text)

    def unmask_obj(self, obj):
        """Tool 입력(dict·list·str)의 토큰을 원래 값으로."""
        return json.loads(self.unmask(json.dumps(obj, ensure_ascii=False)))

    def mask_obj(self, obj):
        return json.loads(self.mask(json.dumps(obj, ensure_ascii=False)))


def leaks(text: str) -> list:
    """원본 Recipe ID 가 남아 있으면 그 목록."""
    return sorted(set(RECIPE_RE.findall(text or "")))
