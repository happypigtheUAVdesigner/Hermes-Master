"""Tests for the weak-radio simulator. All on a virtual clock: nothing really waits."""

import numpy as np
import pytest

from talaria_sar.pipeline.clock import VirtualClock
from talaria_sar.pipeline.link_sim import LinkConfig, LinkModel, SimulatedEndpoint
from talaria_sar.pipeline.transport import make_queue_pair


def test_perfect_link_changes_nothing():
    delivery = LinkModel().submit(5000, now_s=3.0)
    assert delivery.delivered
    assert delivery.arrival_s == 3.0
    assert delivery.airtime_bytes == 5000


def test_bandwidth_sets_the_transmit_time():
    # 8 kbps = 1000 bytes per second, so 1000 bytes take exactly 1 second.
    model = LinkModel(LinkConfig(bandwidth_kbps=8.0))
    assert LinkConfig(bandwidth_kbps=8.0).bytes_per_second == 1000.0
    assert model.submit(1000, now_s=0.0).arrival_s == pytest.approx(1.0)


def test_messages_queue_behind_each_other():
    model = LinkModel(LinkConfig(bandwidth_kbps=8.0))
    first = model.submit(1000, now_s=0.0)
    second = model.submit(500, now_s=0.0)  # handed over at the same moment
    assert first.arrival_s == pytest.approx(1.0)
    assert second.arrival_s == pytest.approx(1.5)  # waits for the first
    assert model.backlog_s(now_s=0.0) == pytest.approx(1.5)
    assert model.backlog_s(now_s=10.0) == 0.0
    # Once the radio is idle again, a new message starts straight away.
    assert model.submit(1000, now_s=10.0).arrival_s == pytest.approx(11.0)


def test_latency_is_added_after_transmission():
    model = LinkModel(LinkConfig(bandwidth_kbps=8.0, latency_ms=250.0))
    delivery = model.submit(1000, now_s=0.0)
    assert delivery.done_s == pytest.approx(1.0)
    assert delivery.arrival_s == pytest.approx(1.25)


def test_jitter_varies_the_delay_but_never_goes_back_in_time():
    model = LinkModel(LinkConfig(latency_ms=10.0, jitter_ms=50.0), seed=1)
    delays = [model.submit(100, now_s=0.0).arrival_s for _ in range(500)]
    assert min(delays) >= 0.0
    assert len(set(delays)) > 100  # they really do vary


def test_total_loss_and_no_loss():
    lossy = LinkModel(LinkConfig(loss_rate=1.0))
    assert not lossy.submit(100, 0.0).delivered
    assert lossy.submit(100, 0.0).arrival_s is None
    clean = LinkModel(LinkConfig(loss_rate=0.0))
    assert all(clean.submit(100, 0.0).delivered for _ in range(200))


def test_big_messages_are_more_fragile_than_small_ones():
    """A message needs every one of its packets: 10 packets at 10 % loss = 0.9^10 = 35 %."""
    config = LinkConfig(loss_rate=0.1, packet_bytes=250)
    model = LinkModel(config, seed=7)
    n = 4000
    small = sum(model.submit(250, 0.0).delivered for _ in range(n)) / n  # 1 packet
    big = sum(model.submit(2500, 0.0).delivered for _ in range(n)) / n  # 10 packets
    assert small == pytest.approx(0.9, abs=0.03)
    assert big == pytest.approx(0.9**10, abs=0.03)
    assert model.submit(2500, 0.0).packets == 10
    assert model.submit(2501, 0.0).packets == 11


def test_packet_retries_rescue_messages_and_cost_airtime():
    plain = LinkModel(LinkConfig(loss_rate=0.2, packet_retries=0), seed=3)
    retrying = LinkModel(LinkConfig(loss_rate=0.2, packet_retries=3), seed=3)
    for _ in range(500):
        plain.submit(2500, 0.0)
        retrying.submit(2500, 0.0)
    assert retrying.stats.delivered > plain.stats.delivered
    assert retrying.stats.airtime_bytes > retrying.stats.bytes_offered  # retries used air


def test_same_seed_gives_the_same_run():
    def run(seed):
        model = LinkModel(LinkConfig(loss_rate=0.3, jitter_ms=20.0), seed=seed)
        return [model.submit(1000, float(i)).arrival_s for i in range(100)]

    assert run(5) == run(5)
    assert run(5) != run(6)


def test_stats_add_up():
    model = LinkModel(LinkConfig(loss_rate=0.5, latency_ms=100.0), seed=2)
    for i in range(200):
        model.submit(300, float(i))
    stats = model.stats
    assert stats.messages == 200
    assert stats.delivered + stats.lost == 200
    assert stats.bytes_offered == 200 * 300
    assert stats.bytes_delivered == stats.delivered * 300
    assert len(stats.delays_s) == stats.delivered
    assert stats.loss_fraction == stats.lost / 200
    assert stats.mean_delay_s == pytest.approx(0.1)
    assert np.isclose(stats.max_delay_s, 0.1)


@pytest.mark.parametrize(
    "bad",
    [
        {"bandwidth_kbps": 0.0},
        {"bandwidth_kbps": -5.0},
        {"loss_rate": 1.5},
        {"loss_rate": -0.1},
        {"packet_bytes": 0},
        {"latency_ms": -1.0},
    ],
)
def test_bad_settings_are_refused(bad):
    with pytest.raises(ValueError):
        LinkConfig(**bad)


def test_simulated_endpoint_holds_messages_until_they_arrive():
    clock = VirtualClock()
    near, far = make_queue_pair()
    link = SimulatedEndpoint(near, LinkConfig(bandwidth_kbps=8.0, latency_ms=500.0), clock)
    link.send(b"x" * 1000)  # 1 s to transmit + 0.5 s latency
    assert link.backlog_s() == pytest.approx(1.0)
    assert link.in_flight == 1
    assert far.recv() is None

    clock.advance(1.4)
    link.pump()
    assert far.recv() is None  # still 0.1 s away

    clock.advance(0.2)
    link.pump()
    assert far.recv() == b"x" * 1000
    assert link.in_flight == 0
    assert link.backlog_s() == 0.0


def test_simulated_endpoint_only_shapes_what_it_sends():
    clock = VirtualClock()
    near, far = make_queue_pair()
    link = SimulatedEndpoint(near, LinkConfig(loss_rate=1.0), clock)
    link.send(b"lost")
    clock.advance(10.0)
    assert far.recv() is None and link.stats.lost == 1
    # The other direction is untouched by this wrapper.
    far.send(b"reply")
    assert link.recv() == b"reply"


def test_simulated_endpoint_keeps_order_on_a_steady_link():
    clock = VirtualClock()
    near, far = make_queue_pair()
    link = SimulatedEndpoint(near, LinkConfig(bandwidth_kbps=80.0, latency_ms=50.0), clock)
    for i in range(5):
        link.send(bytes([i]) * 100)
    clock.advance(5.0)
    link.pump()
    assert [far.recv()[0] for _ in range(5)] == [0, 1, 2, 3, 4]


def test_virtual_clock_cannot_go_backwards():
    clock = VirtualClock()
    clock.advance(2.5)
    assert clock.now_s() == 2.5
    assert clock.utc_now().tzinfo is not None
    with pytest.raises(ValueError):
        clock.advance(-1.0)
