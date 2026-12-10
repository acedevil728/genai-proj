"""Tool 단독 실행 도우미: python -m tools.<이름> 값1 값2 --이름 값 ...

인자는 SPEC 의 입력 순서대로 채운다. 숫자처럼 보이면 숫자로 바꾼다. 결과는 JSON 으로 출력.
"""
import json
import sys


def _coerce(v):
    try:
        return int(v)
    except ValueError:
        return v


def main(module):
    props = list(module.SPEC["input_schema"]["properties"])
    kwargs, pos, args = {}, 0, sys.argv[1:]
    i = 0
    while i < len(args):
        a = args[i]
        if a.startswith("--") and i + 1 < len(args):
            kwargs[a[2:].replace("-", "_")] = _coerce(args[i + 1])
            i += 2
            continue
        if pos < len(props):
            kwargs[props[pos]] = _coerce(a)
            pos += 1
        i += 1
    for p in props:  # 스키마상 필수지만 비워 둔 값은 None
        kwargs.setdefault(p, None)
    result = module.run(**kwargs)
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
