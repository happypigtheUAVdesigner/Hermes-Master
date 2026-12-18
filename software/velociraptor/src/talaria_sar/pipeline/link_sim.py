"""Link simulator: make a perfect connection behave like a weak radio.

Wrap any ``Endpoint`` in a ``SimulatedEndpoint`` and everything SENT through it
is slowed, delayed and sometimes lost, according to a ``LinkConfig``:

    bandwidth   The radio carries only so many bits per second. A message
                takes (its size / bandwidth) seconds to transmit, and messages
                queue up behind each other.
    latency     Extra fixed delay on top (processing, relays, distance).
    jitter      Random variation of that delay.
    loss        Each radio packet has this chance of being lost. A message
                bigger than one packet is cut into several, and it only
                arrives if EVERY piece does. So big messages are fragile:
                15 packets at 10 % loss arrive whole only 0.9^15 = 21 % of
                the time.

Each wrapper shapes one direction. To weaken both directions, wrap both ends:
the drone's end shapes the uplink (candidates), the ground's end the downlink
(verdicts).

UNITS. ``bandwidth_kbps`` is kiloBITS per second, the unit radio datasheets
use. 8 bits = 1 byte, so 64 kbps carries 8 kB (kilobytes) per second.

WHAT IS NOT MODELLED (so do not over-trust the numbers):
* Per-packet headers and checksums (real links add a few percent).
* Half-duplex radios, which cannot send and receive at once.
* Loss that comes in bursts (real fades lose many packets in a row), and loss
  that grows with range. Here every packet has the same independent chance.
* Messages arriving out of order.
"""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field

import numpy as np

from talaria_sar.pipeline.clock import Clock
from talaria_sar.pipeline.transport import Endpoint


@dataclass
class LinkConfig:
    """How bad the link is. The defaults are a perfect link (changes nothing)."""

    #: Kilobits per second the radio can carry. None = unlimited.
    bandwidth_kbps: float | None = None
    #: Fixed one-way delay, milliseconds.
    latency_ms: float = 0.0
    #: Random extra delay, milliseconds (1-sigma; never makes the delay negative).
    jitter_ms: float = 0.0
    #: Chance that one radio packet is lost, from 0 (never) to 1 (always).
    loss_rate: float = 0.0
    #: Largest radio packet, bytes. ASSUMPTION: 250 is typical of small
    #: telemetry radios carrying MAVLink. Wi-Fi and 4G use about 1400.
    packet_bytes: int = 250
    #: How many times the radio re-sends a lost PACKET before giving up on the
    #: whole message. 0 = never (a plain broadcast radio). Each retry costs
    #: airtime. This is the radio's own retry, separate from the onboard agent
    #: re-sending a whole candidate.
    packet_retries: int = 0

    def __post_init__(self) -> None:
        if self.bandwidth_kbps is not None and self.bandwidth_kbps <= 0:
            raise ValueError("bandwidth_kbps must be positive (or None for unlimited)")
        if not 0.0 <= self.loss_rate <= 1.0:
            raise ValueError("loss_rate must be between 0 and 1")
        if self.packet_bytes <= 0:
            raise ValueError("packet_bytes must be positive")
        if min(self.latency_ms, self.jitter_ms, self.packet_retries) < 0:
            raise ValueError("latency_ms, jitter_ms and packet_retries cannot be negative")

    @property
    def bytes_per_second(self) -> float:
        """Capacity in bytes per second (infinity if unlimited)."""
        return math.inf if self.bandwidth_kbps is None else self.bandwidth_kbps * 1000.0 / 8.0


@dataclass(frozen=True)
class Delivery:
    """What happened to one message handed to the link."""

    delivered: bool
    size_bytes: int
    sent_s: float  # when it was handed over
    done_s: float  # when its last byte left the radio
    arrival_s: float | None  # when it reaches the other end (None if lost)
    packets: int
    airtime_bytes: int  # bytes actually transmitted, including packet retries


@dataclass
class LinkStats:
    """Running totals for one direction of a link."""

    messages: int = 0
    delivered: int = 0
    lost: int = 0
    bytes_offered: int = 0  # size of every message handed over
    bytes_delivered: int = 0
    airtime_bytes: int = 0  # bytes transmitted, including retries and lost messages
    delays_s: list[float] = field(default_factory=list)  # hand-over to arrival, delivered only

    @property
    def loss_fraction(self) -> float:
        return self.lost / self.messages if self.messages else 0.0

    @property
    def mean_delay_s(self) -> float:
        return float(np.mean(self.delays_s)) if self.delays_s else 0.0

    @property
    def max_delay_s(self) -> float:
        return float(np.max(self.delays_s)) if self.delays_s else 0.0


