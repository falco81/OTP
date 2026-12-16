// ui_look.js - 1.0.365: the looks of the pages. Classic as it was (its stylesheet links and colours),
// Settings -> Appearance for everybody and for oneself, Spectro dark / light / as the device, the
// cookie for the pages before signing in, the enrolment pages, Czech. Puts everything back as it was.
// PV_SHOTS=dir for screenshots.
const { chromium } = require('playwright');
for (const k of ['HTTPS_PROXY', 'HTTP_PROXY', 'ALL_PROXY', 'https_proxy', 'http_proxy', 'all_proxy']) delete process.env[k];
const fs = require('fs');
const { execFileSync } = require('child_process');
const SHOTS = process.env.PV_SHOTS || '';
const U = 'https://127.0.0.1';
let R = [];
function ok(w, c, more) { R.push(!!c); console.log((c ? 'ok   ' : 'FAIL ') + w + (c || more === undefined ? '' : ' (' + String(typeof more === 'string' ? more : JSON.stringify(more)).slice(0, 400) + ')')); }
const otp = (...a) => { try { return execFileSync('otp', a, { encoding: 'utf8', timeout: 60000 }); } catch (e) { return String(e.stdout || '') + String(e.stderr || ''); } };
const head = () => ({
  look: document.documentElement.dataset.look || '', theme: document.documentElement.dataset.theme || '',
  sheets: [...document.querySelectorAll('link[rel=stylesheet]')].map(l => l.getAttribute('href').replace(/\?.*/, '')),
  colour: [...document.querySelectorAll('meta[name=theme-color]')].map(m => (m.getAttribute('media') || '') + m.content),
  font: getComputedStyle(document.body).fontFamily, bg: getComputedStyle(document.body).backgroundColor,
  L: window.OTP_LOOK || null });
