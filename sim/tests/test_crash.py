"""0.33.1 crash recorder (src/crashlog.c, SDK patch 0014): a crash is kept in flash, shown in the RAM log after
the reboot, sent to Home Assistant once, and decoded on the Mac by tools/crashdecode.py without a cable."""
from __future__ import annotations

import subprocess
import sys

from conftest import REPO, port_open, wait_until


def crash_and_wait(sim, sink, expect: str) -> dict:
    mark = sink.mark()
    assert sim.cmd("crash assert").startswith("ok\n[crash] BK_ASSERT test")
    assert wait_until(lambda: not port_open(sim.tcp), 5), "no reset after the assert"
    return sink.wait_for(expect, 10, since=mark)


def test_no_record_on_a_fresh_device(fast_sim):
    assert "no record" in fast_sim.cmd("crash")


def test_assert_is_recorded_logged_and_reported_once(fast_sim, sink):
    sim = fast_sim
    mark = sink.mark()
    assert sim.cmd("crash assert").startswith("ok\n[crash] BK_ASSERT test")
    assert wait_until(lambda: not port_open(sim.tcp), 5)
    ev = sink.wait_for("crash", 15, since=mark)                 # the event follows the boot report of the next boot
    assert ev["c_reason"] == 0xE and ev["c_seq"] == 1 and ev["c_task"] == "sim"
    assert len(ev["c_pc"]) == 8 and len(ev["c_ra"]) == 8 and ev["c_fw"] == ev["fw"]
    assert wait_until(lambda: "| reported |" in sim.cmd("crash"), 3)   # marked after the POST returned
    st = sim.cmd("crash")
    assert "#1" in st and "reason 0xe (crash)" in st
    status, _, body = sim.get("/log?t=t3st-token")                 # the whole ring
    assert status == 200 and b"[crash] NEW #1 fw " in body and b"[crash] stack +000:" in body   # printed at boot
    # a second boot does not send it again
    mark = sink.mark()
    sim.cmd("reboot")
    sink.wait_for("boot", 10, since=mark)
    assert not [e for e in sink.events[mark:] if e["event"] == "crash"]


def test_dump_and_clear(fast_sim, sink):
    sim = fast_sim
    crash_and_wait(sim, sink, "crash")
    assert "written to the log" in sim.cmd("crash dump")
    status, _, body = sim.get("/log?t=t3st-token")
    assert status == 200 and b"[crash] DUMP #1 fw " in body and b"[crash] stack +000:" in body
    assert "both record sectors erased" in sim.cmd("crash clear")
    assert "no record" in sim.cmd("crash")
    assert "no record" in sim.cmd("crash dump")


def test_newer_record_wins_and_counts_up(fast_sim, sink):
    sim = fast_sim
    crash_and_wait(sim, sink, "crash")
    ev = crash_and_wait(sim, sink, "crash")
    assert ev["c_seq"] == 2


def test_rescue_mode_reports_the_crash_too(fast_sim, sink):
    """Three asserts in a row start rescue mode (rescue.c); its report is followed by the crash event."""
    sim = fast_sim
    crash_and_wait(sim, sink, "boot")
    crash_and_wait(sim, sink, "boot")
    mark = sink.mark()
    assert sim.cmd("crash assert").startswith("ok")
    assert wait_until(lambda: not port_open(sim.tcp), 5)
    assert sink.wait_for("rescue", 10, since=mark)["crashes"] == 3
    assert sink.wait_for("crash", 10, since=mark, c_seq=3)["c_reason"] == 0xE
    assert "#3" in sim.cmd("crash")                            # `crash` and `log` are on the rescue list
    assert "not available in rescue mode" in sim.cmd("cam stat")


def test_crashdecode_reads_a_saved_log(fast_sim, sink, tmp_path):
    sim = fast_sim
    crash_and_wait(sim, sink, "crash")
    sim.cmd("crash dump")
    status, _, body = sim.get("/log?t=t3st-token")
    assert status == 200
    text = body.decode(errors="replace")
    (tmp_path / "log.txt").write_text(text)
    nm = tmp_path / "app.nm"
    nm.write_text("/avdk/build/app.elf:02012a00 T assert_target\t/avdk/projects/doorbell/shared/net.c:300\n"
                  "/avdk/build/app.elf:02034500 T caller\t/avdk/projects/doorbell/shared/cmd.c:10\n")
    out = subprocess.run([sys.executable, str(REPO / "tools" / "crashdecode.py"), "--nm", str(nm), str(tmp_path / "log.txt")],
                         capture_output=True, text=True, timeout=20)
    assert out.returncode == 0, out.stderr
    assert "assert_target+0x80" in out.stdout and "caller+0x60" in out.stdout
