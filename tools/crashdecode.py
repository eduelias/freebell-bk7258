"""Turn the doorbell's crash record into function names (firmware 0.33.1+), no serial cable needed.

  python3 tools/crashdecode.py --live                     # `crash dump` over the LAN, then GET /log, decode the newest record
  python3 tools/crashdecode.py --live --nm app.map.gz     # symbols of a specific build (a .map, .map.gz or .nm)
  python3 tools/crashdecode.py saved-log.txt              # a saved `log` / /log output (or "-" for stdin)
  python3 tools/crashdecode.py --pc 0200abcd --ra 0200abd0  # the addresses from the Home Assistant "crash" event

The record (flash, written by the SDK's crash hook, see src/crashlog.h) holds pc, ra, sp, 64 stack words and
the tail of the RAM log. Addresses are resolved with the linker map that scripts/build.sh keeps next to each image
($FW_DIR/doorbell-fw_<version>_app.map.gz; the version is the one in the record's "fw" field), which lists every
function with its size, static ones included; the older `app.nm` (global symbols only) is the fallback. A
word on the stack is shown only when it lands inside a function, so what is left is return addresses, some
of them stale (old frames that merely sit on the stack). Thumb addresses carry bit 0 set; it is ignored. For a BK_ASSERT the call site (ra) is the asserting function, the same one the
UART line "Assert at: <function>:<line>" would have named.
"""
import bisect
import glob
import os
import re
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dbcmd  # noqa: E402
import dbenv  # noqa: E402

NM_LINE = re.compile(r"^(?:.*?:)?([0-9a-f]{8}) ([TtWw]) (\S+)(?:\t(\S+))?")
MAP_HEAD = re.compile(r"^ ?\.(?:text|itcm_sec_code|iram_sec_code|flash_sec_code)\.(\S+)(?:\s+0x([0-9a-f]+)\s+0x([0-9a-f]+)\s+(\S+))?\s*$")
MAP_BODY = re.compile(r"^\s+0x([0-9a-f]+)\s+0x([0-9a-f]+)\s+(\S+)")


def load_nm(path):
    syms = []
    for line in open(path, errors="replace"):
        m = NM_LINE.match(line)
        if m:
            syms.append((int(m.group(1), 16), 0, m.group(3), (m.group(4) or "").replace("/avdk/", "")))
    syms.sort()
    return syms


def load_map(path):
    """(start, size, name, object) of every function input section of the linker map; size 0 = unknown."""
    import gzip
    opener = gzip.open if path.endswith(".gz") else open
    syms, pending = [], None
    with opener(path, "rt", errors="replace") as f:
        for line in f:
            m = MAP_HEAD.match(line.rstrip("\n"))
            if m:
                if m.group(2):
                    syms.append((int(m.group(2), 16), int(m.group(3), 16), m.group(1), m.group(4)))
                    pending = None
                else:
                    pending = m.group(1)
                continue
            if pending:
                b = MAP_BODY.match(line)
                if b and int(b.group(2), 16):
                    syms.append((int(b.group(1), 16), int(b.group(2), 16), pending, b.group(3)))
                pending = None
    syms.sort()
    return syms


def load_syms(path):
    return load_map(path) if (path.endswith(".map") or path.endswith(".map.gz")) else load_nm(path)


def resolve(syms, addrs, a):
    a &= ~1                                  # Thumb: bit 0 marks the instruction set, not the address
    i = bisect.bisect_right(addrs, a) - 1
    if i < 0:
        return None
    base, size, name, src = syms[i]
    if size and a >= base + size:            # past the end of that function: not code (or a gap)
        return None
    return "%s+0x%x%s" % (name, a - base, "  (%s)" % src if src else "")


def default_syms(version):
    fw_dir = os.path.expanduser(dbenv.get("FW_DIR") or "~/data/doorbell-bk7258/firmware")
    out = os.path.expanduser(dbenv.get("OUT") or "~/data/doorbell-bk7258/avdk-build") + "/doorbell/bk7258"
    cands = []
    if version:
        cands += [os.path.join(fw_dir, "doorbell-fw_%s_app.map.gz" % version), os.path.join(fw_dir, "doorbell-fw_%s_app.nm" % version)]
    cands += [out + "/app.map", out + "/app.nm"]
    return next((c for c in cands if os.path.exists(c)), None)


