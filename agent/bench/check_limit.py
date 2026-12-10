"""개선 1 확인 (API 호출 없음): 조회 Tool 을 상한(20회)보다 많이 부른 뒤에도 use_skill 이 막히지 않는가.

가짜 LLM 이 정해진 순서로 Tool 을 부른다: query_db 를 22번 → use_skill → 최종 답.
기대: query_db 21·22번째는 한도 오류, use_skill 은 정상 결과(양식 본문), 오류 메시지는 use_skill 을 안내.

    python bench/check_limit.py
"""
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tools  # noqa: E402
from pht_agent.config import Settings  # noqa: E402
from pht_agent.loop import LIMIT_EXEMPT, Trace, run_loop  # noqa: E402
from pht_agent.masking import Masker  # noqa: E402

N_QUERY = 22


class FakeProvider:
    """턴마다 Tool 하나를 부르는 가짜 LLM"""

    def __init__(self):
        self.turn = 0

    def chat(self, system, tool_specs, messages):
        self.turn += 1
        usage = NS(input_tokens=0, output_tokens=0)
        if self.turn <= N_QUERY:
            block = NS(type="tool_use", id=f"t{self.turn}", name="query_db",
                       input={"action": "query", "sql": "SELECT 1", "table": None})
            return NS(content=[block], stop_reason="tool_use", model="fake", usage=usage)
        if self.turn == N_QUERY + 1:
            block = NS(type="tool_use", id="skill", name="use_skill", input={"name": "alarm-report"})
            return NS(content=[block], stop_reason="tool_use", model="fake", usage=usage)
        return NS(content=[NS(type="text", text="최종 리포트")], stop_reason="end_turn", model="fake", usage=usage)


def main():
    settings = Settings(provider="fake", model="fake", effort="high", mask_recipe=True)
    state = {"llm_calls": 0, "tool_calls": 0, "usage": {}}
    results = []

    class Hooks:
        def tool_start(self, name, inp):
            pass

        def tool_end(self, name, inp, out, ok):
            results.append((name, ok, str(out)[:80]))

    with tempfile.TemporaryDirectory() as d:
        trace = Trace(Path(d) / "trace.jsonl")
        final, stop = run_loop(FakeProvider(), "sys", tools.load(["query_db", "use_skill"]),
                               [{"role": "user", "content": "x"}], Masker(True), trace, settings, state, Hooks())
        trace.close()

    q = [r for r in results if r[0] == "query_db"]
    s = [r for r in results if r[0] == "use_skill"]
    checks = {
        "use_skill 은 상한 제외 목록에 있음": "use_skill" in LIMIT_EXEMPT,
        f"query_db 1~{settings.max_tool_calls}번째는 실행됨": all(ok for _, ok, _ in q[:settings.max_tool_calls]),
        f"query_db {settings.max_tool_calls + 1}번째부터 한도 오류": all(not ok and "한도" in o for _, ok, o in q[settings.max_tool_calls:]),
        "한도 오류가 use_skill 을 안내함": all("use_skill" in o for _, _, o in q[settings.max_tool_calls:]),
        "한도를 넘긴 뒤 use_skill 정상 실행": len(s) == 1 and s[0][1],
        "최종 답까지 감": stop == "end_turn" and final == "최종 리포트",
        "전체 Tool 호출 수 = 23, 상한에 세는 호출 = 22": state["tool_calls"] == N_QUERY + 1 and state["limited_calls"] == N_QUERY,
    }
    for k, v in checks.items():
        print(("통과 " if v else "실패 ") + k)
    print("use_skill 결과 앞부분:", s[0][2] if s else None)
    sys.exit(0 if all(checks.values()) else 1)


if __name__ == "__main__":
    main()
