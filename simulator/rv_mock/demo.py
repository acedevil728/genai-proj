"""RV mock 동작 확인: 수신자 하나가 느려지면 그 수신자만 DATALOSS 가 난다.

    python -m rv_mock.demo
"""
from .bus import RvBus, RvMessage, Subscriber, detect_gaps


def main():
    msgs = [RvMessage(t=i * 0.2, subject="FAB1.PHT.SCN.EVENT", seq=1000 + i, kind="EVENT") for i in range(600)]
    slow = lambda t, m: 2.0 if 20 <= t <= 80 else 0.1  # 20~80초 동안 콜백이 막힘
    bus = RvBus(";239.10.21.1", [
        Subscriber("PHT-PRC-01", ("FAB1.PHT.SCN.EVENT",), ";239.10.21.1", 200, slow),
        Subscriber("PHT-PRC-02", ("FAB1.PHT.SCN.EVENT",), ";239.10.21.1", 200),
    ])
    r = bus.run(msgs)
    for a in r.advisories:
        print(f"{a.t:7.1f}s {a.subscriber} {a.name} {a.detail}")
    for d, exp in detect_gaps(r.deliveries):
        print(f"gap {d.subscriber} expected={exp} actual={d.msg.seq}")
    print("delivered", {s: sum(1 for d in r.deliveries if d.subscriber == s) for s in ("PHT-PRC-01", "PHT-PRC-02")})


if __name__ == "__main__":
    main()
