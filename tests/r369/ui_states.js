// ui_states.js - 1.0.369: Settings -> Realms, "Looking the person up": four switches of the account's state
// (as it comes all on, as the one switch was), saved and read back; the list says what a realm lets through;
// in Czech; no script errors. SHOTS=dir for screenshots.
const { chromium } = require('playwright');
for (const k of ['HTTPS_PROXY', 'HTTP_PROXY', 'ALL_PROXY', 'https_proxy', 'http_proxy', 'all_proxy']) delete process.env[k];
const fs = require('fs');
const { execFileSync } = require('child_process');
const SHOTS = process.env.SHOTS || '';
let R = [];
function ok(w, c, more) { R.push(!!c); console.log((c ? 'ok   ' : 'FAIL ') + w + (c || more === undefined ? '' : ' (' + String(typeof more === 'string' ? more : JSON.stringify(more)).slice(0, 400) + ')')); }
function otp(...a) { try { return execFileSync('otp', a, { encoding: 'utf8', env: Object.assign({}, process.env, { OTP_BIND_PW: 'the-otp-service-password' }) }); } catch (e) { return String(e.stdout || '') + String(e.stderr || ''); } }
// the realm's row, once the list is drawn again after a save (it is redrawn by the answer, not at once)
async function rowText(p) {
  let last = '', same = 0;
  for (let i = 0; i < 40; i++) {
    const t = await p.evaluate(() => { const tr = [...document.querySelectorAll('#rl-table tr')].find(x => /t369ui/.test(x.textContent)); return tr ? tr.innerText : ''; });
    same = (t && t === last) ? same + 1 : 0; last = t;
    if (same >= 3) break;
    await p.waitForTimeout(250);
  }
  return last;
}
const LABELS = ['Refuse an account switched off in the directory', 'Refuse an account that has expired', 'Refuse an account locked out', 'Refuse an account whose password has expired'];
async function openForm(p, name) {
  await p.goto('https://127.0.0.1/admin/#settings/realms'); await p.reload(); await p.waitForTimeout(2500);
  const row = p.locator('#rl-table tr', { hasText: name });
  await row.locator('button').first().click();
  await p.waitForSelector('.modal', { timeout: 10000 }); await p.waitForTimeout(800);
}
async function switches(p) {
  return p.evaluate(labels => labels.map(l => {
    const it = [...document.querySelectorAll('.modal .set-item')].find(x => (x.querySelector('label') || {}).textContent === l);
    return it ? it.querySelector('input[type=checkbox]').checked : null;
  }), LABELS);
}
async function realm(p, name) {
  return p.evaluate(async n => ((await (await fetch('?api=realms')).json()).realms || []).find(x => x.name === n), name);
}
(async () => {
  otp('--del-realm', 't369ui', '--yes'); otp('--del-directory', 't369u', '--yes');
  otp('--add-directory', 't369u', '--hosts', '127.0.0.1:3899', '--base', 'DC=corpnet,DC=loc', '--tls', 'none', '--port', '389', '--bind-dn', 'otp@corpnet.loc', '--bind-pw', '-');
  otp('--add-realm', 't369ui', '--suffix', 'ui369.cz', '--directory', 't369u', '--lookup', 'upn', '--mode', 'otp');
  const b = await chromium.launch({ args: ['--no-proxy-server'] });
  const p = await (await b.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1600, height: 1100 }, deviceScaleFactor: SHOTS ? 2 : 1 })).newPage();
  const errs = [];
  p.on('pageerror', e => errs.push(String(e)));
  await p.goto('https://127.0.0.1/admin/');
  await p.fill('input[autocomplete=username]', 'admin');
  await p.fill('input[type=password]', fs.readFileSync('/home/claude/run/adminpw', 'utf8').trim());
  await p.keyboard.press('Enter'); await p.waitForTimeout(2500);
  await p.evaluate(async () => { await fetch('?api=prefs', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({lang: 'en'})}); });
  await openForm(p, 't369ui');
  let s = await switches(p);
  ok('a realm as it comes: the four switches there, all on', JSON.stringify(s) === '[true,true,true,true]', s);
  ok('...the one of before by the same words, first', await p.evaluate(() => [...document.querySelectorAll('.modal .set-item label')].map(x => x.textContent).indexOf('Refuse an account switched off in the directory') >= 0));
  const help = await p.evaluate(() => document.querySelector('.modal').innerText);
  ok('...each says what it is', /accountExpires/.test(help) && /too many wrong passwords/.test(help) && /may offer to change it/.test(help), help.slice(0, 200));
  if (SHOTS) { const sec = p.locator('.modal section', { hasText: 'Looking the person up' }); await sec.screenshot({ path: SHOTS + '/realm-states-en.png' }); }
  // the locked one off, saved
  await p.evaluate(() => { const it = [...document.querySelectorAll('.modal .set-item')].find(x => (x.querySelector('label') || {}).textContent === 'Refuse an account locked out'); it.querySelector('input[type=checkbox]').click(); });
  await Promise.all([p.waitForResponse(x => /api=realms/.test(x.url()) && x.request().method() === 'GET', { timeout: 15000 }).catch(() => {}), p.click('.modal .btn.primary, .modal button.primary')]); await p.waitForTimeout(800);
  let r = await realm(p, 't369ui');
  ok('locked out off, saved: state_off [locked], the switch of before on', r && JSON.stringify(r.state_off) === '["locked"]' && r.check_disabled === 1, r);
  ok('...its directory kept (1.0.375: not taken away when the page had not heard of it yet)', r && r.directory === 't369u', r && r.directory);
  const tag = await rowText(p);
  ok('the list says it: lets through: locked out', /lets through:\s*locked out/i.test(tag), tag);
  if (SHOTS) await p.locator('#rl-table').screenshot({ path: SHOTS + '/realm-list-en.png' });
  await openForm(p, 't369ui');
  s = await switches(p);
  ok('opened again: locked out off, the rest on', JSON.stringify(s) === '[true,true,false,true]', s);
  // all off: as the one switch off was
  await p.evaluate(() => [...document.querySelectorAll('.modal .set-item')].filter(x => /^Refuse an account/.test((x.querySelector('label') || {}).textContent)).forEach(x => { const c = x.querySelector('input[type=checkbox]'); if (c.checked) c.click(); }));
  await Promise.all([p.waitForResponse(x => /api=realms/.test(x.url()) && x.request().method() === 'GET', { timeout: 15000 }).catch(() => {}), p.click('.modal .btn.primary, .modal button.primary')]); await p.waitForTimeout(800);
  r = await realm(p, 't369ui');
  ok('all four off: check_disabled 0 (what a version before reads: nothing refused, as it shows)', r && r.check_disabled === 0 && r.state_off.length === 4, r);
  const tag2 = await rowText(p);
  ok('...the list: lets every account state through', /lets every account state through/i.test(tag2), tag2);
  // a realm switched off by the one switch before (check_disabled 0, state_off empty): the form shows all four off
  otp('--add-realm', 't369ui', '--mode', 'otp');
  await openForm(p, 't369ui');
  s = await switches(p);
  ok('the command line changed it meanwhile: still all four off', JSON.stringify(s) === '[false,false,false,false]', s);
  // all on again: back as it came
  await p.evaluate(() => [...document.querySelectorAll('.modal .set-item')].filter(x => /^Refuse an account/.test((x.querySelector('label') || {}).textContent)).forEach(x => { const c = x.querySelector('input[type=checkbox]'); if (!c.checked) c.click(); }));
  await Promise.all([p.waitForResponse(x => /api=realms/.test(x.url()) && x.request().method() === 'GET', { timeout: 15000 }).catch(() => {}), p.click('.modal .btn.primary, .modal button.primary')]); await p.waitForTimeout(800);
  r = await realm(p, 't369ui');
  ok('all four on again: as it came (check_disabled 1, nothing let through)', r && r.check_disabled === 1 && r.state_off.length === 0, r);
  const tag3 = await rowText(p);
  ok('...the list says nothing more', !/lets/i.test(tag3), tag3);
  // Czech
  await p.evaluate(async () => { await fetch('?api=prefs', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({lang: 'cs'})}); });
  await p.evaluate(async () => { const r = ((await (await fetch('?api=realms')).json()).realms || []).find(x => x.name === 't369ui'); });
  await openForm(p, 't369ui');
  const cz = await p.evaluate(() => document.querySelector('.modal').innerText);
  ok('in Czech: the four switches and their words', /Odmítnout účet vypnutý v adresáři/.test(cz) && /Odmítnout účet, kterému vypršela platnost/.test(cz) && /Odmítnout zamčený účet/.test(cz) && /Odmítnout účet s vypršelým heslem/.test(cz), cz.slice(0, 300));
  ok('...no English left of them', !/Refuse an account|too many wrong passwords|may offer to change it/.test(cz));
  if (SHOTS) { const sec = p.locator('.modal section').nth(1); await sec.screenshot({ path: SHOTS + '/realm-states-cs.png' }); }
  await p.evaluate(() => { const it = [...document.querySelectorAll('.modal .set-item')].find(x => /zamčený účet/.test((x.querySelector('label') || {}).textContent)); it.querySelector('input[type=checkbox]').click(); });
  await Promise.all([p.waitForResponse(x => /api=realms/.test(x.url()) && x.request().method() === 'GET', { timeout: 15000 }).catch(() => {}), p.click('.modal .btn.primary, .modal button.primary')]); await p.waitForTimeout(800);
  const tcz = await rowText(p);
  ok('in Czech, the list: propouští: zamčený', /propouští:\s*(zamčen|zablokován)/i.test(tcz), tcz);
  if (SHOTS) await p.locator('#rl-table').screenshot({ path: SHOTS + '/realm-list-cs.png' });
  await p.evaluate(async () => { await fetch('?api=prefs', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({lang: 'en'})}); });
  // a narrow screen
  await p.setViewportSize({ width: 390, height: 900 });
  await openForm(p, 't369ui');
  const wide = await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
  ok('a phone (390 px): the form fits, no page wider than the screen', wide);
  if (SHOTS) await p.screenshot({ path: SHOTS + '/realm-states-390.png', fullPage: false });
  ok('no script errors', errs.length === 0, errs);
  await b.close();
  otp('--del-realm', 't369ui', '--yes'); otp('--del-directory', 't369u', '--yes');
  console.log('ALL ' + R.filter(x => x).length + ' / ' + R.length);
})().catch(e => { console.log('FAIL ' + e); console.log('ALL ' + R.filter(x => x).length + ' / ' + (R.length + 1)); otp('--del-realm', 't369ui', '--yes'); otp('--del-directory', 't369u', '--yes'); process.exit(1); });
