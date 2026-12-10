// cols359.js - 1.0.359: the token list's columns hold still - the same widths for every filter, page and
// refresh, as it comes; a layout set by hand still wins. PV_SHOTS=dir for screenshots.
const { chromium } = require('playwright');
for (const k of ['HTTPS_PROXY', 'HTTP_PROXY', 'ALL_PROXY', 'https_proxy', 'http_proxy', 'all_proxy']) delete process.env[k];
const fs = require('fs');
const SHOTS = process.env.PV_SHOTS || '';
let R = [];
function ok(w, c, more) { R.push(!!c); console.log((c ? 'ok   ' : 'FAIL ') + w + (c || more === undefined ? '' : ' (' + String(typeof more === 'string' ? more : JSON.stringify(more)).slice(0, 400) + ')')); }
const widths = () => [...document.querySelectorAll('#tk-table thead th')].filter(t => t.offsetParent).map(t => Math.round(t.getBoundingClientRect().width));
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
  // nobody's own layout for the list, as it comes
  await p.waitForFunction(() => typeof COLS === 'object', null, { timeout: 20000 });
  const mine = await p.evaluate(() => Object.keys(COLS).filter(k => k.indexOf('tk-table') === 0));
  await p.goto('https://127.0.0.1/admin/#tokens'); await p.reload();
  await p.waitForSelector('#tk-table thead th', { timeout: 15000 }); await p.waitForTimeout(1500);
  const setUp = await p.evaluate(() => { const t = document.querySelector('#tk-table table'); return {set: t.classList.contains('cols-set'), ths: [...t.tHead.rows[0].cells].map(c => c.dataset.ck)}; });
  ok('1 as it comes: the list has widths of its own (no layout of the admin\'s: ' + JSON.stringify(mine) + ')', setUp.set, setUp);
  const unknown = await p.evaluate(() => [...document.querySelectorAll('#tk-table thead th')].map(c => c.dataset.ck).filter(k => !(k in COLS_DEFAULT['tk-table'])));
  ok('1 every column known to the list\'s widths', !unknown.length, unknown);
  const w0 = await p.evaluate(widths);
  const looks = [];
  const tries = [
    ['a word', () => { document.getElementById('tk-q').value = 'zzz-none'; PAGE.tokens = 0; loadTokens(); }],
    ['nothing found then everything', () => { document.getElementById('tk-q').value = ''; PAGE.tokens = 0; loadTokens(); }],
    ['switched off only', () => { document.getElementById('tk-state').value = 'disabled'; PAGE.tokens = 0; loadTokens(); }],
    ['every state, 50 a page, page 2', () => { document.getElementById('tk-state').value = ''; document.getElementById('tk-per').value = '50'; PAGE.tokens = 1; loadTokens(); }],
    ['a ready-made filter', () => { TK_PICK = 'never'; PAGE.tokens = 0; tkPicksMark(); loadTokens(); }],
    ['back as it was', () => { TK_PICK = ''; document.getElementById('tk-per').value = '100'; PAGE.tokens = 0; tkPicksMark(); loadTokens(); }],
  ];
  for (const [w, f] of tries) {
    await p.evaluate(f); await p.waitForTimeout(1300);
    const wn = await p.evaluate(widths);
    looks.push([w, wn]);
    const same = wn.length === w0.length && wn.every((x, i) => Math.abs(x - w0[i]) <= 1);
    ok('2 ' + w + ': every column as wide as before', same, {w0, wn});
  }
  // a narrower window: the same shares, never narrower than the list allows
  await p.setViewportSize({ width: 1300, height: 900 }); await p.waitForTimeout(800);
  const nar = await p.evaluate(() => { const t = document.querySelector('#tk-table table'); return {tw: t.getBoundingClientRect().width}; });
  ok('3 a narrow window: the list keeps its least width and scrolls', nar.tw >= 1299, nar);
  await p.setViewportSize({ width: 1900, height: 1000 }); await p.waitForTimeout(800);
  // a layout set by hand still wins, and putting it back gives the list's own again
  const hand = await p.evaluate(() => {
    const t = document.querySelector('#tk-table table'), key = t._colsKey;
    const keep = COLS[key];
    const w = {}; [...t.tHead.rows[0].cells].forEach(c => { w[c.dataset.ck] = 50; }); w['name'] = 600; COLS[key] = {w: w, t: 1};
    colsApply(t);
    const nameW = t.tHead.rows[0].cells[0].getBoundingClientRect().width;
    if (keep) COLS[key] = keep; else delete COLS[key];
    colsApply(t);
    return {nameW, back: t.tHead.rows[0].cells[0].getBoundingClientRect().width};
  });
  ok('4 a layout set by hand wins over the list\'s own; without it, the list\'s own again', hand.nameW > 600 && Math.abs(hand.back - w0[0]) <= 1, Object.assign(hand, {was: w0[0]}));
  if (SHOTS) await p.screenshot({ path: SHOTS + '/cols359.png' });
  // the other tables are as they were: no widths of their own
  await p.evaluate(() => { location.hash = '#events'; }); await p.waitForTimeout(2000);
  const ev = await p.evaluate(() => { const t = document.querySelector('#ev-table table, #tab-events table'); return t ? t.classList.contains('cols-set') : null; });
  ok('5 the Events list untouched (no widths of its own)', ev === false || ev === null, ev);
  ok('6 no script errors', !errs.length, errs);
  await b.close();
  console.log('ALL ' + R.filter(Boolean).length + ' / ' + R.length);
})();
