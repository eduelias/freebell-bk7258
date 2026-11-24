"""0.33.2 microSD breaker (src/sdcard.c): a flaky slot must not be touched again and again, and a crash with the card in
use must stop the automatic saves until someone looks."""
from __future__ import annotations

import time

from conftest import port_open, wait_until


def motion(sim, sink) -> dict:
    """One accepted motion edge (PIR warm-up and cooldown wait inside), returns its report."""
    mark = sink.mark()
    assert wait_until(lambda: sim.cmd("motion test").startswith("ok\n[motion] simulated edge accepted"), 20, step=0.3), \
        "motion test never accepted"
    return sink.wait_for("motion", 8, since=mark)


def prime(sim) -> None:
    """A camera with frames and a card that takes them, so a save works until a test breaks it."""
    sim.cmd("cam open")
    assert wait_until(lambda: sim.cmd("sd save prime").startswith("ok\n[sd] saved "), 8), "no frame to save"


def status(sim) -> str:
    return sim.cmd("sd status")


def test_two_failed_saves_open_the_breaker(fast_sim, sink):
    sim = fast_sim
    sim.cmd("pir cooldown 500")
    prime(sim)
    assert motion(sim, sink)["sd"] == "ok"
    assert sim.ctl_cmd("sim sd fail").startswith("ok")
    motion(sim, sink)
    assert wait_until(lambda: "BREAKER closed" in status(sim) and "1 of 2" in status(sim), 3)
    motion(sim, sink)
    assert wait_until(lambda: "BREAKER OPEN: 2 saves gave up in a row" in status(sim), 3)
    assert motion(sim, sink)["sd"] == "tripped"                       # the report says so
    saved = sim.cmd("sd status").split("saved ")[1].split(" ")[0]
    motion(sim, sink)
    assert sim.cmd("sd status").split("saved ")[1].split(" ")[0] == saved      # nothing touched the card
    assert "drop" in status(sim)


def test_reset_and_manual_success_close_it(fast_sim, sink):
    sim = fast_sim
    sim.cmd("pir cooldown 500")
    prime(sim)
    sim.ctl_cmd("sim sd fail")
    motion(sim, sink)
    motion(sim, sink)
    assert wait_until(lambda: "BREAKER OPEN" in status(sim), 3)
    assert "breaker closed" in sim.cmd("sd reset")
    assert "BREAKER" not in status(sim)
    assert "breaker was closed already" in sim.cmd("sd reset")
    # open it again, then let a manual save that works close it
    motion(sim, sink)
    motion(sim, sink)
    assert wait_until(lambda: "BREAKER OPEN" in status(sim), 3)
    sim.ctl_cmd("sim sd ok")
    assert sim.cmd("sd save probe").startswith("ok\n[sd] saved ")
    assert "BREAKER" not in status(sim)


def test_a_success_clears_the_count(fast_sim, sink):
    sim = fast_sim
    sim.cmd("pir cooldown 500")
    prime(sim)
    sim.ctl_cmd("sim sd fail")
    motion(sim, sink)
    assert wait_until(lambda: "1 of 2" in status(sim), 3)
    sim.ctl_cmd("sim sd ok")
    assert motion(sim, sink)["sd"] in ("fail", "ok")
    assert wait_until(lambda: "BREAKER" not in status(sim), 3)           # one good save and the count is gone


def test_breaker_survives_a_reboot_and_an_empty_slot_rearms_it(fast_sim, sink):
    sim = fast_sim
    sim.cmd("pir cooldown 500")
    prime(sim)
    sim.ctl_cmd("sim sd fail")
    motion(sim, sink)
    motion(sim, sink)
    assert wait_until(lambda: "BREAKER OPEN" in status(sim), 3)
    mark = sink.mark()
    sim.cmd("reboot")
    assert sink.wait_for("boot", 10, since=mark)["sd"] == "tripped"      # KV: every wake is a fresh boot
    sim.ctl_cmd("sim card out")
    mark = sink.mark()
    sim.cmd("reboot")
    assert sink.wait_for("boot", 10, since=mark)["sd"] == "nocard"
    assert "BREAKER" not in status(sim)                                  # the slot was empty at boot
    assert sim.ctl_cmd("sim card in").startswith("ok")


def test_card_out_and_in_closes_it(fast_sim, sink):
    sim = fast_sim
    sim.cmd("pir cooldown 500")
    prime(sim)
    sim.ctl_cmd("sim sd fail")
    motion(sim, sink)
    motion(sim, sink)
    assert wait_until(lambda: "BREAKER OPEN" in status(sim), 3)
    sim.ctl_cmd("sim card out")
    assert "BREAKER OPEN" in status(sim)                                 # out alone does not
    sim.ctl_cmd("sim card in")
    assert "BREAKER" not in status(sim)


def crash_and_wait(sim, sink, expect: str) -> dict:
    mark = sink.mark()
    assert sim.cmd("crash assert").startswith("ok\n[crash] BK_ASSERT test")
    assert wait_until(lambda: not port_open(sim.tcp), 5)
    return sink.wait_for(expect, 10, since=mark)


def test_a_crash_with_the_card_in_use_opens_the_breaker(fast_sim, sink):
    sim = fast_sim
    assert sim.cmd("sd mount").startswith("ok\n[sd] mounted")
    ev = crash_and_wait(sim, sink, "crash")
    assert ev["c_sd"] == 1                                              # the record says the card was in use
    assert wait_until(lambda: "BREAKER OPEN: crash #1 while the card was in use" in status(sim), 5)
    assert "[crash] NEW #1" in sim.get("/log?t=t3st-token")[2].decode(errors="replace")
    assert "breaker closed" in sim.cmd("sd reset")


def test_a_crash_without_the_card_leaves_it_alone(fast_sim, sink):
    sim = fast_sim
    sim.cmd("sd umount")
    ev = crash_and_wait(sim, sink, "crash")
    assert ev["c_sd"] == 0
    time.sleep(0.5)
    assert "BREAKER" not in status(sim)
