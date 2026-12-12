"""1.0.362: a rebuild takes the chain out of this node's own heartbeat row. The build, then the
chain test with the command line's rebuild (r360/t_chain.py)."""
import subprocess, sys, os
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.362'
R = []
def ok(w, c, more=''):
    R.append(bool(c)); print(('ok   ' if c else 'FAIL ') + w + ('' if c or not more else ' (%s)' % str(more)[:400]))
otp = open('/home/claude/build/out/otp-%s/otp.py' % VER).read()
ok('the rebuild takes the chain out of its own row once it went through',
   'def revert_rebuilt(local):' in otp and 'revert_rebuilt(local)                           # 1.0.362' in otp)
here = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'r360')
out = subprocess.run([sys.executable, 't_chain.py', VER], cwd=here, capture_output=True, text=True, timeout=600).stdout
cmd = [l for l in out.splitlines() if 'rebuilt by the command line' in l]
ok('the chain test: the command line\'s rebuild, three checks', len(cmd) == 3 and all(l.startswith('ok') for l in cmd), cmd)
last = [l for l in out.splitlines() if l.startswith('ALL ')]
ok('the chain test: %s' % (last[-1] if last else 'nothing said'), last and last[-1].split()[1] == last[-1].split()[3]
   and int(last[-1].split()[3]) >= 35, out[-500:])
print('ALL %d / %d' % (sum(R), len(R)))
