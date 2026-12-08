// ui_pv.js - 1.0.353: the practice window in Chromium - opened over Settings → Roles, the real pages in it
// signed in as the role's made-up account, nothing of the frame reaching the server by itself, a change
// made in it staying in the copy, the other role from its header, Esc. PV_SHOTS=dir for screenshots.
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
(async () => {
  const b = await chromium.launch({ args: ['--no-proxy-server'] });
  const ctx = await b.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1600, height: 1000 }, deviceScaleFactor: SHOTS ? 2 : 1 });
  const p = await ctx.newPage();
  const errs = [], reqs = [];
  p.on('pageerror', e => errs.push(String(e)));
  p.on('request', r => reqs.push({ main: r.frame() === p.mainFrame(), url: r.url() }));
  await p.goto('https://127.0.0.1/admin/');
  await p.fill('input[autocomplete=username]', 'admin');
  await p.fill('input[type=password]', fs.readFileSync('/home/claude/run/adminpw', 'utf8').trim());
  await p.keyboard.press('Enter'); await p.waitForTimeout(2500);
  await p.evaluate(async () => { await fetch('?api=prefs', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({lang: 'en'})}); });
  await p.goto('https://127.0.0.1/admin/#settings/roles'); await p.reload();
  await p.waitForSelector('.rbac-pv-open', { timeout: 15000 });
  ok('1 the button on the Roles pane', await p.locator('.rbac-pv-open').count() === 1);
  const realTokens = () => p.evaluate(() => api('tokens&limit=1000').then(d => d.rows.map(r => r.name + ':' + r.state).join('|')));
  const before = await realTokens();
  await p.click('.rbac-pv-open');
  await p.waitForSelector('.pvw-back.in', { timeout: 5000 });
  let fr = await settle(p, "!!document.querySelector('.tabs') && typeof ME === 'object' && !!ME");
  ok('2 the window opened, the pages in it', !!fr);
  if (!fr) { console.log('ALL ' + R.filter(x => x).length + ' / ' + (R.length + 12)); await b.close(); return; }
  const me = await fr.evaluate(() => [ME.name, ME.role, !!window.OTP_PREVIEW, ADMIN]);
  ok("2 ...signed in as the role's account, not the administrator", JSON.stringify(me) === JSON.stringify(['helpdesk.demo', 'tokenadmin', true, false]), me);
  const sb = await p.getAttribute('.pvw-frame', 'sandbox');
  ok('2 the frame sandboxed: scripts only', sb === 'allow-scripts', sb);
  const origin = await fr.evaluate(() => String(self.origin));
  ok('2 ...of no origin: no cookies, no storage of the real pages', origin === 'null', origin);
  const well = await fr.evaluate(() => [document.body.innerText.indexOf('not listening') < 0, document.body.innerText.indexOf('no realm yet') < 0,
    (document.getElementById('m-server') || {}).textContent]);
  ok("2 the made-up firm's server well: listening, a realm, no trouble of the copy's own", well[0] && well[1] && well[2] !== 'down', well);
  await fr.evaluate(() => { location.hash = '#tokens'; });
  await p.waitForTimeout(2500);
  const names = await fr.evaluate(() => document.body.innerText);
  ok("3 the made-up firm's tokens in the real Tokens tab", /corp\.example/.test(names), names.slice(0, 300));
  if (SHOTS) await p.screenshot({ path: SHOTS + '/pv-tokens.png' });
  const got = await fr.evaluate(() => fetch('/admin/?api=status').then(() => 'reached', () => 'blocked'));
  ok('4 the frame cannot reach the server itself', got === 'blocked', got);
  const own = reqs.filter(r => !r.main && r.url.indexOf('?api=') >= 0 && r.url.indexOf('?api=lang&') < 0);   // the language pack: a file of words, as the pages load it
  ok('4 ...and asked it for nothing (its questions went through the page around it)', own.length === 0, own.slice(0, 5));
  const said = await fr.evaluate(() => api('token', {action: 'disable', name: 'jnovak@corp.example'}).then(r => 'ok', e => 'ERR ' + e.message));
  const st = await fr.evaluate(() => api('token&name=' + encodeURIComponent('jnovak@corp.example')).then(d => d.token.state));
  ok('5 a token switched off in the window: in the copy', said === 'ok' && st === 'disabled', [said, st]);
  const set = await fr.evaluate(() => api('settings', {changes: {site_name: 'Hacked'}}).then(() => 'done', e => (e.practice ? 'P ' : '') + e.message));
  ok('5 a setting: not done, and said so', /^P Not done in the practice copy/.test(set), set);
  ok('5 the real tokens just as they were', await realTokens() === before);
  ok('5 ...the real settings too', await p.evaluate(() => api('settings').then(d => JSON.stringify(d).indexOf('Hacked') < 0)));
  await p.click(".pvw-seg-b[data-role='readonly']");
  fr = await settle(p, "typeof ME === 'object' && !!ME && ME.role === 'readonly'");
  ok('6 the other role from the header: read only now', !!fr && await fr.evaluate(() => ME.name) === 'auditor.demo');
  await p.waitForTimeout(1500);
  if (SHOTS) await p.screenshot({ path: SHOTS + '/pv-readonly.png' });
  await p.keyboard.press('Escape'); await p.waitForTimeout(600);
  ok('7 Esc closes it', await p.locator('.pvw-back').count() === 0);
  ok('7 no script errors on the page', errs.length === 0, errs.slice(0, 3));
  console.log('ALL ' + R.filter(x => x).length + ' / ' + R.length);
  await b.close();
})().catch(e => { console.log('FAIL crashed ' + e); console.log('ALL 0 / 1'); process.exit(1); });
