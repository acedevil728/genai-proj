"""
RV(Rendezvous) 메시지 버스 Mock.

실제 TIBCO RV 의 분석에 중요한 성질만 흉내 낸다 (과제정의서 §4.4).
- non-buffered / 신뢰 전송 미보장: publish 가 성공해도 수신은 보장되지 않는다.
- multicast: 같은 subject 를 구독하는 모든 수신자에게 각각 전달된다.
- 수신자별 대기 큐(pending)가 한도를 넘으면 daemon 이 메시지를 버리고 advisory 를 낸다.
    _RV.WARN.SYSTEM.CLIENT.SLOWCONSUMER   (대기 큐가 한도의 80% 초과)
    _RV.ERROR.SYSTEM.DATALOSS.INBOUND.BCAST (버려진 메시지 수)
- 수신자가 다른 network 에 붙어 있으면(설정 오류) 아무것도 받지 못하고 advisory 도 없다.

수신 처리 속도는 수신 서버 상태(콜백 처리 시간)에 따라 달라진다. 호출자가 service_time(t, msg) 함수를 준다.
시간은 epoch 초(float)로 다룬다.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Iterable


@dataclass(order=True)
class RvMessage:
    t: float  # 발행 시각
    subject: str = field(compare=False)
    seq: int = field(compare=False)
    lot_id: str = field(compare=False, default="")
    txid: str = field(compare=False, default="")
    size: int = field(compare=False, default=0)
    kind: str = field(compare=False, default="LOT")  # LOT | EVENT | REPROCESS
    payload: dict = field(compare=False, default_factory=dict)


@dataclass
class Delivery:
    msg: RvMessage
    subscriber: str
    recv_t: float  # 콜백 시작 시각
    done_t: float  # 콜백 종료 시각
    backlog: int  # 도착 시점 대기 큐 길이


@dataclass
class Advisory:
    t: float
    subscriber: str
    name: str
    detail: str


@dataclass
class Subscriber:
    name: str  # 수신 서버 ID
    subjects: tuple[str, ...]
    network: str
    pending_limit: int = 200
    # 메시지 1건 콜백 처리 시간(초) — 서버 상태에 따라 호출자가 결정
    service_time: Callable[[float, RvMessage], float] = lambda t, m: 0.25
    # (start, end) 동안 다른 network 에 붙어 있음 (수신 불가)
    detached: list[tuple[float, float]] = field(default_factory=list)

    def is_detached(self, t: float) -> bool:
        return any(s <= t < e for s, e in self.detached)


@dataclass
class BusResult:
    deliveries: list[Delivery]
    dropped: list[tuple[str, RvMessage]]  # (subscriber, msg)
    advisories: list[Advisory]


class RvBus:
    def __init__(self, network: str, subscribers: Iterable[Subscriber]):
        self.network = network
        self.subscribers = list(subscribers)

    def run(self, messages: list[RvMessage]) -> BusResult:
        msgs = sorted(messages)
        deliveries: list[Delivery] = []
        dropped: list[tuple[str, RvMessage]] = []
        advisories: list[Advisory] = []
        for sub in self.subscribers:
            d, x, a = self._run_one(sub, msgs)
            deliveries += d
            dropped += x
            advisories += a
        deliveries.sort(key=lambda d: (d.recv_t, d.subscriber))
        advisories.sort(key=lambda a: a.t)
        return BusResult(deliveries, dropped, advisories)

    def _run_one(self, sub: Subscriber, msgs: list[RvMessage]):
        out: list[Delivery] = []
        dropped: list[tuple[str, RvMessage]] = []
        adv: list[Advisory] = []
        pending: deque[float] = deque()  # 수락된 메시지의 콜백 시작 시각 (아직 시작 안 한 것 = 대기)
        busy_until = 0.0
        slow_warned_at = -1e18
        loss_window: list[RvMessage] = []
        loss_started = 0.0

        def flush_loss(now: float):
            nonlocal loss_window
            if loss_window:
                adv.append(Advisory(loss_started, sub.name, "_RV.ERROR.SYSTEM.DATALOSS.INBOUND.BCAST",
                                    f"lost={len(loss_window)} host={sub.name}"))
                loss_window = []

        for m in msgs:
            if m.subject not in sub.subjects or sub.is_detached(m.t):
                continue
            while pending and pending[0] <= m.t:
                pending.popleft()
            backlog = len(pending)
            if loss_window and m.t - loss_started > 10:
                flush_loss(m.t)
            if backlog >= sub.pending_limit:
                if not loss_window:
                    loss_started = m.t
                loss_window.append(m)
                dropped.append((sub.name, m))
                continue
            if backlog >= int(sub.pending_limit * 0.8) and m.t - slow_warned_at > 300:
                adv.append(Advisory(m.t, sub.name, "_RV.WARN.SYSTEM.CLIENT.SLOWCONSUMER",
                                    f"pending={backlog} limit={sub.pending_limit} subject={m.subject}"))
                slow_warned_at = m.t
            start = max(m.t + 0.005, busy_until)
            svc = sub.service_time(start, m)
            busy_until = start + svc
            pending.append(start)
            out.append(Delivery(m, sub.name, start, busy_until, backlog))
        flush_loss(0)
        return out, dropped, adv


def detect_gaps(deliveries: list[Delivery]) -> list[tuple[Delivery, int]]:
    """수신자·subject 별로 seq 불연속을 찾는다. (delivery, expected) 목록.
    RvResultListener 의 seq 검사(PRC-E-4030)와 같은 규칙: seq != lastSeq + 1"""
    last: dict[tuple[str, str], int] = {}
    gaps = []
    for d in sorted(deliveries, key=lambda d: d.recv_t):
        key = (d.subscriber, d.msg.subject)
        if key in last and d.msg.seq > last[key] + 1:
            gaps.append((d, last[key] + 1))
        if key not in last or d.msg.seq > last[key]:
            last[key] = d.msg.seq
    return gaps
