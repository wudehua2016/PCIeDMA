#!/usr/bin/env python3
"""Sample LLC occupancy (RDT/CMT) for a command, at ~20 ms resolution.

  llc_timeline.py <label> <out.csv> <seconds> '<shell command>'

The command is wrapped as `echo $$ > <group>/tasks; exec <cmd>` so the whole
process lifetime is charged to one RMID (assigning after exec reads 0).
"""
import os, subprocess, sys, time
from pathlib import Path

RC = Path('/sys/fs/resctrl')


def main():
    label, out, secs, cmd = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4]
    g = RC / f'grp_{label}'
    if not g.exists():
        g.mkdir()
    p = subprocess.Popen(['bash', '-c', f'echo $$ > {g}/tasks; exec {cmd}'],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    rows = []
    t0 = time.time()
    while time.time() - t0 < secs:
        t = time.time() - t0
        try:
            v = []
            for d in sorted((g / 'mon_data').glob('mon_L3_*')):
                v.append(int((d / 'llc_occupancy').read_text()))
            rows.append((t, sum(v)))
        except Exception:
            rows.append((t, 0))
        time.sleep(0.02)
    with open(out, 'w') as f:
        f.write('t_s,llc_bytes\n')
        for t, v in rows:
            f.write(f'{t:.4f},{v}\n')
    peak = max(v for _, v in rows)
    above = [t for t, v in rows if v > 10 << 20]
    print(f'{label}: n={len(rows)} peak {peak/1e6:.2f} MB  '
          f'>10MB for {len(above)*0.02:.2f} s  area {sum(v for _,v in rows)*0.02/1e6:.1f} MB*s')
    try:
        os.killpg(os.getpgid(p.pid), 9)
    except Exception:
        pass


if __name__ == '__main__':
    main()
