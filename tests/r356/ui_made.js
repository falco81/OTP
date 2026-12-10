// ui_made.js - 1.0.356: "See a new token when making it" in Chromium, in the practice window as a token
// administrator: on, the dialog as before; off, Send the QR code on and fixed, said why, and a token made
// shown with nothing of its key. PV_SHOTS=dir for screenshots.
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
async function openAs(p, made) {
  await p.goto('https://127.0.0.1/admin/#settings/roles'); await p.reload();
  await p.waitForSelector('.rbac-pv-open', { timeout: 15000 });
  await p.evaluate(m => { RBAC.want.tokenadmin['tok.made'] = m; RBAC.scope = []; }, made);
  await p.click('.rbac-pv-open');
  return settle(p, "typeof ME === 'object' && !!ME && ME.role === 'tokenadmin' && !!document.getElementById('tk-add')");
}
async function dialog(fr) {
  await fr.evaluate(() => { location.hash = '#tokens'; }); await fr.waitForTimeout(1500);
  await fr.evaluate(() => document.getElementById('tk-add').click()); await fr.waitForTimeout(1500);
  return fr.evaluate(() => {
    const m = document.querySelector('.modal'); if (!m) return null;
    const sw = [...m.querySelectorAll('.form-sec')][1].querySelector('input[type=checkbox]');
    return {note: (document.getElementById('tk-made-mail') || {}).innerText || '', on: sw.checked, fixed: sw.disabled};
  });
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
  // the switch on the Roles pane
  await p.goto('https://127.0.0.1/admin/#settings/roles'); await p.reload();
  await p.waitForSelector('#rbac-w-tok-made', { timeout: 15000 });
  const row = await p.evaluate(() => { const t = document.getElementById('rbac-w-tok-made'); const r = t.closest('.rbac-row'); return {t: t.innerText, on: r.querySelector('input').checked}; });
  ok('1 the Roles pane: the switch among the keys, on as it comes', row.t === 'See a new token when making it' && row.on, row);
  // on: as before
  let fr = await openAs(p, true);
  ok('2 on: the window opened', !!fr);
  if (fr) {
    const d = await dialog(fr);
    ok('2 on: the dialog as before - not by mail only', d && !d.note && !d.fixed, d);
    const made = await fr.evaluate(() => api('token', {action: 'enroll', name: 'ui356-' + Date.now() + '@corp.example'}).then(x => x.made, e => ({err: e.message})));
    ok('2 on: a token made comes with its QR code and key', made && made.qr && made.secret_spaced && !made.hidden, made && (made.err || Object.keys(made)));
    await fr.evaluate(() => closeModal()); await fr.waitForTimeout(400);
  }
  await p.keyboard.press('Escape'); await p.waitForTimeout(800);
  // off
  fr = await openAs(p, false);
  ok('3 off: the window opened', !!fr);
  if (fr) {
    const d = await dialog(fr);
    ok('3 off: Send the QR code on and fixed, said why', d && d.on && d.fixed && /goes to its owner by mail/.test(d.note), d);
    if (SHOTS) await p.screenshot({ path: SHOTS + '/made-dialog.png' });
    const made = await fr.evaluate(() => api('token', {action: 'enroll', name: 'ui356b-' + Date.now() + '@corp.example'}).then(x => x, e => ({err: e.message})));
    ok('3 off: the server refuses one not to be mailed', made && /by mail/.test(made.err || ''), made);
    await fr.evaluate(() => closeModal()); await fr.waitForTimeout(400);
    await fr.evaluate(() => showMade({name: 'ui356c@corp.example', hidden: true, scratch: []}, {ok: true, to: 'ui356c@corp.example', steps: []}));
    await fr.waitForTimeout(800);
    const shown = await fr.evaluate(() => { const m = document.getElementById('tk-made-hidden').closest('.modal, [role=dialog], .modal-box') || document.body; return {hid: !!document.getElementById('tk-made-hidden'), img: !!m.querySelector('img'), print: /Print/.test(m.innerText), sent: /Sent by mail/.test(m.innerText)}; });
    ok('3 off: what is shown once made - the mail sent, nothing of the key, nothing to print', shown.hid && !shown.img && !shown.print && shown.sent, shown);
    if (SHOTS) await p.screenshot({ path: SHOTS + '/made-hidden.png' });
  }
  await p.keyboard.press('Escape'); await p.waitForTimeout(500);
  ok('4 no script errors', errs.length === 0, errs.slice(0, 3));
  console.log('ALL ' + R.filter(x => x).length + ' / ' + R.length);
  await b.close();
})().catch(e => { console.log('FAIL crashed ' + e); console.log('ALL 0 / 1'); process.exit(1); });
