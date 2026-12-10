"""LLM Adapter — 루프는 chat(system, tools, messages) 하나에만 의존한다 (제공자 중립).

ClaudeProvider: Anthropic SDK. 사내 LLM 은 같은 chat() 을 가진 OpenAI 호환 Provider 를 추가한다 (4단계).
"""
import anthropic


class ClaudeProvider:
    name = "claude"

    def __init__(self, model: str, effort: str, max_tokens: int = 16000):
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        # 429·5xx·연결 오류는 SDK 가 지수 백오프로 재시도한다 (400·401 은 바로 실패)
        self.client = anthropic.Anthropic(max_retries=4, timeout=300)

    def chat(self, system: str, tools: list, messages: list):
        """한 번 호출. 응답 객체를 그대로 돌려준다 (content 는 다음 요청에 그대로 붙인다 — 사고 블록 보존)."""
        kwargs = dict(
            model=self.model,
            max_tokens=self.max_tokens,
            system=system,
            messages=messages,
            output_config={"effort": self.effort},   # 사고 깊이·토큰 사용량 (adaptive thinking 은 기본값)
            cache_control={"type": "ephemeral"},      # 시스템 프롬프트·Tool 정의·앞선 대화를 캐시
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",                      # 안전 분류기가 거절하면 서버가 대체 모델로 다시 실행
        )
        if tools:
            kwargs["tools"] = tools
        return self.client.beta.messages.create(**kwargs)


def usage_dict(resp) -> dict:
    u = resp.usage
    return {"input_tokens": u.input_tokens or 0, "output_tokens": u.output_tokens or 0,
            "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0,
            "cache_write": getattr(u, "cache_creation_input_tokens", 0) or 0}
