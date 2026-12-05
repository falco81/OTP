"""t_fix.py - 1.0.347: Tokens - the filters folded away behind a Filters button: the pieces in the built page,
its funnel, its styles, folded as it comes, the boxes shown only with the filters or while something is chosen,
the filter in use said under the bar; Czech for every new string through i18n.js's own matcher.

    python3 t_fix.py VERSION
"""
import json, re, subprocess, sys
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.347'
import os
O = os.environ.get('T_WEB') or '/home/claude/build/out/otp-%s/web' % VER
R = []


def ok(n, c, msg=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + n + ('' if c else ' ' + str(msg)[:300]), flush=True)


A = open(O + '/assets/admin.js').read()
C = open(O + '/assets/otp.css').read()
K = open(O + '/assets/core.js').read()
ok('0 the funnel icon', "filter: '<path" in K)
ok('0 the button made beside the search box', "fbtn.id = 'tk-fbtn'" in A and 'fb.insertBefore(fbtn, at ? at.nextSibling' in A and 'while (at && at.parentNode !== fb)' in A)
ok('0 the line saying the filter, before the filters', "said.id = 'tk-fsaid'" in A
   and A.index("card.insertBefore(said, table)") < A.index("card.insertBefore(picks, table)"))
ok('0 folded as it comes', "localStorage.getItem('otp-tk-filters') || '0'" in A and "tkFiltersOpen(keep === '1', true)" in A)
ok('0 the first time not written down', "if (!first) { try { localStorage.setItem('otp-tk-filters'" in A)
ok('0 each pick said again', re.search(r'function tkPicksMark\(\) \{\s*tkFiltersSaid\(\);', A) is not None)
ok('0 something chosen: marked on the tab', "tab.classList.toggle('tk-chosen', Object.keys(TK_SEL).length > 0)" in A)
ok('0 the filters hidden while folded', "if (p) p.hidden = !TK_FOPEN;" in A and '.tk-picks[hidden]{display:none}' in C)
ok('0 the boxes hidden while folded unless chosen', '#tab-tokens.tk-fshut:not(.tk-chosen) input.tk-cb{display:none}' in C)
ok('0 the ×: every token again', "TK_PICK = '';\n    PAGE.tokens = 0;\n    tkPicksMark();\n    loadTokens();" in A)
ok('0 aria: expanded and controls', "setAttribute('aria-expanded'" in A and "setAttribute('aria-controls', 'tk-picks')" in A)
ok('0 TK_FOPEN declared before the setup runs', A.index('var TK_FOPEN = false;') < A.index('(function tkSetup()'))
ok('0 the picks still drawn folded (the trash count)', 'if (!TK_FOPEN && host.firstChild' not in A)

# the logic run in node: folded/open, the count, the line
probe = r'''
var store = {};
global.localStorage = {getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }};
function mk(id) { return {id: id, hidden: false, cls: new Set(), attrs: {}, kids: [], textContent: '',
  classList: {toggle(c, on) { on ? this.o.cls.add(c) : this.o.cls.delete(c); }, contains(c) { return this.o.cls.has(c); }},
  setAttribute(k, v) { this.attrs[k] = v; }, querySelector(s) { return this.q[s] || null; }, q: {}, appendChild(x) { this.kids.push(x); return x; }}; }
var E = {}; ['tab-tokens', 'tk-picks', 'tk-fbtn', 'tk-fsaid'].forEach(i => { E[i] = mk(i); E[i].classList.o = E[i]; });
var N = mk('n'); N.classList.o = N; E['tk-fbtn'].q['.tk-fbtn-n'] = N;
global.$ = id => E[id] || null;
global.clear = x => { x.kids = []; };
global.el = (k, c, t) => { var o = mk(''); o.classList.o = o; o.className = c; o.textContent = t || ''; return o; };
global.iconMarkup = () => '';
global.TK_PICKS = [{k: '', words: 'All'}, {k: 'never', words: 'Never used', icon: 'clock'}];
global.TK_DIRPICKS = [{k: 'dir_ok', words: 'All well', icon: 'check'}];
global.TK_PICK = ''; global.PAGE = {}; var drawn = 0; global.tkDrawPicks = () => { drawn++; };
%s
var out = [];
tkFiltersOpen(false, true);
out.push([E['tab-tokens'].cls.has('tk-fshut'), E['tk-picks'].hidden, 'otp-tk-filters' in store, drawn]);
tkFiltersOpen(true);
out.push([E['tab-tokens'].cls.has('tk-fshut'), E['tk-picks'].hidden, store['otp-tk-filters'], drawn, E['tk-fbtn'].attrs['aria-expanded']]);
TK_PICK = 'never'; tkFiltersSaid();
out.push([N.textContent, N.hidden, E['tk-fsaid'].hidden]);
tkFiltersOpen(false);
out.push([E['tk-fsaid'].hidden, E['tk-fsaid'].kids.length, store['otp-tk-filters']]);
TK_PICK = ''; tkFiltersSaid();
out.push([N.textContent, N.hidden, E['tk-fsaid'].hidden]);
console.log(JSON.stringify(out));
'''
a = A.index('var TK_FOPEN = false;')
b = A.index('function tkPicksMark()')
js = probe % A[a:b]
got = subprocess.run(['node', '-e', js], capture_output=True, text=True)
try:
    out = json.loads(got.stdout.strip().split('\n')[-1])
except Exception:                                       # noqa: BLE001
    out = None
ok('1 node: the logic ran', out is not None, got.stderr[-300:])
if out:
    ok('1 first: folded, the filters hidden, nothing written down, not drawn', out[0] == [True, True, False, 0], out[0])
    ok('1 opened: not folded, shown, kept, drawn, expanded', out[1] == [False, False, '1', 1, 'true'], out[1])
    ok('1 a filter, open: the count 1, nothing said under the bar', out[2] == ['1', False, True], out[2])
    ok('1 folded with it: said under the bar, kept folded', out[3][0] is False and out[3][1] == 1 and out[3][2] == '0', out[3])
    ok('1 no filter: no count, nothing said', out[4] == ['', True, True], out[4])

# ---- Czech through i18n.js's own matcher ----
sys.path.insert(0, '/home/claude/i18n')
import cs_347  # noqa: E402
cs = {v['source']: v['text'] for v in json.load(open(O + '/lang/cs.json'))['strings'].values()}
for s in cs_347.S347:
    ok('2 Czech in the build: ' + s[:50], s in A and cs.get(s) == cs_347.S347[s], (s, cs.get(s)))
print('ALL %d / %d' % (sum(R), len(R)))
