"""1.0.363: the snapshot card's time line counts translated (the card in both languages is r360's rv360.js)."""
R = []
def ok(w, c, more=''):
    R.append(bool(c)); print(('ok   ' if c else 'FAIL ') + w + ('' if c or not more else ' (%s)' % str(more)[:300]))
js = open('/var/www/otp/assets/admin.js').read(); css = open('/var/www/otp/assets/otp.css').read()
ok('the counts not in .mono boxes (left untranslated)', "el('span', 'rv-tl-n', 'up to heartbeat '" in js
   and "el('span', 'mono', 'up to heartbeat '" not in js and "el('span', 'rv-tl-n', 'heartbeats '" in js)
ok('... in the same monospace face', '.rv-tl-n{font-family:ui-monospace' in css)
ok('Settings: the scroller itself out of the browser scroll anchoring', '.ctl-main{overflow-anchor:none}' in css)
import re, sys
sys.path.insert(0, '/usr/lib/otp')
src = open('/usr/local/lib/otp/otp.py').read()
ok('the chain reads seen/fork with odict()', "seen = odict(prow.get('seen')).get(me)" in src and "fork = odict(prow.get('fork')).get(me)" in src, src[:0])
import json, subprocess, urllib.request, ssl
rows = subprocess.run(['otp', '--settings', '--json'], capture_output=True, text=True).stdout
try:
    keys = [r.get('key') for r in json.loads(rows)]
except Exception:
    keys = None
ok('revert_mode not in the list of the rest (it was a card under every pane)', keys is not None and 'revert_mode' not in keys and 'totp_digits' in keys, rows[:200])
print('ALL %d / %d' % (sum(R), len(R)))