class LinkModel:
    """The maths of the weak link. Knows nothing about sockets or real time.

    Hand it a message size and the current time; it says whether the message
    survives and when it arrives. The same seed gives the same answers.
    """

    def __init__(self, config: LinkConfig | None = None, seed: int = 0) -> None:
        self.config = config or LinkConfig()
        self.stats = LinkStats()
        self._rng = np.random.default_rng(seed)
        self._busy_until_s = 0.0  # when the radio finishes what it already has

    def backlog_s(self, now_s: float) -> float:
        """Seconds until the radio has finished everything already submitted."""
        return max(0.0, self._busy_until_s - now_s)

    def submit(self, size_bytes: int, now_s: float) -> Delivery:
        """Send one message of ``size_bytes`` at time ``now_s``."""
        cfg = self.config
        packets = max(1, math.ceil(size_bytes / cfg.packet_bytes))

        # Loss: try each packet, with the radio's own retries.
        delivered = True
        transmissions = 0  # packets put on air, counting retries
        for _ in range(packets):
            for _attempt in range(1 + cfg.packet_retries):
                transmissions += 1
                got_through = self._rng.random() >= cfg.loss_rate
                if got_through:
                    break
            if not got_through:
                delivered = False  # one piece missing = whole message useless
                # A simple radio does not know that: it still sends the rest.
        airtime_bytes = round(size_bytes * transmissions / packets)

        # Bandwidth: the message waits for the radio, then takes time to send.
        start_s = max(now_s, self._busy_until_s)
        done_s = start_s + airtime_bytes / cfg.bytes_per_second
        self._busy_until_s = done_s

        # Latency and jitter.
        delay_s = cfg.latency_ms / 1000.0
        if cfg.jitter_ms > 0:
            delay_s = max(0.0, delay_s + self._rng.normal(0.0, cfg.jitter_ms / 1000.0))
        arrival_s = done_s + delay_s if delivered else None

        stats = self.stats
        stats.messages += 1
        stats.bytes_offered += size_bytes
        stats.airtime_bytes += airtime_bytes
        if delivered:
            stats.delivered += 1
            stats.bytes_delivered += size_bytes
            stats.delays_s.append(arrival_s - now_s)
        else:
            stats.lost += 1
        return Delivery(delivered, size_bytes, now_s, done_s, arrival_s, packets, airtime_bytes)


class SimulatedEndpoint(Endpoint):
    """An ``Endpoint`` whose outgoing messages go through a ``LinkModel``.

    ``send`` decides the message's fate at once. Survivors are held back until
    their arrival time, then passed to the real endpoint underneath. Messages
    are released whenever ``recv`` (or ``pump``) is called, so whoever owns
    this endpoint must keep calling one of them, as the agent and server
    loops do.
    """

    def __init__(
        self, inner: Endpoint, config: LinkConfig | None, clock: Clock, seed: int = 0
    ) -> None:
        self.inner = inner
        self.clock = clock
        self.model = LinkModel(config, seed)
        # Messages "in the air": a heap ordered by arrival time. The counter
        # breaks ties so two messages with equal times keep their order.
        self._in_flight: list[tuple[float, int, bytes]] = []
        self._counter = 0

    @property
    def stats(self) -> LinkStats:
        return self.model.stats

    def send(self, data: bytes) -> None:
        delivery = self.model.submit(len(data), self.clock.now_s())
        if delivery.delivered:
            heapq.heappush(self._in_flight, (delivery.arrival_s, self._counter, bytes(data)))
            self._counter += 1
        self.pump()

    def pump(self) -> None:
        """Pass on every held message whose arrival time has come."""
        now = self.clock.now_s()
        while self._in_flight and self._in_flight[0][0] <= now:
            _arrival, _n, data = heapq.heappop(self._in_flight)
            self.inner.send(data)

    def recv(self, timeout_s: float = 0.0) -> bytes | None:
        self.pump()
        return self.inner.recv(timeout_s)

    def backlog_s(self) -> float:
        return self.model.backlog_s(self.clock.now_s())

    @property
    def in_flight(self) -> int:
        """Messages sent but not yet arrived."""
        return len(self._in_flight)

    def close(self) -> None:
        self.inner.close()
