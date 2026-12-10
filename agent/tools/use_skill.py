"""Skill 본문 읽기 (단계적 공개): 시스템 프롬프트에는 Skill 이름·설명만, 본문은 필요할 때 이 Tool 로 읽는다."""
import re

from pht_agent.paths import SKILLS_DIR

FRONT = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.S)


def catalog() -> list:
    """skills/<이름>/SKILL.md 의 name·description (시스템 프롬프트용)."""
    out = []
    for f in sorted(SKILLS_DIR.glob("*/SKILL.md")):
        m = FRONT.match(f.read_text(encoding="utf8"))
        meta = dict(re.findall(r"^(\w+):\s*(.+)$", m.group(1), re.M)) if m else {}
        out.append({"name": meta.get("name", f.parent.name), "description": meta.get("description", "")})
    return out


SPEC = {
    "name": "use_skill",
    "description": "Skill(정해진 작업 양식·절차)의 본문을 읽는다. 시스템 프롬프트의 Skill 목록에 있는 이름을 넣는다. "
                   "최종 리포트를 쓰기 직전에 해당 양식 Skill 을 읽고 그대로 따른다.",
    "input_schema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["name"],
        "properties": {"name": {"type": "string"}},
    },
}


def run(name: str) -> dict:
    f = SKILLS_DIR / (name or "").strip() / "SKILL.md"
    if not f.exists():
        return {"error": f"없는 Skill: {name!r}. 있는 것: {[s['name'] for s in catalog()]}"}
    text = f.read_text(encoding="utf8")
    return {"name": name, "content": FRONT.sub("", text, count=1)}


if __name__ == "__main__":
    import sys
    from tools._cli import main
    main(sys.modules[__name__])
