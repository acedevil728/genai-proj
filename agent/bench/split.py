"""정답셋을 평가셋 / 테스트셋으로 나눈다 (시드 고정, 다시 돌려도 같은 결과).

아이템 1 (알람 원인 분석): 유형별 3:1.
  - 테스트셋에는 평가셋에 없는 시나리오(숨긴 시나리오)를 통째로 3개 이상 넣는다 → 과적합 확인.
  - 나머지 테스트 자리는 남은 시나리오에서 고르되, 한 시나리오가 평가셋에서 사라지지 않게 한다.
  - 로그 라인 / JSON 입력이 한쪽으로 쏠리지 않게 고른다.
아이템 2 (코드↔마스터 불일치 점검): 모듈로 나눈다.

결과는 정답 폴더(simulator/eval/split.json)에 쓴다. Agent 는 이 폴더를 읽지 못한다.

    python bench/split.py            # 만들기 (이미 있으면 같은지 확인만)
    python bench/split.py --force    # 덮어쓰기 (확인 방법이 바뀌므로 개선 중에는 쓰지 않는다)
"""
import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVAL_DIR = ROOT / "simulator" / "eval"
OUT = EVAL_DIR / "split.json"
SEED = 20261210

# 유형별 테스트 건수 (전체의 약 1/4)
TEST_QUOTA = {"연쇄": 6, "단일": 4, "DB": 3, "정상사유": 2, "리소스": 1, "정상범위": 1, "미등록": 1}
MIN_HIDDEN = 3
# 아이템 2: 평가 모듈(불일치 없는 COM·UI 는 오탐 측정용) / 테스트 모듈
CONSISTENCY = {"eval": ["COL", "PRS", "PRC", "COM", "UI"], "test": ["SND", "MON"]}


TEST_UNANSWERABLE = {"U04"}  # 답 없는 문항 4건 중 테스트로 보낼 것 (나머지 3건은 평가)


def load_cases():
    with open(EVAL_DIR / "eval_set.jsonl", encoding="utf8") as f:
        return [json.loads(line) for line in f]


def load_extra():
    """추가 케이스(simulator/generator/extra_cases.py): 지저분한 입력 X는 원본과 같은 쪽, 답 없는 문항 U는 위 설정대로."""
    p = EVAL_DIR / "eval_extra.jsonl"
    if not p.exists():
        return []
    with open(p, encoding="utf8") as f:
        return [json.loads(line) for line in f]


def pick_hidden(by_scn, scn_type, rng):
    """테스트 할당량 안에 통째로 들어가는 시나리오 중에서, 서로 다른 유형으로 숨긴 시나리오를 고른다."""
    candidates = [s for s, cases in by_scn.items() if len(cases) <= TEST_QUOTA[scn_type[s]]]
    rng.shuffle(candidates)
    hidden, used_types = [], set()
    for s in sorted(candidates, key=lambda s: len(by_scn[s])):  # 작은 시나리오부터 (테스트 자리를 덜 씀)
        t = scn_type[s]
        if t in used_types:
            continue
        hidden.append(s)
        used_types.add(t)
        if len(hidden) >= MIN_HIDDEN + 1:  # 여유 있게 1개 더
            break
    if len(hidden) < MIN_HIDDEN:
        sys.exit(f"숨긴 시나리오를 {MIN_HIDDEN}개 이상 고르지 못함: {hidden}")
    return hidden


def make_split():
    rng = random.Random(SEED)
    cases = load_cases()
    by_scn = defaultdict(list)
    for c in cases:
        by_scn[c["scenario"]].append(c)
    scn_type = {s: cs[0]["type"] for s, cs in by_scn.items()}
    # 한 시나리오 안의 유형이 하나인지 확인 (할당량 계산의 전제)
    for s, cs in by_scn.items():
        assert len({c["type"] for c in cs}) == 1, f"{s} 에 유형이 섞여 있음"

    hidden = pick_hidden(by_scn, scn_type, rng)
    test = [c for s in hidden for c in by_scn[s]]
    left = Counter(TEST_QUOTA)
    for c in test:
        left[c["type"]] -= 1

    # 남은 자리: 유형별로, 시나리오에 1건 이상 남기면서, 입력 형식이 덜 뽑힌 쪽을 먼저
    fmt_count = Counter(c["input_format"] for c in test)
    taken_per_scn = Counter()
    pool = [c for c in cases if c["scenario"] not in hidden]
    rng.shuffle(pool)
    for typ in TEST_QUOTA:
        while left[typ] > 0:
            options = [c for c in pool if c["type"] == typ and c not in test
                       and taken_per_scn[c["scenario"]] + 1 < len(by_scn[c["scenario"]])]
            if not options:
                sys.exit(f"{typ} 테스트 자리를 채울 케이스가 없음")
            # 이미 덜 뽑힌 시나리오, 덜 뽑힌 입력 형식 우선
            options.sort(key=lambda c: (taken_per_scn[c["scenario"]], fmt_count[c["input_format"]]))
            c = options[0]
            test.append(c)
            taken_per_scn[c["scenario"]] += 1
            fmt_count[c["input_format"]] += 1
            left[typ] -= 1

    test_ids = sorted(c["case_id"] for c in test)
    eval_ids = sorted(c["case_id"] for c in cases if c["case_id"] not in set(test_ids))
    for x in load_extra():
        to_test = (x["source_case"] in test_ids) if x.get("source_case") else (x["case_id"] in TEST_UNANSWERABLE)
        (test_ids if to_test else eval_ids).append(x["case_id"])
    return {
        "seed": SEED,
        "alarm": {
            "eval": eval_ids,
            "test": test_ids,
            "hidden_scenarios": sorted(hidden),
        },
        "consistency": CONSISTENCY,
    }


def describe(split):
    cases = {c["case_id"]: c for c in load_cases() + load_extra()}
    lines = []
    for name in ("eval", "test"):
        ids = split["alarm"][name]
        t = Counter(cases[i]["type"] for i in ids)
        f = Counter(cases[i]["input_format"] for i in ids)
        h = Counter(cases[i]["seen_in_history"] for i in ids)
        scn = {cases[i]["scenario"] for i in ids}
        lines.append(f"{name}: {len(ids)}건, 시나리오 {len(scn)}개 | 유형 {dict(t)} | 입력 {dict(f)} | 과거 이력 있음 {h[True]} / 없음 {h[False]}")
    ev_scn = {cases[i]["scenario"] for i in split["alarm"]["eval"]}
    hidden = split["alarm"]["hidden_scenarios"]
    assert not (set(hidden) & ev_scn), "숨긴 시나리오가 평가셋에 들어 있음"
    lines.append(f"숨긴 시나리오(테스트에만): {', '.join(hidden)}")
    lines.append(f"아이템 2 평가 모듈 {split['consistency']['eval']} / 테스트 모듈 {split['consistency']['test']}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="이미 있는 split.json 을 덮어쓴다")
    args = ap.parse_args()
    split = make_split()
    if OUT.exists() and not args.force:
        old = json.loads(OUT.read_text(encoding="utf8"))
        if old != split:
            sys.exit("split.json 이 이미 있고 지금 계산과 다름. 확인 방법을 바꾸려면 --force (개선 중에는 금지)")
        print("split.json 그대로 (변경 없음)")
    else:
        OUT.write_text(json.dumps(split, ensure_ascii=False, indent=2), encoding="utf8")
        print(f"썼음: {OUT}")
    print(describe(split))


if __name__ == "__main__":
    main()
