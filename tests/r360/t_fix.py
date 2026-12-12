"""1.0.360: a node put back to a snapshot found by the heartbeat chain. The files as installed, the chain's
logic (t_chain.py), then the card in a browser (rv360.js - not named ui_*, so the full run runs it once, from here)."""
import subprocess, os, sys, json, urllib.request, ssl
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.360'
HERE = os.path.dirname(os.path.abspath(__file__))
R = []
def ok(w, c, more=''):
    R.append(bool(c)); print(('ok   ' if c else 'FAIL ') + w + ('' if c or not more else ' (%s)' % str(more)[:300]))
a = '/var/www/otp/assets/'
js = open(a + 'admin.js').read(); css = open(a + 'otp.css').read(); core = open(a + 'core.js').read()
idx = open('/var/www/otp/admin/index.php').read(); hz = open('/var/www/otp/healthz.php').read()
ok('admin.js: the card drawn with the cluster\'s page', 'function drawRevert(d, live)' in js and 'drawRevert(d, !!live)' in js)
ok('admin.js: the three actions', all(x in js for x in ("action: 'revert_set_aside'", "action: 'revert_forget'", "action: 'revert_mode'")))
ok('index.php: the card, hidden until a cluster replicates', 'id="rv-card" hidden' in idx)
ok('otp.css: its looks, and on a phone', '.rv-hero' in css and '.rv-tl-gone' in css and '@media (max-width: 760px)' in css)
ok('core.js: its icons', '  chain: ' in core and '  rewind: ' in core)
ok('healthz.php: check=all degraded when put back', 'put back to a snapshot' in hz)
otp = open('/home/claude/build/out/otp-%s/otp.py' % VER).read()
ok('server: the chain stamped with each heartbeat, checked after', 'revert_stamp(store, beat)' in otp and 'revert_check(store, daemon)' in otp)
ok('server: warn by default, never steps aside unless chosen', "'revert_mode': 'warn'" in otp)
ok('server: a rebuild and a restore begin anew', "revert_reset('rebuilt from the other node')" in otp and 'revert_after_restore(' in otp)

# standalone: nothing of it shows, nothing changes
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
try:
    h = urllib.request.urlopen(urllib.request.Request('https://127.0.0.1/healthz?check=all'), context=ctx, timeout=20).read().decode()
except Exception as e:
    h = str(e)
ok('one server: healthz?check=all as before', h.startswith('ok '), h)
c = subprocess.run(['otp', '--ha-status'], capture_output=True, text=True, timeout=120)
ok('one server: --ha-status says nothing of chains', 'put back' not in c.stdout + c.stderr, (c.stdout + c.stderr)[-300:])

def sub(name, args, need, timeout=900):
    cmd = (['node', name] if name.endswith('.js') else [sys.executable, name, VER]) + args
    out = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True, timeout=timeout).stdout
    for line in out.splitlines():
        if line.startswith(('ok', 'FAIL')): print('  ' + line)
    last = [l for l in out.splitlines() if l.startswith('ALL ')]
    a_, b_ = (map(int, last[-1].split()[1::2]) if last else (0, 1))
    ok('%s: %s' % (name, last[-1] if last else 'nothing said'), last and a_ == b_ and b_ >= need, out[-600:])

sub('t_chain.py', [], 31)
sub('rv360.js', [], 28)
print('ALL %d / %d' % (sum(R), len(R)))
