"""1.0.366: the look's two settings no longer in the card of the rest (under every pane) -
Settings → Appearance draws them. Applied to out/otp-1.0.366/web/assets/admin.js."""
import os, sys
p = (os.environ.get('OTP_WEB') or '/home/claude/build/out/otp-1.0.366/web').rstrip('/') + '/assets/admin.js'
s = open(p).read()
if "if (pane === 'look') { SETTINGS.panes[pane]" in s:
    print('look_rest: applied already'); sys.exit(0)
a = """  Object.keys(SETTINGS.panes).forEach(function (pane) {
    var host = $('sect-' + pane);
    if (!host) return;"""
assert s.count(a) == 1
s = s.replace(a, """  Object.keys(SETTINGS.panes).forEach(function (pane) {
    /* Settings → Appearance draws the look's two settings itself (1.0.366): they went to the card of
       the rest, under every pane, the same two choices a second time. */
    if (pane === 'look') { SETTINGS.panes[pane].forEach(function (k) { shown[k] = true; }); return; }
    var host = $('sect-' + pane);
    if (!host) return;""")
open(p, 'w').write(s)
print('look_rest ok')
