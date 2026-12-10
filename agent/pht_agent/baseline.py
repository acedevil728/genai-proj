"""B0 — 비교 기준: Tool 없이 알람 문장만 LLM 에 준다 (같은 모델·분류표·출력 형식).

Tool·RAG 가 얼마나 보탰는지 보려는 기준선이다. 아이템 1(alarm)만.
"""
from .config import settings
from .llm import ClaudeProvider, usage_dict
from .loop import Trace
from .masking import Masker
from .runner import category_table, config_hash, fallback_result
from .validate import check_alarm

SYSTEM_B0 = """너는 Photo 공정 데이터 처리 시스템(가상)의 알람 원인 분석 담당이다. 조회 도구는 없다. 알람 문장만 보고 판정한다.

판정(verdict): fault(조치 필요 장애) / normal_reason(계획된 작업·정상 동작, 조치 불필요) / noise(정상 범위의 일시적 현상, 조치 불필요) / undetermined(판단 보류).
원인 카테고리(category)는 아래 원인 분류표 값만 쓰고, 분류표의 판정 구분과 verdict 가 맞아야 한다. 판단 보류면 null.

## 원인 분류표 (category · 판정 · 설명)
{table}

## 출력
짧은 설명 뒤 맨 끝에 ```json 블록 하나:
{{"verdict": "...", "category": "... 또는 null", "candidates": [{{"category": "...", "cause": "...", "confidence": "high|medium|low"}}],
 "alarm_registered": null, "code_locations": [], "evidence": [{{"id": "E1", "source": "log", "ref": "입력 알람", "summary": "..."}}],
 "root_cause": "...", "actions": ["..."]}}
"""


def META():
    s = settings()
    return {"name": "b0-no-tools", "provider": s.provider, "model": s.model, "effort": s.effort,
            "mask_recipe": s.mask_recipe, "config_hash": config_hash()}


def run_case(item: str, input_text: str, out_dir, on_event=None) -> dict:
    if item != "alarm":
        raise ValueError("B0 는 아이템 1(alarm)만")
    s = settings()
    provider = ClaudeProvider(s.model, s.effort)
    masker = Masker(s.mask_recipe)
    trace = Trace(out_dir / "trace.jsonl")
    system = SYSTEM_B0.format(table=category_table())
    usage, calls = {}, 0
    try:
        trace.event(type="system", text=system)
        user = masker.mask(f"다음 알람의 원인을 판정해 주세요.\n\n{input_text}")
        trace.event(type="message", role="user", text=user)
        messages = [{"role": "user", "content": user}]
        for _ in range(2):  # 검증에 걸리면 1회 다시 쓰게 함 (본 Agent 와 같은 조건)
            resp = provider.chat(system, [], messages)
            calls += 1
            for k, v in usage_dict(resp).items():
                usage[k] = usage.get(k, 0) + v
            final = "".join(b.text for b in resp.content if b.type == "text")
            trace.event(type="usage", model=resp.model, stop=resp.stop_reason, **usage_dict(resp))
            trace.event(type="message", role="assistant", text=final)
            result, errs = check_alarm(final)
            if not errs:
                break
            fix = "형식 검증에서 다음 문제가 나왔다. 고친 답 전체를 다시 써라.\n" + "\n".join(f"- {e}" for e in errs)
            messages += [{"role": "assistant", "content": resp.content}, {"role": "user", "content": fix}]
            trace.event(type="message", role="user", text=fix)
        if result is None:
            result = fallback_result(item, "; ".join(errs))
        trace.event(type="final", stop=resp.stop_reason, validation_errors=errs)
    finally:
        trace.close()
    return {"result": masker.unmask_obj(result), "report_md": masker.unmask(final),
            "usage": {**usage, "llm_calls": calls, "tool_calls": 0}, "stop": resp.stop_reason, "validation_errors": errs}
