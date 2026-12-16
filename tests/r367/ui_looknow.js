// ui_looknow.js - 1.0.367: Tokens -> "Look now" done when the look is done. Before, a look of a few
// owners was over before the page first asked, and the page waited 12 s for it. A node without the
// count (before 1.0.367) is still waited for as before, and never for ever.
const { chromium } = require('playwright');
for (const k of ['HTTPS_PROXY', 'HTTP_PROXY', 'ALL_PROXY', 'https_proxy', 'http_proxy', 'all_proxy']) delete process.env[k];
const fs = require('fs');
let R = [];
function ok(w, c, more) { R.push(!!c); console.log((c ? 'ok   ' : 'FAIL ') + w + (c || more === undefined ? '' : ' (' + String(typeof more === 'string' ? more : JSON.stringify(more)).slice(0, 400) + ')')); }
async function lookNow(p) {
  await p.goto('https://127.0.0.1/admin/#tokens');
  await p.evaluate(() => { try { localStorage.setItem('otp-tk-filters', '1'); } catch (e) { } });
  await p.reload();
  await p.waitForSelector('#tk-dirlook', { timeout: 20000 });
  await p.waitForFunction(() => !document.getElementById('tk-dirlook').disabled, null, { timeout: 60000 });
  const t0 = Date.now();
  await p.click('#tk-dirlook');
  await p.waitForFunction(() => document.getElementById('tk-dirlook').disabled, null, { timeout: 5000 }).catch(() => {});
  await p.waitForFunction(() => { const b = document.getElementById('tk-dirlook'); return b && !b.disabled && !b.classList.contains('spin'); },
    null, { timeout: 60000 });
  const took = Date.now() - t0;
  const said = await p.evaluate(() => [...document.querySelectorAll('.toast, .toasts *')].map(x => x.innerText).join(' | '));
  return { took, said };
}
(async () => {
  const b = await chromium.launch({ args: ['--no-proxy-server'] });
  const p = await (await b.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1600, height: 1000 } })).newPage();
  const errs = [];
  p.on('pageerror', e => errs.push(String(e)));
  await p.goto('https://127.0.0.1/admin/');
  await p.fill('input[autocomplete=username]', 'admin');
  await p.fill('input[type=password]', fs.readFileSync('/home/claude/run/adminpw', 'utf8').trim());
  await p.keyboard.press('Enter'); await p.waitForTimeout(2500);
  await p.evaluate(async () => { await fetch('?api=prefs', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({lang: 'en'})}); });
  // the server's half
  const a = await p.evaluate(async () => (await fetch('?api=tokens-picks')).json());
  ok('the picks: the count of looks ended', typeof a.dir_done === 'number' && a.dir_busy === false, a);
  const n = await p.evaluate(async () => (await fetch('?api=tokens', {method: 'GET'})).ok);
  // the page: done within a few seconds, not 12
  let r = await lookNow(p);
  ok('Look now: done in under 5 s (' + r.took + ' ms; it was 12 s at the least)', r.took < 5000, r);
  ok('...said: the accounts were looked at', /were looked at/.test(r.said), r.said);
  const a2 = await p.evaluate(async () => (await fetch('?api=tokens-picks')).json());
  ok('...the count one more, not busy', a2.dir_done === a.dir_done + 1 && !a2.dir_busy, [a.dir_done, a2]);
  r = await lookNow(p);
  ok('again at once: done again in under 5 s (' + r.took + ' ms)', r.took < 5000, r);
  // a node of before 1.0.367 answering: no count - waited for as before, and it ends
  await p.route('**/admin/?api=tokens-picks*', async route => {
    const res = await route.fetch(); const j = await res.json(); delete j.dir_done;
    await route.fulfill({ response: res, body: JSON.stringify(j) });
  });
  r = await lookNow(p);
  ok('a node without the count: as before, 12 s or so, and it ends (' + r.took + ' ms)', r.took >= 11000 && r.took < 30000, r);
  await p.unroute('**/admin/?api=tokens-picks*');
  // Czech
  await p.evaluate(async () => { await fetch('?api=prefs', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({lang: 'cs'})}); });
  r = await lookNow(p);
  ok('in Czech: done in under 5 s (' + r.took + ' ms)', r.took < 5000, r);
  await p.evaluate(async () => { await fetch('?api=prefs', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({lang: 'en'})}); });
  ok('no script errors', errs.length === 0, errs);
  await b.close();
  console.log('ALL ' + R.filter(x => x).length + ' / ' + R.length);
})().catch(e => { console.log('FAIL ' + e); console.log('ALL ' + R.filter(x => x).length + ' / ' + (R.length + 1)); process.exit(1); });
