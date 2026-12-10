"""Agent 실행 진입점 — bench/run_eval.py 와 cli.py 가 부른다.

run_case(item, input_text, out_dir): 아이템 1(alarm) / 아이템 2(consistency) 를 끝까지 돌려
결과 dict·리포트 md·사용량을 돌려주고, out_dir/trace.jsonl 에 호출 기록(마스킹된 상태)을 남긴다.
"""
import csv
import hashlib
import json
import time
from functools import lru_cache

import tools
from tools.use_skill import catalog

from .config import settings
from .events import StepTracker
from .llm import ClaudeProvider
from .loop import LIMIT_EXEMPT, Trace, run_loop
from .masking import Masker
from .paths import DOCS_DIR, PROMPTS_DIR
from .validate import check_alarm, check_consistency

USER_TEMPLATE = {
    "alarm": "다음 알람의 원인을 분석해 주세요.\n\n{input}",
    "consistency": "모듈 {input} 의 코드 속 알람과 알람 마스터의 불일치를 점검해 주세요.",
}
CHECK = {"alarm": check_alarm, "consistency": check_consistency}
TOOLSET = {"alarm": tools.ALARM_TOOLS, "consistency": tools.CONSISTENCY_TOOLS}


def category_table() -> str:
    with open(DOCS_DIR / "cause_category_table.csv", encoding="utf-8-sig") as f:
        return "\n".join(f"- {r['CATEGORY']} · {r['판정']} · {r['설명']}" for r in csv.DictReader(f))


@lru_cache(maxsize=2)
def system_prompt(item: str) -> str:
    tpl = (PROMPTS_DIR / f"system_{item}.md").read_text(encoding="utf8")
    skills = "\n".join(f"- `{s['name']}`: {s['description']}" for s in catalog())
    return tpl.replace("{category_table}", category_table()).replace("{skill_catalog}", skills)


def config_hash() -> str:
    """실행 조건 지문: 프롬프트·Tool 정의·Skill 이 바뀌면 달라진다 (run_meta 에 기록)."""
    h = hashlib.sha256()
    for item in ("alarm", "consistency"):
        h.update(system_prompt(item).encode())
        for m in tools.load(TOOLSET[item]):
            h.update(json.dumps(m.SPEC, ensure_ascii=False, sort_keys=True).encode())
    for f in sorted((PROMPTS_DIR.parent.parent / "skills").glob("*/SKILL.md")):
        h.update(f.read_bytes())
    h.update(json.dumps({"max_tool_calls_exempt": sorted(LIMIT_EXEMPT)}).encode())
    return h.hexdigest()[:12]


def META():
    s = settings()
    return {"name": "pht-agent-v0", "provider": s.provider, "model": s.model, "effort": s.effort,
            "mask_recipe": s.mask_recipe, "max_tool_calls": s.max_tool_calls,
            "max_tool_calls_exempt": sorted(LIMIT_EXEMPT), "config_hash": config_hash()}


def fallback_result(item: str, why: str) -> dict:
    if item == "alarm":
        return {"verdict": "undetermined", "category": None, "candidates": [], "alarm_registered": None,
                "code_locations": [], "evidence": [], "root_cause": f"(리포트 검증 실패) {why}", "actions": []}
    return {"modules": [], "findings": []}


def run_case(item: str, input_text: str, out_dir, on_event=None) -> dict:
    """on_event(type, data): 화면 진행 표시용 이벤트 (Agent 서비스가 SSE 로 보냄). 없으면 이벤트를 만들지 않는다."""
    t0 = time.time()
    s = settings()
    provider = ClaudeProvider(s.model, s.effort)
    masker = Masker(s.mask_recipe)
    trace = Trace(out_dir / "trace.jsonl")
    system = system_prompt(item)
    mod_list = tools.load(TOOLSET[item])
    state = {"llm_calls": 0, "tool_calls": 0, "usage": {}}
    tracker = StepTracker(item, on_event) if on_event else None
    try:
        trace.event(type="system", text=system)
        user = masker.mask(USER_TEMPLATE[item].format(input=input_text))
        trace.event(type="message", role="user", text=user)
        messages = [{"role": "user", "content": user}]

        final, stop = run_loop(provider, system, mod_list, messages, masker, trace, s, state, tracker)
        result, errs = CHECK[item](final)
        retried = False
        if errs and stop in ("end_turn", "max_tokens"):
            # 저장 전 검증에 걸리면 고칠 점을 알려 주고 한 번 다시 쓰게 한다 (덧붙이기만)
            fix = ("저장 전 검증에서 다음 문제가 나왔다. 문제를 고친 최종 리포트 전체를 다시 써라. "
                   "Tool 은 꼭 필요할 때만 쓴다.\n" + "\n".join(f"- {e}" for e in errs))
            trace.event(type="message", role="user", text=fix)
            messages.append({"role": "user", "content": fix})
            final, stop = run_loop(provider, system, mod_list, messages, masker, trace, s, state, tracker)
            result, errs = CHECK[item](final)
            retried = True
        if result is None:
            result = fallback_result(item, "; ".join(errs) or stop)
        trace.event(type="final", stop=stop, validation_errors=errs, retried=retried)
    finally:
        trace.close()

    # 화면·파일용으로만 원래 Recipe ID 로 되돌린다 (LLM 으로 가지 않는 경로)
    out = {
        "result": masker.unmask_obj(result),
        "report_md": masker.unmask(final),
        "usage": {**state["usage"], "llm_calls": state["llm_calls"], "tool_calls": state["tool_calls"]},
        "stop": stop,
        "validation_errors": errs,
    }
    if tracker:
        tracker.finish(out["result"], out["report_md"], masker, out["usage"], time.time() - t0, s.model, errs)
    return out
