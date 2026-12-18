"""Tests for the in-process link and the real ZeroMQ link."""

import pytest

from talaria_sar.pipeline import wire
from talaria_sar.pipeline.transport import Endpoint, make_queue_pair


def test_queue_pair_carries_messages_both_ways():
    drone, ground = make_queue_pair()
    assert isinstance(drone, Endpoint)
    assert ground.recv() is None  # nothing sent yet
    drone.send(b"up 1")
    drone.send(b"up 2")
    ground.send(b"down")
    assert ground.recv() == b"up 1"  # first in, first out
    assert ground.recv() == b"up 2"
    assert ground.recv() is None
    assert drone.recv() == b"down"
    assert drone.backlog_s() == 0.0
    drone.close()  # must not raise


def test_zmq_carries_messages_both_ways(fx):
    pytest.importorskip("zmq")
    from talaria_sar.pipeline.transport import ZmqEndpoint

    ground = ZmqEndpoint("tcp://127.0.0.1:*", bind=True)  # * = any free port
    drone = ZmqEndpoint(ground.address, bind=False)
    try:
        assert ground.address.startswith("tcp://127.0.0.1:")
        assert ground.recv() is None

        candidate = fx.candidates[0]
        drone.send(wire.encode(candidate))
        received = ground.recv(timeout_s=5.0)
        assert received is not None
        assert wire.decode(received) == candidate  # arrives whole and unchanged

        verdict = fx.verdicts[0]
        ground.send(wire.encode(verdict))
        assert wire.decode(drone.recv(timeout_s=5.0)) == verdict
    finally:
        drone.close()
        ground.close()
        drone.close()  # closing twice is allowed


def test_zmq_send_with_nobody_listening_does_not_block():
    pytest.importorskip("zmq")
    from talaria_sar.pipeline.transport import ZmqEndpoint

    lonely = ZmqEndpoint("tcp://127.0.0.1:*", bind=True)
    try:
        lonely.send(b"anyone there?")  # returns at once instead of hanging
        assert lonely.dropped == 1
    finally:
        lonely.close()
