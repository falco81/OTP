// ui_fix.js - 1.0.354: the practice window in Chromium - Settings → Mail texts with no error, what is about the
// server itself said once and calmly, the language chosen in the window kept when its pages load again, a
// token administrator kept to domains told how the made-up firm stands for them. PV_SHOTS=dir for screenshots.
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
async function watchToasts(fr) {
  await fr.evaluate(() => { window.__t = []; const t = document.getElementById('toast'); if (t) new MutationObserver(() => { if (t.classList.contains('show')) window.__t.push(t.className + ' | ' + t.innerText); }).observe(t, {attributes: true, childList: true, subtree: true}); });
}
(async () => {
  const b = await chromium.launch({ args: ['--no-proxy-server'] });
  const p = await (await b.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1600, height: 1000 }, deviceScaleFactor: SHOTS ? 2 : 1 })).newPage();
  const errs = [];
  p.on('pageerror', e => errs.push(String(e)));
  await p.goto('https://127.0.0.1/admin/');
  await p.fill('input[autocomplete=username]', 'admin');
  await p.fill('input[type=password]', fs.readFileSync('/home/claude/run/adminpw', 'utf8').trim());
  await p.keyboard.press('Enter'); await p.waitForTimeout(2500);
  await p.evaluate(async () => { await fetch('?api=prefs', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({lang: 'en'})}); });
  await p.goto('https://127.0.0.1/admin/#settings/roles'); await p.reload();
  await p.waitForSelector('.rbac-pv-open', { timeout: 15000 });
  // kept to domains (not saved: the switches on the pane as they are)
  await p.evaluate(() => { RBAC.scope = ['dpmo.cz']; });
  await p.click('.rbac-pv-open');
  let fr = await settle(p, "typeof ME === 'object' && !!ME && ME.role === 'tokenadmin'");
  ok('1 the window opened', !!fr);
  if (!fr) { console.log('ALL ' + R.filter(x => x).length + ' / ' + (R.length + 7)); await b.close(); return; }
  const sub = await p.locator('.pvw-scope').innerText().catch(() => '');
  ok('1 kept to domains: the header says how the made-up firm stands for them', /corp\.example here/.test(sub), sub);
  const unlock = await fr.evaluate(() => api('token', {action: 'unlock', name: 'dhorak@corp.example'}).then(() => 'ok', e => 'ERR ' + e.message));
  ok('1 ...a token of the firm looked after there', unlock === 'ok', unlock);
  if (SHOTS) await p.screenshot({ path: SHOTS + '/fix-scope.png' });
  // Mail texts
  await watchToasts(fr);
  const n0 = errs.length;
  await fr.evaluate(() => { location.hash = '#settings/texts'; }); await p.waitForTimeout(3000);
  ok('2 Settings → Mail texts: no error', errs.length === n0, errs.slice(n0));
  const h = await fr.evaluate(() => { const f = document.querySelector('.tx-frame'); return f ? f.getBoundingClientRect().height : -1; });
  ok('2 ...the mail shown, not a sliver', h >= 600, h);
  if (SHOTS) await p.screenshot({ path: SHOTS + '/fix-texts.png' });
  // the server itself: once, calmly
  await fr.evaluate(() => { window.__t = []; location.hash = '#settings/web'; }); await p.waitForTimeout(3000);
  const t = await fr.evaluate(() => window.__t);
  ok('3 about the server itself: said as the practice copy\'s note, not a fault', t.length >= 1 && t.every(x => /practice/.test(x) && !/\bbad\b/.test(x)), t);
  ok('3 ...once', t.length === 1, t);
  // the language chosen in the window
  await fr.evaluate(() => api('prefs', {lang: 'cs'}));
  await fr.evaluate(() => location.reload());
  fr = await settle(p, "typeof ME === 'object' && !!ME && document.documentElement.lang === 'cs'");
  ok('4 a language chosen in the window: kept when its pages load again', !!fr);
  const parentLang = await p.evaluate(() => document.documentElement.lang);
  ok('4 ...the real pages around it as they were', parentLang === 'en', parentLang);
  await fr.evaluate(() => api('prefs', {lang: 'en'}));   // the copy as the other tests find it
  await p.keyboard.press('Escape'); await p.waitForTimeout(500);
  ok('5 no script errors', errs.length === 0, errs.slice(0, 3));
  console.log('ALL ' + R.filter(x => x).length + ' / ' + R.length);
  await b.close();
})().catch(e => { console.log('FAIL crashed ' + e); console.log('ALL 0 / 1'); process.exit(1); });
