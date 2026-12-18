"""Transport: moving bytes between the drone process and the ground process.

Everything in the pipeline talks to an ``Endpoint``: one end of a two-way link.
You ``send(bytes)`` into it and ``recv()`` bytes out of it. The pipeline never
knows what is underneath, so the same agent and server code runs over:

* ``make_queue_pair()``  two endpoints joined inside one program. No network.
                         Used by tests and by the fast simulated demo.
* ``ZmqEndpoint``        a real ZeroMQ socket (TCP). Used when the drone and
                         ground run as two programs, on one laptop or two.

To test a weak radio, wrap either kind in ``link_sim.SimulatedEndpoint``.

WHY ZEROMQ: it gives message-based sockets (you get back exactly the chunks you
sent, never half a message), reconnects by itself, and needs no server program.
NOTE: ZeroMQ over TCP is RELIABLE: it never loses or reorders messages. A real
radio is not. That is why the link simulator exists, and why the onboard agent
resends candidates that get no answer.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import deque


class Endpoint(ABC):
    """One end of a two-way message link."""

    @abstractmethod
    def send(self, data: bytes) -> None:
        """Queue one message for the other end. Never waits."""

    @abstractmethod
    def recv(self, timeout_s: float = 0.0) -> bytes | None:
        """Return the next waiting message, or None if there is none.

        ``timeout_s`` is how long to wait for one. 0 = do not wait at all.
        """

    def backlog_s(self) -> float:
        """Seconds until everything already handed to ``send`` has left the radio.

        0 means the link is free right now. The onboard agent uses this to hold
        candidates in its own queue (where it can re-order them by score) instead
        of piling them into a slow radio. A real radio reports the same idea as
        "transmit buffer free" (MAVLink ``RADIO_STATUS.txbuf``).
        """
        return 0.0

    def close(self) -> None:  # noqa: B027 - optional hook, nothing to do by default
        """Release sockets. Safe to call twice."""


# ---------------------------------------------------------------------------
# In-process link (no network)
# ---------------------------------------------------------------------------


class QueueEndpoint(Endpoint):
    """One end of an in-memory link. Make a joined pair with ``make_queue_pair``."""

    def __init__(self, inbox: deque[bytes], outbox: deque[bytes]) -> None:
        self._inbox = inbox
        self._outbox = outbox

    def send(self, data: bytes) -> None:
        self._outbox.append(bytes(data))

    def recv(self, timeout_s: float = 0.0) -> bytes | None:
        # No waiting here: with a virtual clock there is nothing to wait for.
        return self._inbox.popleft() if self._inbox else None


def make_queue_pair() -> tuple[QueueEndpoint, QueueEndpoint]:
    """Two endpoints joined back to back: what one sends, the other receives."""
    a_to_b: deque[bytes] = deque()
    b_to_a: deque[bytes] = deque()
    return QueueEndpoint(inbox=b_to_a, outbox=a_to_b), QueueEndpoint(inbox=a_to_b, outbox=b_to_a)


# ---------------------------------------------------------------------------
# ZeroMQ link (real sockets)
# ---------------------------------------------------------------------------


class ZmqEndpoint(Endpoint):
    """One end of a ZeroMQ link.

    One side "binds" (opens a port and waits: the ground station) and the other
    "connects" to it (the drone). After that both can send and receive.

        ground = ZmqEndpoint("tcp://127.0.0.1:5555", bind=True)
        drone = ZmqEndpoint("tcp://127.0.0.1:5555", bind=False)

    Use ``tcp://127.0.0.1:*`` when binding to let the system pick a free port;
    the real address is then in ``.address``.

    The socket type is DEALER on both ends: ZeroMQ's plain two-way socket with
    no enforced "ask then answer" rhythm, which suits candidates going up and
    verdicts coming down whenever they are ready.

    A ZeroMQ socket must only be used from the thread that created it.
    """

    def __init__(self, address: str, bind: bool) -> None:
        try:
            import zmq  # imported here so the rest of the pipeline runs without it
        except ImportError as exc:
            raise ImportError(
                "ZmqEndpoint needs pyzmq. Install the Phase 2 extras with:\n"
                "    uv pip install -r requirements/phase-2.txt"
            ) from exc

        self._zmq = zmq
        self._socket = zmq.Context.instance().socket(zmq.DEALER)
        # LINGER 0 = when closed, throw away unsent messages instead of hanging.
        self._socket.setsockopt(zmq.LINGER, 0)
        if bind:
            self._socket.bind(address)
        else:
            self._socket.connect(address)
        # The address actually in use (differs from the argument if it had "*").
        self.address: str = self._socket.getsockopt_string(zmq.LAST_ENDPOINT)
        self.dropped = 0  # messages thrown away because nobody was connected
        self._closed = False

    def send(self, data: bytes) -> None:
        try:
            self._socket.send(data, self._zmq.NOBLOCK)
        except self._zmq.Again:
            # No peer connected yet (or its queue is full). Drop, like a radio
            # transmitting with nobody listening.
            self.dropped += 1

    def recv(self, timeout_s: float = 0.0) -> bytes | None:
        if self._socket.poll(int(timeout_s * 1000)):
            return self._socket.recv()
        return None

    def close(self) -> None:
        if not self._closed:
            self._socket.close()
            self._closed = True