def parse_log(text):
    """The newest '[crash] ... #N' block of a log: dict with fw, reason, task, pc, ra, sp, stack words, log lines."""
    blocks = list(re.finditer(r"\[crash\] (?:NEW|DUMP) #(\d+) fw (\S+) reason 0x([0-9a-f]+) \(([^)]*)\) task \"([^\"]*)\" at (\d+) ms",
                              text))
    if not blocks:
        return None
    b = blocks[-1]
    rest = text[b.start():]
    rec = {"seq": int(b.group(1)), "fw": b.group(2), "reason": int(b.group(3), 16), "reason_name": b.group(4),
           "task": b.group(5), "ms": int(b.group(6))}
    m = re.search(r"\[crash\] pc 0x([0-9a-f]{8}) ra 0x([0-9a-f]{8}) sp 0x([0-9a-f]{8})", rest)
    if m:
        rec["pc"], rec["ra"], rec["sp"] = (int(x, 16) for x in m.groups())
    rec["stack"] = [int(w, 16) for line in re.findall(r"\[crash\] stack \+[0-9a-f]+:((?: [0-9a-f]{8})+)", rest) for w in line.split()]
    rec["log"] = re.findall(r"\[crash\] \| (.*)", rest)
    return rec


def live(host):
    print("crash dump ->", dbcmd.send("crash dump", host=host))
    url = "http://%s:8080/log?t=%s" % (dbcmd.resolve_host(host), dbcmd.token())
    return urllib.request.urlopen(url, timeout=15).read().decode(errors="replace")


def show(rec, nm):
    syms = load_syms(nm) if nm else []
    addrs = [x[0] for x in syms]

    def name(a):
        return resolve(syms, addrs, a) if syms else None

    print("crash #%s of fw %s: reset 0x%x (%s), task \"%s\", %.1f s after boot"
          % (rec.get("seq"), rec.get("fw"), rec["reason"], rec.get("reason_name", "?"), rec.get("task", "?"), rec.get("ms", 0) / 1000))
    for label in ("pc", "ra"):
        if label in rec and rec[label]:
            print("  %s 0x%08x  %s" % (label, rec[label], name(rec[label]) or "(not in the symbol file)"))
    if rec.get("stack"):
        shown = False
        for i, w in enumerate(rec["stack"]):
            n = name(w) if w >= 0x1000 else None
            if n:
                if not shown:
                    print("  return addresses found on the stack (nearest first; some are stale):")
                    shown = True
                print("    +%03x 0x%08x  %s" % (i * 4, w, n))
    if rec.get("log"):
        print("  RAM log before the crash (last %d lines):" % min(len(rec["log"]), 25))
        for l in rec["log"][-25:]:
            print("   |", l)


def main(argv):
    nm, host, live_mode, path, pc, ra = None, None, False, None, None, None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--nm":
            nm = argv[i + 1]; i += 2
        elif a == "--host":
            host = argv[i + 1]; i += 2
        elif a == "--live":
            live_mode = True; i += 1
        elif a == "--pc":
            pc = int(argv[i + 1], 16); i += 2
        elif a == "--ra":
            ra = int(argv[i + 1], 16); i += 2
        elif a in ("-h", "--help"):
            print(__doc__); return 0
        else:
            path = a; i += 1
    if pc is not None or ra is not None:
        rec = {"reason": 0xe, "stack": []}
        if pc is not None:
            rec["pc"] = pc
        if ra is not None:
            rec["ra"] = ra
    else:
        if live_mode:
            text = live(host)
        elif path:
            text = sys.stdin.read() if path == "-" else open(path, errors="replace").read()
        else:
            print(__doc__); return 2
        rec = parse_log(text)
        if not rec:
            print("no crash record in that log (`crash` says whether one is stored)"); return 1
    nm = nm or default_syms(rec.get("fw"))
    if not nm:
        print("no symbol file found: pass --nm FILE (app.map.gz or app.nm; scripts/build.sh keeps them per image)")
    show(rec, nm)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
