"""0.28.1 boot-loop protection (src/rescue.c): crash resets are counted, three in a row start rescue mode."""
from __future__ import annotations

from conftest import port_open, wait_until


def crash_and_wait(sim, sink, expect: str) -> dict:
    mark = sink.mark()
    assert sim.cmd("rescue crash").startswith("ok\n[rescue] crash test")
    assert wait_until(lambda: not port_open(sim.tcp), 5), "no reset after the crash test"
    return sink.wait_for(expect, 10, since=mark)


def test_three_crashes_start_rescue_mode(fast_sim, sink):
    sim = fast_sim
    assert "normal" in sim.cmd("rescue")
    crash_and_wait(sim, sink, "boot")
    boot = crash_and_wait(sim, sink, "boot")
    assert boot["fw"]
    assert "2 crash reset(s) in a row" in sim.cmd("rescue")
    rescue = crash_and_wait(sim, sink, "rescue")
    assert rescue["crashes"] == 3 and rescue["reset_reason"] == 0xE and rescue["forced"] == 0
    st = sim.cmd("rescue")
    assert "RESCUE MODE" in st and "3 crash reset(s)" in st
    assert "not available in rescue mode" in sim.cmd("cam stat")
    assert sim.cmd("hook show").startswith("ok\n[hook]")          # on the rescue list
    assert "crash count cleared" in sim.cmd("rescue off")
    mark = sink.mark()
    sim.cmd("reboot")
    assert sink.wait_for("boot", 10, since=mark)                   # a normal start again
    assert "normal" in sim.cmd("rescue") and "0 crash reset(s)" in sim.cmd("rescue")


def test_forced_rescue_survives_a_failed_ota(fast_sim, sink):
    sim = fast_sim
    assert "next boot starts in rescue mode" in sim.cmd("rescue on")
    mark = sink.mark()
    sim.cmd("reboot")
    assert sink.wait_for("rescue", 10, since=mark)["forced"] == 1
    assert "forced on" in sim.cmd("rescue")
    sim.cmd("ota http://127.0.0.1:9/none.rbl")                     # 0.33: a failed download installs nothing, so
    assert wait_until(lambda: "forced on" in sim.cmd("rescue"), 5)  # the forced flag (and the count) stand again


def test_rescue_mode_sleeps_on_battery_and_reports_again(fast_sim, sink):
    """0.33: rescue mode had no sleep at all. Now 30 idle minutes, then asleep until the button, USB or the
    keepalive, and the wake starts in rescue mode again with a new report. A failed OTA changes none of it."""
    sim = fast_sim
    sim.cmd("rescue on")
    mark = sink.mark()
    sim.cmd("reboot")
    assert sink.wait_for("rescue", 10, since=mark)["forced"] == 1
    assert sim.cmd("ota http://127.0.0.1:9/nothing.rbl") == "ok"      # refused connection: nothing installed
    assert wait_until(lambda: "forced on" in sim.cmd("rescue"), 5), "a failed OTA ended the forced rescue"
    assert sim.ctl_cmd("sim usb off").startswith("ok")
    assert sim.ctl_cmd("sim time 600").startswith("ok")               # 30 min = 3 s
    assert wait_until(lambda: sim.ctl_cmd("sim status").startswith("ok\n[sim] asleep "), 8), "rescue mode never slept"
    mark = sink.mark()
    assert sim.ctl_cmd("sim press").startswith("ok\n[sim] button pressed while asleep")
    assert sink.wait_for("rescue", 10, since=mark)["forced"] == 1


def test_rescue_on_then_off_in_one_boot_leaves_no_forced_flag(fast_sim, sink):
    """0.33.3: rescue_clear() cleared the KV flag only when this boot was forced, so the next boot was rescue."""
    sim = fast_sim
    sim.cmd("rescue on")
    assert "crash count cleared" in sim.cmd("rescue off")
    assert sim.state_json()["kv"]["db_rescue"] == "0"
    mark = sink.mark()
    sim.cmd("reboot")
    assert sink.wait_for("boot", 10, since=mark)
    assert "normal" in sim.cmd("rescue")


def test_rescue_on_survives_a_failed_ota_in_the_same_boot(fast_sim):
    """0.33.3: a `rescue on` typed before a failed OTA still holds (rescue_unclear() restores the KV flag)."""
    sim = fast_sim
    sim.cmd("rescue on")
    assert sim.cmd("ota http://127.0.0.1:9/nothing.rbl") == "ok"
    assert wait_until(lambda: sim.state_json()["kv"].get("db_rescue") == "1", 5), "failed OTA dropped `rescue on`"
