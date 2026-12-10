"""t_fix.py - 1.0.357: every action in Events - runs ev_a.py (the pages' routes) and ev_b.py (the
other routes, the command line, the daemon) and adds them up.

    python3 t_fix.py VERSION
"""
import os, subprocess, sys
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.357'
here = os.path.dirname(os.path.abspath(__file__))
a_all = b_all = 0
ok_n = all_n = 0
for t in ('ev_a.py', 'ev_b.py'):
    p = subprocess.run([sys.executable, os.path.join(here, t), VER], capture_output=True, text=True, timeout=1200)
    lines = p.stdout.splitlines()
    for l in lines:
        if l.startswith('FAIL'):
            print(t + ': ' + l)
    last = [l for l in lines if l.startswith('ALL ')]
    if last:
        a, b = int(last[-1].split()[1]), int(last[-1].split()[3])
    else:
        a, b = 0, 1
        print('FAIL %s said nothing: %s' % (t, (p.stdout + p.stderr)[-600:]))
    print('%s %s: %s' % ('ok  ' if a == b and p.returncode == 0 else 'FAIL', t, last[-1] if last else '?'))
    ok_n += a
    all_n += b
print('ALL %d / %d' % (ok_n, all_n))
sys.exit(0 if ok_n == all_n else 1)
