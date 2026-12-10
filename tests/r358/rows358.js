// ui_rows.js - 1.0.358: Tokens - 1000/2000/5000 rows on a page, and the state's pills on one line,
// in the practice window (its made-up firm has owners the directory flags). PV_SHOTS=dir for a screenshot.
const { chromium } = require('playwright');
for (const k of ['HTTPS_PROXY', 'HTTP_PROXY', 'ALL_PROXY', 'https_proxy', 'http_proxy', 'all_proxy']) delete process.env[k];
const fs = require('fs');
const SHOTS = process.env.PV_SHOTS || '';
let R = [];
function ok(w, c, more) { R.push(!!c); console.log((c ? 'ok   ' : 'FAIL ') + w + (c || more === undefined ? '' : ' (' + String(typeof more === 'string' ? more : JSON.stringify(more)).slice(0, 400) + ')')); }
const frameOf = p => p.frames().find(f => f.url().indexOf('/admin/?preview=') >= 0);
async function settle(p, test) {
  for (let i = 0; i < 60; i++) {
    await p.waitForTimeout(500);
    const f = frameOf(p);
    try { if (f && await f.evaluate(test) && await p.locator('.pvw-wait').isHidden()) return f; } catch (e) { }
  }
  return null;
}
const ALIGN = () => {
  const out = {rows: 0, multi: 0, bad: []};
  document.querySelectorAll('#tk-table tbody tr').forEach(tr => {
    const w = tr.querySelector('td.tk-stcell > .tk-sw'); if (!w) return;
    out.rows++;
    const tags = [...w.children].filter(t => t.classList.contains('tag'));
    if (tags.length < 2) return;
    out.multi++;
    const rs = tags.map(t => t.getBoundingClientRect());
    const top = rs[0].top;
    // each line of pills (1.0.359: they wrap within a column of its own width), centred alike
    const lines = [];
    rs.forEach(r => { const l = lines.find(x => Math.abs(x[0].top - r.top) < r.height / 2); if (l) l.push(r); else lines.push([r]); });
    lines.forEach(line => { const mid = line.map(r => r.top + r.height / 2); if (Math.max(...mid) - Math.min(...mid) > 1) out.bad.push(mid); });
  });
  return out;
};
(async () => {
  const b = await chromium.launch({ args: ['--no-proxy-server'] });
  const p = await (await b.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1900, height: 1000 }, deviceScaleFactor: SHOTS ? 2 : 1 })).newPage();
  const errs = [];
  p.on('pageerror', e => errs.push(String(e)));
  await p.goto('https://127.0.0.1/admin/');
  await p.fill('input[autocomplete=username]', 'admin');
  await p.fill('input[type=password]', fs.readFileSync('/home/claude/run/adminpw', 'utf8').trim());
  await p.keyboard.press('Enter'); await p.waitForTimeout(2500);
  await p.evaluate(async () => { await fetch('?api=prefs', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({lang: 'en'})}); });
  // the real page: the choices, and 1000 asked of the server and given
  await p.goto('https://127.0.0.1/admin/#tokens'); await p.reload();
  await p.waitForSelector('#tk-per', { timeout: 15000 }); await p.waitForTimeout(1500);
  const opts = await p.evaluate(() => [...document.getElementById('tk-per').options].map(o => o.value));
  ok('1 rows on a page: 50 100 500 1000 2000 5000, 100 chosen as before',
     opts.join(' ') === '50 100 500 1000 2000 5000' && await p.evaluate(() => document.getElementById('tk-per').value) === '100', opts);
  for (const n of ['1000', '5000']) {
    const asked = p.waitForRequest(r => r.url().indexOf('api=tokens') >= 0 && r.url().indexOf('limit=' + n + '&') >= 0, { timeout: 10000 }).then(() => true, () => false);
    await p.selectOption('#tk-per', n);
    const got = await asked; await p.waitForTimeout(1500);
    const dr = await p.evaluate(() => ({rows: document.querySelectorAll('#tk-table tbody tr').length, total: TK_TOTAL}));
    ok('2 ' + n + ' rows: asked of the server, every row up to it drawn', got && dr.rows > 0 && dr.rows === Math.min(dr.total || dr.rows, +n), {got, dr});
  }
  const real = await p.evaluate(ALIGN);
  ok('3 the real page: every state in its own row of pills, none out of line', real.rows > 0 && !real.bad.length, real);
  await p.selectOption('#tk-per', '100'); await p.waitForTimeout(800);
  // the Clear button: as every other button with nothing filtered, yellow only while something is
  const look = () => p.evaluate(() => {
    const c = document.querySelector('#tk-q ~ .sb-clear') || [...document.querySelectorAll('.sb-clear')].find(b => b.offsetParent && b.closest('#tab-tokens, [id*=tokens]'))
      || [...document.querySelectorAll('.sb-clear')].find(b => b.offsetParent);
    const g = c.parentNode.querySelector('.sb-go');
    const cs = getComputedStyle(c), gs = getComputedStyle(g);
    return {on: c.classList.contains('on'), op: cs.opacity, same: cs.color === gs.color && cs.borderTopColor === gs.borderTopColor};
  });
  const clickClear = () => p.evaluate(() => [...document.querySelectorAll('.sb-clear')].find(b => b.offsetParent).click());
  let l = await look();
  ok('7 Clear with nothing filtered: not yellow, looks as Search', !l.on && l.op === '1' && l.same, l);
  await p.fill('#tk-q', 'zzz'); l = await look();
  ok('8 a word typed: Clear yellow', l.on && !l.same, l);
  await clickClear(); await p.waitForTimeout(1200); l = await look();
  ok('9 Clear pressed: the box empty and Clear as Search again', !l.on && l.same && await p.evaluate(() => document.getElementById('tk-q').value === ''), l);
  await p.selectOption('#tk-state', 'active'); await p.waitForTimeout(800); l = await look();
  ok('10 a state chosen: yellow', l.on, l);
  await clickClear(); await p.waitForTimeout(1200); l = await look();
  ok('11 Clear: every state again, not yellow', !l.on && await p.evaluate(() => document.getElementById('tk-state').value === ''), l);
  const picked = await p.evaluate(() => { const b = [...document.querySelectorAll('#tk-picks .tk-chip')].find(x => x.dataset.pick); if (!b) return null; b.click(); return b.dataset.pick; });
  await p.waitForTimeout(1200); l = await look();
  ok('12 a ready-made filter: Clear yellow', picked && l.on, {picked, l});
  await clickClear(); await p.waitForTimeout(1200); l = await look();
  ok('13 Clear takes the ready-made filter away too', !l.on && await p.evaluate(() => TK_PICK === ''), l);
  await p.evaluate(() => { document.getElementById('tk-q').value = 'realm:corp.example'; PAGE.tokens = 0; loadTokens(); }); await p.waitForTimeout(1200); l = await look();
  ok('14 the box filled by a menu: yellow without typing', l.on, l);
  await clickClear(); await p.waitForTimeout(1000);
  // the practice window: owners the directory flags - a state's pill and theirs side by side
  await p.goto('https://127.0.0.1/admin/#settings/roles'); await p.reload();
  await p.waitForSelector('.rbac-pv-open', { timeout: 15000 });
  await p.click('.rbac-pv-open');
  const fr = await settle(p, "typeof ME === 'object' && !!ME && !!document.getElementById('tk-table')");
  ok('4 the practice window opened', !!fr);
  if (fr) {
    await fr.evaluate(() => { location.hash = '#tokens'; }); await fr.waitForTimeout(2500);
    // a filter by the owner's account in the directory: Clear yellow, and Clear takes it away
    const dk = await fr.evaluate(() => { const ks = TK_DIRPICKS.map(x => x.k); const b = [...document.querySelectorAll('#tk-picks .tk-chip')].find(x => ks.indexOf(x.dataset.pick) >= 0 && !x.classList.contains('zero')); if (!b) return null; b.click(); return b.dataset.pick; });
    await fr.waitForTimeout(2000);
    // the copy's directory is never looked at: the directory's pills put on its first rows as the list draws them
    const a = await fr.evaluate(new Function('return (' + ALIGN.toString().replace("out.rows++;", "out.rows++; if (out.rows <= 3 && w.children.length < 2) tkDirTags(w, {f: ['disabled', 'missing', 'pw_expired'].slice(0, out.rows), at: Date.now() / 1000});") + ')()'));
    ok('5 rows with the directory\'s pills: all on one line, centres within 1px', a.multi > 0 && !a.bad.length, a);
    if (SHOTS) await p.screenshot({ path: SHOTS + '/rows358.png' });
    const on1 = await fr.evaluate(() => [...document.querySelectorAll('.sb-clear')].find(b => b.offsetParent).classList.contains('on'));
    ok('15 a directory filter (' + dk + '): Clear yellow', dk && on1, {dk, on1});
    await fr.evaluate(() => [...document.querySelectorAll('.sb-clear')].find(b => b.offsetParent).click()); await fr.waitForTimeout(1500);
    const after = await fr.evaluate(() => ({pick: TK_PICK, on: [...document.querySelectorAll('.sb-clear')].find(b => b.offsetParent).classList.contains('on'),
      chip: !!document.querySelector('#tk-picks .tk-chip.on[data-pick=""]')}));
    ok('16 Clear: the directory filter gone, All chosen, Clear not yellow', after.pick === '' && !after.on && after.chip, after);
  }
  ok('6 no script errors', !errs.length, errs);
  await b.close();
  console.log('ALL ' + R.filter(Boolean).length + ' / ' + R.length);
})();
