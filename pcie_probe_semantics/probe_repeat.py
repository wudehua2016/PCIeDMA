#!/usr/bin/env python3
"""Board-side repeated-read probe for one hot and one cold address.

Protocol:
  1. open /dev/zc_dma_mem_0;
  2. write the ready file so the host knows the device is open;
  3. wait for the trigger file (written after the holder reports DONE);
  4. read H `hot_reads` times (H is kept hot by the holder);
  5. read C `cold_reads` times (C is never touched by the holder);
  6. print one long-format CSV row per read.

Every read must return exactly 8 bytes.  A failed read aborts non-zero; no
stale RTT is ever reported as a hit.

This file must stay Python 3.6 compatible (the board runs 3.6.9).
"""
import argparse
import array
import fcntl
import os
import sys
import time

DEV = "/dev/zc_dma_mem_0"
IOCTL_RTT = 0x8004CC03


class ProbeError(Exception):
    pass


def write_atomic(path, text):
    tmp = path + ".tmp.%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def wait_file(path, timeout, what):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if os.path.exists(path):
            return
        time.sleep(0.0002)
    raise ProbeError("timeout waiting for %s: %s" % (what, path))


def read_once(fd, pa):
    buf = array.array("I", [0])
    os.lseek(fd, pa, os.SEEK_SET)
    data = os.read(fd, 8)
    if len(data) != 8:
        raise ProbeError("short DMA read for pa=0x%x: got %d bytes" %
                         (pa, len(data)))
    fcntl.ioctl(fd, IOCTL_RTT, buf, True)
    return int(buf[0])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--hot-pa", required=True, help="hex physical address of H")
    ap.add_argument("--cold-pa", required=True, help="hex physical address of C")
    ap.add_argument("--hot-reads", type=int, default=2)
    ap.add_argument("--cold-reads", type=int, default=10)
    ap.add_argument("--trigger", required=True)
    ap.add_argument("--ready", required=True)
    ap.add_argument("--timeout", type=float, default=120.0)
    args = ap.parse_args(argv)

    if args.hot_reads < 1 or args.cold_reads < 1:
        raise SystemExit("reads must be >= 1")
    hot_pa = int(args.hot_pa, 16)
    cold_pa = int(args.cold_pa, 16)

    fd = os.open(DEV, os.O_RDWR)
    try:
        write_atomic(args.ready,
                     "READY pid=%d mono=%.6f hot_pa=0x%x cold_pa=0x%x\n" %
                     (os.getpid(), time.monotonic(), hot_pa, cold_pa))
        wait_file(args.trigger, args.timeout, "measurement trigger")
        t0 = time.time()
        out = ["# META schema=pcie_probe_semantics/repeat/v1",
               "# META pid=%d" % os.getpid(),
               "# META hot_reads=%d cold_reads=%d" % (args.hot_reads,
                                                      args.cold_reads),
               "# META trigger_seen_epoch=%.6f" % t0,
               "seq,label,pa,rtt"]
        seq = 0
        for _ in range(args.hot_reads):
            rtt = read_once(fd, hot_pa)
            out.append("%d,H,0x%x,%d" % (seq, hot_pa, rtt))
            seq += 1
        first_cold_epoch = None
        for _ in range(args.cold_reads):
            if first_cold_epoch is None:
                first_cold_epoch = time.time()
            rtt = read_once(fd, cold_pa)
            out.append("%d,C,0x%x,%d" % (seq, cold_pa, rtt))
            seq += 1
        out.append("# META first_cold_epoch=%.6f" %
                   (first_cold_epoch or 0.0))
        out.append("# META first_cold_after_trigger_ms=%.3f" %
                   ((first_cold_epoch - t0) * 1000.0 if first_cold_epoch else -1))
        out.append("# PROBE_DONE reads=%d" % seq)
        sys.stdout.write("\n".join(out) + "\n")
        return 0
    except ProbeError as e:
        sys.stderr.write("PROBE_ERROR: %s\n" % e)
        return 3
    except Exception as e:  # noqa: BLE001
        sys.stderr.write("PROBE_ERROR: %s: %s\n" % (type(e).__name__, e))
        return 4
    finally:
        os.close(fd)


if __name__ == "__main__":
    sys.exit(main())