(async () => {
  const was = { look: otp('--get', 'ui_look').trim(), theme: otp('--get', 'ui_theme').trim() };
  console.log('     the server had: ' + JSON.stringify(was));
  otp('--set', 'ui_look=classic'); otp('--set', 'ui_theme=dark');
  await new Promise(r => setTimeout(r, was.look === 'classic' && was.theme === 'dark' ? 0 : 15000));
  const b = await chromium.launch({ args: ['--no-proxy-server'] });
  const ctx = await b.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1600, height: 1000 }, deviceScaleFactor: SHOTS ? 2 : 1 });
  const p = await ctx.newPage();
  const errs = [];
  p.on('pageerror', e => errs.push(String(e)));
  p.on('console', m => { if (m.type() === 'error' && !/favicon|status of 4\d\d/.test(m.text())) errs.push('console: ' + m.text()); });
  const shot = async n => { if (SHOTS) await p.screenshot({ path: SHOTS + '/' + n + '.png' }); };
  const prefs = (o) => p.evaluate(async o => (await fetch('?api=prefs', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(o) })).status, o);
  await p.goto(U + '/admin/');
  await p.fill('input[autocomplete=username]', 'admin');
  await p.fill('input[type=password]', fs.readFileSync('/home/claude/run/adminpw', 'utf8').trim());
  await p.keyboard.press('Enter'); await p.waitForTimeout(2500);
  await prefs({ lang: 'en', look: '', theme: '' });

  // 1 Classic as it comes, as it was
  await p.reload(); await p.waitForTimeout(2000);
  let h = await p.evaluate(head);
  ok('1 Classic as it comes', h.look === 'classic' && h.L && h.L.look === 'classic', h);
  ok('1 Classic: the two stylesheets it always had, nothing of Spectro', JSON.stringify(h.sheets.filter(x => !/helpdesk\.css$/.test(x))) === JSON.stringify(['/assets/otp.css', '/assets/hload.css']) && h.sheets.filter(x => /helpdesk\.css$/.test(x)).every(x => x === '/assets/helpdesk.css'), h.sheets);
  ok('1 Classic: the browser bar #0d1117 as before', JSON.stringify(h.colour) === '["#0d1117"]', h.colour);
  ok('1 Classic: the system face, not Zalando Sans', !/Zalando/.test(h.font), h.font);
  ok('1 Classic: the page colour as before (#0d1117)', h.bg === 'rgb(13, 17, 23)', h.bg);
  const chart = await p.evaluate(() => typeof lookCol === 'function' ? [lookCol('--status-success', '#3fb950'), lookIs('spectro')] : null);
  ok('1 Classic: the chart\'s colours as before', chart && chart[0] === '#3fb950' && chart[1] === false, chart);

  // 2 Settings -> Appearance: for everybody
  await p.goto(U + '/admin/#settings/look'); await p.reload(); await p.waitForTimeout(2500);
  const pane = await p.evaluate(() => ({ cards: document.querySelectorAll('#look-host .lk-card').length,
    all: !!document.getElementById('look-save-all'), me: !!document.getElementById('look-save-me'),
    allOff: document.getElementById('look-save-all') && document.getElementById('look-save-all').disabled,
    nav: !!document.querySelector('[data-pane=look]') }));
  ok('2 Appearance: in the settings\' list, both choosers (2 + 3 looks), both buttons', pane.nav && pane.cards === 5 && pane.all && pane.me, pane);
  ok('2 nothing changed yet: "Use it for everybody" off', pane.allOff === true, pane);
  // the look's two settings only on Appearance - never again in the card of the rest under the panes (1.0.366)
  for (const pn of ['look', 'radius', 'ha', 'about']) {
    await p.evaluate(n => showPane(n), pn); await p.waitForTimeout(500);
    const dup = await p.evaluate(() => [...document.querySelectorAll('.set-item[data-key="ui_look"], .set-item[data-key="ui_theme"]')].filter(e => e.offsetParent).length);
    ok('2 Settings → ' + pn + ': no second "Look of the pages" card', dup === 0, dup);
  }
  await p.evaluate(() => showPane('look')); await p.waitForTimeout(400);
  await shot('1-classic-appearance');
  // Spectro, light, for everybody - by the page's own buttons
  await p.evaluate(() => { const c = document.querySelectorAll('#look-host .lk-sec')[0]; [...c.querySelectorAll('.lk-card')].find(b => b._look === 'spectro').click(); });
  await p.evaluate(() => { const c = document.querySelectorAll('#look-host .lk-sec')[0]; [...c.querySelectorAll('.lk-seg button')].find(b => /Light/.test(b.textContent)).click(); });
  await p.click('#look-save-all'); await p.waitForTimeout(3000);
  ok('2 kept on the server: ui_look=spectro, ui_theme=light', otp('--get', 'ui_look').trim() === 'spectro' && otp('--get', 'ui_theme').trim() === 'light',
    [otp('--get', 'ui_look'), otp('--get', 'ui_theme')]);
  h = await p.evaluate(head);
  ok('2 the page came back in Spectro light', h.look === 'spectro' && h.theme === 'light', h);
  ok('2 Spectro: its tokens first, then its own copies', JSON.stringify(h.sheets.filter(x => !/helpdesk\.css$/.test(x))) === JSON.stringify(['/assets/looks/spectro/theme.css', '/assets/looks/spectro/otp.css', '/assets/looks/spectro/hload.css']) && h.sheets.filter(x => /helpdesk\.css$/.test(x)).every(x => x === '/assets/looks/spectro/helpdesk.css'), h.sheets);
  ok('2 Spectro light: the browser bar #f6f9fb', JSON.stringify(h.colour) === '["#f6f9fb"]', h.colour);
  await p.evaluate(() => document.fonts.ready);
  const face = await p.evaluate(async () => { await document.fonts.load('16px "Zalando Sans"'); return [getComputedStyle(document.body).fontFamily, document.fonts.check('16px "Zalando Sans"')]; });
  ok('2 Spectro: the Zalando Sans face, from this server', /zalando/i.test(face[0]), face);
  const got = await p.evaluate(async () => { const f = [...document.fonts].filter(x => /zalando/i.test(x.family)); await Promise.all(f.map(x => x.load().catch(() => 0))); return f.map(x => x.status); });
  ok('2 Spectro: the face loaded (no font from the net)', got.length && got.every(x => x === 'loaded'), got);
  const ch = await p.evaluate(() => [lookIs('spectro'), lookCol('--status-success', '#3fb950')]);
  ok('2 Spectro: the chart takes the look\'s colours', ch[0] === true && ch[1] !== '#3fb950' && ch[1].length > 3, ch);
  const ev = otp('--events');
  ok('2 an event: who set the look for everybody', /ui_look|look of the pages/i.test(ev), ev.slice(-600));
  await shot('2-spectro-light-appearance');

  // 3 the pages look right in each: no error, overview and tokens drawn
  for (const [lk, th] of [['spectro', 'dark'], ['spectro', 'system'], ['spectro', 'light'], ['classic', '']]) {
    ok('3 own ' + lk + ' ' + th + ' taken', await prefs({ look: lk, theme: th }) === 200);
    for (const tab of ['', '#tokens', '#events', '#settings/ha']) {
      await p.goto(U + '/admin/' + tab); await p.reload(); await p.waitForTimeout(1800);
      const e = await p.evaluate(() => [document.documentElement.dataset.look, document.documentElement.dataset.theme, !!document.querySelector('.tab.on, .tabs .on, nav .on')]);
      if (tab === '') ok('3 ' + lk + ' ' + th + ': the page in it', e[0] === lk && (lk !== 'spectro' || e[1] === th), e);
      if (tab === '#tokens') await shot('3-' + lk + '-' + (th || 'classic') + '-tokens');
    }
  }
  // the device's own scheme: "as the device" follows it
  await prefs({ look: 'spectro', theme: 'system' });
  for (const sc of ['light', 'dark']) {
    await p.emulateMedia({ colorScheme: sc }); await p.reload(); await p.waitForTimeout(1500);
    const bg = await p.evaluate(() => { const c = document.createElement('canvas').getContext('2d'); c.fillStyle = getComputedStyle(document.body).backgroundColor; c.fillRect(0, 0, 1, 1); return [...c.getImageData(0, 0, 1, 1).data].slice(0, 3); });
    const dark = bg[0] + bg[1] + bg[2] < 300;
    ok('3 as the device, the device ' + sc + ': the page ' + sc, dark === (sc === 'dark'), bg);
  }
  h = await p.evaluate(head);
  ok('3 as the device: a bar colour for each scheme', h.colour.length === 2 && h.colour.every(c => /prefers-color-scheme/.test(c)), h.colour);
  await p.emulateMedia({ colorScheme: 'dark' });

  // 4 one's own wrong choices refused
  ok('4 own look "neon" refused', await prefs({ look: 'neon' }) === 400);
  ok('4 own colours "pink" refused', await prefs({ theme: 'pink' }) === 400);
  // a setting the page would not send, on the server
  const said = otp('--set', 'ui_look=neon');
  ok('4 otp --set ui_look=neon refused', otp('--get', 'ui_look').trim() === 'spectro', said);
  // the account's own: "for you alone" by the page's own buttons, back to "as the server"
  await prefs({ look: 'classic', theme: '' });
  await p.goto(U + '/admin/#settings/look'); await p.reload(); await p.waitForTimeout(2200);
  await p.evaluate(() => { const c = document.querySelectorAll('#look-host .lk-sec')[1]; [...c.querySelectorAll('.lk-card')].find(b => b._look === '').click(); });
  await p.click('#look-save-me'); await p.waitForTimeout(3000);
  h = await p.evaluate(head);
  ok('4 "as the server" for me: Spectro light again (the server\'s)', h.look === 'spectro' && h.theme === 'light' && h.L.own.look === '', h);
  const ck0 = (await ctx.cookies()).filter(c => /^otp_(look|theme)$/.test(c.name) && c.value).map(c => c.name);
  ok('4 "as the server": no cookie of a look kept (the server\'s as it is now before signing in)', !ck0.length, ck0);

  // 5 the account dialog has it too
  await p.click('#me-btn'); await p.waitForTimeout(1200);
  const dlg = await p.evaluate(() => document.querySelectorAll('.lk-compact .lk-card, dialog .lk-card, .modal .lk-card').length);
  ok('5 the account dialog: the three choices', dlg >= 3, dlg);
  await shot('5-account');
  await p.keyboard.press('Escape');

  // 6 Czech
  await prefs({ lang: 'cs' });
  await p.goto(U + '/admin/#settings/look'); await p.reload(); await p.waitForTimeout(2500);
  const cs = await p.evaluate(() => document.getElementById('pane-look').innerText);
  const en = ['How the pages look', 'For everybody', 'For you alone', 'Use it for everybody', 'Use it for me', 'The colours of the Spectro look', 'As the device', 'Appearance'];
  const left = en.filter(w => cs.indexOf(w) >= 0);
  ok('6 Czech: Appearance has no English left', !left.length, left);
  await shot('6-cs-appearance');
  await prefs({ lang: 'en' });

  // 7 signed out: the browser remembers the look for the sign-in page and the enrolment pages
  await prefs({ look: 'spectro', theme: 'dark' });
  await p.reload(); await p.waitForTimeout(1500);
  const ck = (await ctx.cookies()).filter(c => /^otp_(look|theme)$/.test(c.name)).map(c => c.name + '=' + c.value + (c.secure ? ' secure' : ''));
  ok('7 the cookies otp_look / otp_theme set, secure', ck.length === 2 && ck.every(c => / secure$/.test(c)), ck);
  await p.evaluate(async () => { await fetch('?api=logout', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }); });
  await p.goto(U + '/admin/'); await p.waitForTimeout(1200);
  h = await p.evaluate(head);
  ok('7 the sign-in page in the browser\'s look (Spectro dark)', h.look === 'spectro' && h.theme === 'dark', h);
  await shot('7-signin');
  await p.goto(U + '/'); await p.waitForTimeout(1200);
  h = await p.evaluate(head);
  ok('7 the enrolment pages too', h.look === 'spectro' && h.theme === 'dark', h);
  await shot('7-portal');
  // a fresh browser: the server's look
  const ctx2 = await b.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1200, height: 900 } });
  const q = await ctx2.newPage();
  await q.goto(U + '/'); await q.waitForTimeout(1200);
  h = await q.evaluate(head);
  ok('7 a new browser: the server\'s look (Spectro light)', h.look === 'spectro' && h.theme === 'light', h);
  // a forged cookie is not taken
  await ctx2.addCookies([{ name: 'otp_look', value: '"><script>x', url: U }, { name: 'otp_theme', value: 'pink', url: U }]);
  await q.reload(); await q.waitForTimeout(1200);
  h = await q.evaluate(head);
  ok('7 a cookie of no look: the server\'s again, nothing of it on the page', h.look === 'spectro' && h.theme === 'light' && !(await q.content()).includes('<script>x'), h);
  otp('--set', 'ui_look=classic');
  // the daemon takes a setting from the command line within seconds, as every other one
  for (let i = 0; i < 20; i++) { await q.reload(); await q.waitForTimeout(1500); h = await q.evaluate(head); if (h.look === 'classic') break; }
  ok('7 the server back to Classic: the enrolment pages as before', h.look === 'classic' && JSON.stringify(h.sheets) === '["/assets/otp.css"]' && JSON.stringify(h.colour) === '["#0d1117"]', h);
  await ctx2.close();

  ok('8 no script error on any page', !errs.length, errs.slice(0, 6));
  // back as it was
  await p.goto(U + '/admin/');
  await p.fill('input[autocomplete=username]', 'admin');
  await p.fill('input[type=password]', fs.readFileSync('/home/claude/run/adminpw', 'utf8').trim());
  await p.keyboard.press('Enter'); await p.waitForTimeout(2500);
  await prefs({ lang: 'en', look: '', theme: '' });
  otp('--set', 'ui_look=' + (was.look || 'classic')); otp('--set', 'ui_theme=' + (was.theme || 'dark'));
  await b.close();
  console.log('ALL ' + R.filter(x => x).length + '/' + R.length);
  process.exit(R.every(x => x) ? 0 : 1);
})().catch(e => { console.log('FAIL ' + e); process.exit(1); });
