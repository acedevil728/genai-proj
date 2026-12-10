"""Tool 호출 루프 (직접 구현, 7일차 run_agent 방식).

- stop_reason == tool_use 동안: Tool 실행 → 결과를 마스킹해서 tool_result 로 붙이고 다시 호출
- 상한: LLM 호출 수, Tool 호출 수, Tool 결과 길이. 한도에 걸리면 Tool 대신 '지금까지 근거로 마무리하라'는 결과를 준다
- 양식 Skill(use_skill)은 조회가 아니라 마무리 단계라 Tool 호출 상한에서 뺀다 (개선 1: 상한에 걸려 양식을 못 읽던 문제)
- 대화는 덧붙이기만 한다 (앞선 메시지를 고치지 않음 — 캐시·사고 블록 보존)
- trace.jsonl 에는 LLM 경계를 넘은 내용(마스킹된 상태)만 쓴다
"""
import json
import time

# Tool 호출 상한에서 빼는 Tool (세지도 막지도 않음)
LIMIT_EXEMPT = frozenset({"use_skill"})


class Trace:
    def __init__(self, path):
        self.f = open(path, "a", encoding="utf8")

    def event(self, **ev):
        ev.setdefault("ts", round(time.time(), 3))
        self.f.write(json.dumps(ev, ensure_ascii=False, default=str) + "\n")
        self.f.flush()

    def close(self):
        self.f.close()


def api_tools(tool_mods) -> list:
    """Tool 모듈 → API 형식. strict 로 입력이 스키마를 지키게 한다."""
    return [{**m.SPEC, "strict": True} for m in tool_mods]


def run_loop(provider, system, tool_mods, messages, masker, trace, settings, state, hooks=None):
    """messages 에 이어서 루프를 돈다. state: {'llm_calls', 'tool_calls', 'usage'} 누적 (재작성 요청 때도 이어서 셈).
    hooks: 화면 진행 표시용 (tool_start(name, input), tool_end(name, input, output, ok)) — 없으면 무시."""
    from .llm import usage_dict

    tools = api_tools(tool_mods)
    impl = {m.SPEC["name"]: m.run for m in tool_mods}
    resp = None
    while state["llm_calls"] < settings.max_steps:
        resp = provider.chat(system, tools, messages)
        state["llm_calls"] += 1
        u = usage_dict(resp)
        for k, v in u.items():
            state["usage"][k] = state["usage"].get(k, 0) + v
        trace.event(type="usage", model=resp.model, stop=resp.stop_reason, **u)
        text = "".join(b.text for b in resp.content if b.type == "text")
        if text:
            trace.event(type="message", role="assistant", text=text)
        messages.append({"role": "assistant", "content": resp.content})

        if resp.stop_reason == "pause_turn":
            continue
        if resp.stop_reason != "tool_use":
            break

        results = []
        for b in [b for b in resp.content if b.type == "tool_use"]:
            state["tool_calls"] += 1
            limited = b.name not in LIMIT_EXEMPT
            if limited:
                state["limited_calls"] = state.get("limited_calls", 0) + 1
            raw_input = masker.unmask_obj(b.input)
            if hooks:
                hooks.tool_start(b.name, raw_input)
            if limited and state["limited_calls"] > settings.max_tool_calls:
                out = {"error": f"조회 Tool 호출 한도({settings.max_tool_calls}회)에 도달했다. 더 조회하지 말고 "
                                "use_skill 로 리포트 양식을 읽은 뒤(use_skill 은 한도와 무관) 지금까지 확인한 근거로 "
                                "최종 리포트를 작성하라 (근거가 부족하면 판단 보류)."}
            elif b.name not in impl:
                out = {"error": f"없는 Tool: {b.name}"}
            else:
                try:
                    out = impl[b.name](**raw_input)
                except Exception as e:  # Tool 버그도 LLM 이 읽을 수 있는 결과로
                    out = {"error": f"{type(e).__name__}: {e}"}
            if hooks:
                hooks.tool_end(b.name, raw_input, out, not (isinstance(out, dict) and "error" in out))
            body = masker.mask(json.dumps(out, ensure_ascii=False))
            if len(body) > settings.max_result_chars:
                body = body[:settings.max_result_chars] + f' ... (결과가 길어 {settings.max_result_chars}자에서 잘림. 조건을 좁혀 다시 조회)'
            is_err = isinstance(out, dict) and "error" in out
            trace.event(type="tool_call", name=b.name, input=b.input, ok=not is_err, output=body)
            results.append({"type": "tool_result", "tool_use_id": b.id, "content": body, "is_error": is_err})
        messages.append({"role": "user", "content": results})

    final_text = "".join(b.text for b in resp.content if b.type == "text") if resp else ""
    stop = resp.stop_reason if resp else "no_call"
    if state["llm_calls"] >= settings.max_steps and stop == "tool_use":
        stop = "step_limit"
    return final_text, stop
