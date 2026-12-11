"""설정: agent/.env 를 읽어 환경 변수로 올린다. 키 값은 어디에도 출력하지 않는다."""
import os
from dataclasses import dataclass

from .paths import AGENT_DIR

ENV_FILE = AGENT_DIR / ".env"


def load_env():
    """.env 의 KEY=VALUE 를 환경 변수로 (이미 있는 값은 덮어쓰지 않음)."""
    if not ENV_FILE.exists():
        return
    for line in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class Settings:
    provider: str
    model: str
    effort: str
    mask_recipe: bool
    max_steps: int = 30        # LLM 호출 상한
    max_tool_calls: int = 20   # Tool 호출 상한 (과제 정의서 §7.3)
    max_result_chars: int = 6000


def settings() -> Settings:
    load_env()
    provider = os.environ.get("LLM_PROVIDER", "claude")
    if provider != "claude":
        raise SystemExit(f"LLM_PROVIDER={provider}: 이번 구현은 claude 만 지원 (사내 LLM Provider 는 4단계)")
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("ANTHROPIC_API_KEY 가 없음: agent/.env 에 넣을 것 (.env.example 참고)")
    return Settings(
        provider=provider,
        model=os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5"),   # 최종 측정 모델
        # PHT_EFFORT: 사고 깊이 (low/medium/high). Claude Code 가 자기 설정을 CLAUDE_EFFORT 로 환경에 두므로 겹치지 않는 이름을 쓴다
        # 기본값 high: 개선 3 에서 medium 을 시험했으나 근거를 못 찾고 틀리는 오판이 늘어 되돌림
        effort=os.environ.get("PHT_EFFORT", "high"),
        mask_recipe=os.environ.get("MASK_RECIPE", "true").lower() != "false",
    )
