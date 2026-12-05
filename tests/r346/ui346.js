// ui346.js - Settings - Roles with the keys of tokens and what of a token is seen, saved with the one save bar,
// and a token administrator given the QR code and the code now, not the note - in a browser.
// node ui345.js SHOTDIR
const { chromium } = require('playwright');
const fs = require('fs');
const { execFileSync } = require('child_process');
const SHOT = process.argv[2] || '/tmp';
const R = [];
function ok(w, c, more) { R.push(!!c); console.log((c ? 'ok   ' : 'FAIL ') + w + (c || !more ? '' : ' (' + String(more).slice(0, 300) + ')')); }
const seed = s => execFileSync('python3', [__dirname + '/../r345/ui_seed.py', s]).toString();
const sleep = ms => new Promise(r => setTimeout(r, ms));

async function signIn(b, lang, width, who, pwFile) {
  const ctx = await b.newContext({ ignoreHTTPSErrors: true, viewport: { width, height: 1000 }, deviceScaleFactor: width > 500 ? 1 : 2 });
  await ctx.addCookies([{ name: 'otp_lang', value: lang, domain: '127.0.0.1', path: '/' }]);
  const p = await ctx.newPage();
  p.errs = [];
  p.on('pageerror', e => p.errs.push(String(e)));
  await p.goto('https://127.0.0.1/admin/');
  await p.fill('input[autocomplete=username]', who);
  await p.fill('input[type=password]', fs.readFileSync(pwFile, 'utf8').trim());
  await p.keyboard.press('Enter');
  await p.waitForTimeout(2500);
  await p.evaluate(async (l) => { await fetch('?api=prefs', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({lang: l})}); }, lang);
  return [ctx, p];
}

(async () => {
  const b = await chromium.launch();
  try {
    for (const [lang, width] of [['en', 1600], ['cs', 1600], ['cs', 390]]) {
      const tag = lang + '@' + width + ': ';
      const big = width > 500;
      seed('up');
      await sleep(5500);                                      // the daemon's 5 s memory of the roles
      // ---- a full administrator sets the roles ----
      let [ctx, p] = await signIn(b, lang, width, 'admin', '/home/claude/run/adminpw');
      await p.goto('https://127.0.0.1/admin/#settings/roles');
      await p.reload();
      await p.waitForTimeout(3000);
      ok(tag + 'the Roles pane is shown', await p.locator('#pane-roles').isVisible());
      ok(tag + 'drawn', await p.locator('.rbac-pane').count() === 1);
      ok(tag + 'two roles to choose', await p.locator('.rbac-role').count() === 2);
      ok(tag + 'six ready-made for a token administrator', await p.locator('.rbac-preset').count() === 6, await p.locator('.rbac-preset').count());
      ok(tag + '"Everything" chosen, as before', await p.locator('.rbac-preset.on').count() === 1 && (await p.locator('.rbac-preset').first().getAttribute('class')).includes(' on'));
      ok(tag + '32 switches, the 7 keys off as before', await p.locator('.rbac-row').count() === 32 && await p.locator('.rbac-row.on').count() === 25
         && await p.locator('.rbac-row.key.on').count() === 0, [await p.locator('.rbac-row').count(), await p.locator('.rbac-row.on').count()]);
      ok(tag + 'four cards: seen, of a token, done, the keys', await p.locator('.rbac-grp').count() === 4 && await p.locator('.rbac-g-key').count() === 1);
      ok(tag + 'the save bar out of the way until a change', !await p.locator('#save-bar').isVisible());
      if (lang === 'cs') {
        const t = await p.locator('#pane-roles').innerText();
        ok(tag + 'in Czech', t.includes('Připravené sady') && t.includes('Co vidí u tokenu') && t.includes('Klíče tokenů') && t.includes('Skoro nic') && t.includes('Čí tokeny') && !t.includes('Ready-made'), t.slice(0, 200));
      }
      const pw = await p.evaluate(() => document.documentElement.scrollWidth);
      ok(tag + 'nothing wider than the window', pw <= width + 1, pw);
      await p.screenshot({ path: SHOT + '/roles-' + lang + '-' + width + '.png', fullPage: true });
      // Help desk, and only @ui.test
      await p.locator('.rbac-preset').nth(2).click();
      await p.waitForTimeout(300);
      ok(tag + 'Help desk chosen', (await p.locator('.rbac-preset').nth(2).getAttribute('class')).includes(' on'));
      ok(tag + 'the changed ones marked', await p.locator('.rbac-row.changed').count() === 6, await p.locator('.rbac-row.changed').count());
      // the QR code and the code now given, the note not seen
      for (const id of ['#rbac-w-tok-qr', '#rbac-w-tok-code', '#rbac-w-view-note']) { await p.locator(id).click(); await p.waitForTimeout(250); }
      ok(tag + 'switched one by one: your own', await p.locator('.rbac-preset.custom').count() === 1 && await p.locator('.rbac-row.changed').count() === 9, await p.locator('.rbac-row.changed').count());
      ok(tag + 'the keys given marked', await p.locator('.rbac-row.key.on').count() === 2);
      await p.locator('.rbac-seg-b').nth(1).click();
      await p.waitForTimeout(300);
      const inp = p.locator('.rbac-chip-in');
      if (await p.locator('.rbac-chip.on').count()) {
        for (let i = await p.locator('.rbac-chip.on').count(); i > 0; i--) { await p.locator('.rbac-chip.on .rbac-chip-x').first().click(); await p.waitForTimeout(150); }
        if (!await p.locator('.rbac-chip-in').count()) { await p.locator('.rbac-seg-b').nth(1).click(); await p.waitForTimeout(200); }
      }
      await p.locator('.rbac-chip-in').fill('ui.test');
      await p.locator('.rbac-chip-in').press('Enter');
      await p.waitForTimeout(300);
      ok(tag + 'the domain a chip', await p.locator('.rbac-chip.on').count() === 1 && (await p.locator('.rbac-chip.on').innerText()).includes('@ui.test'));
      ok(tag + 'the preview: Settings not shown', (await p.locator('.rbac-tab.off').allInnerTexts()).length >= 1);
      ok(tag + 'the one save bar, as every pane', await p.locator('#save-bar').isVisible() && /1/.test(await p.locator('#set-said').innerText()));
      const bb = await p.locator('#set-save').boundingBox(), sb = await p.locator('#save-bar').boundingBox();
      ok(tag + '...its buttons on the left', bb && sb && bb.x - sb.x < 60, [bb && bb.x, sb && sb.x]);
      if (big) await p.screenshot({ path: SHOT + '/roles-changed-' + lang + '-' + width + '.png' });
      await p.locator('#set-save').click();
      await p.waitForTimeout(600);
      ok(tag + 'asked first, saying what changes', await p.locator('.rbac-diff .rbac-d').count() === 10, await p.locator('.rbac-diff .rbac-d').count());
      await p.screenshot({ path: SHOT + '/roles-save-' + lang + '-' + width + '.png' });
      await p.locator('.modal button.primary, dialog button.primary').last().click();
      await p.waitForTimeout(1500);
      ok(tag + 'saved: the bar out of the way again', !await p.locator('#save-bar').isVisible() && !(await p.locator('#set-said').innerText()).trim());
      ok(tag + 'saved: who and when', (await p.locator('.rbac-said').innerText()).includes('admin'));
      // the read-only role
      await p.locator('.rbac-role').nth(1).click();
      await p.waitForTimeout(300);
      ok(tag + 'four ready-made for a reader', await p.locator('.rbac-preset').count() === 4);
      ok(tag + 'a reader: what they see, and of a token - no keys', await p.locator('.rbac-row').count() === 13 && await p.locator('.rbac-g-key').count() === 0);
      ok(tag + 'no domains for a reader', await p.locator('.rbac-scope').count() === 0);
      ok(tag + 'no errors on the page', !p.errs.length, p.errs.join(' | '));
      await ctx.close();
      await sleep(5500);
      // ---- the token administrator, narrowed ----
      [ctx, p] = await signIn(b, lang, width, 'ui345-tok', '/home/claude/run/ui345pw');
      await p.goto('https://127.0.0.1/admin/#tokens');
      await p.reload();
      await p.waitForTimeout(3000);
      const vis = async t => await p.locator('.tabs button[data-tab="' + t + '"]').isVisible();
      if (big) {
        ok(tag + 'tokenadmin: the Settings tab not shown', !await vis('settings'));
        ok(tag + 'tokenadmin: the Tokens and the Log shown', await vis('tokens') && await vis('requests'));
      } else {
        ok(tag + 'tokenadmin: the Settings tab not in the page', await p.locator('.tabs button[data-tab="settings"]').evaluate(e => e.hidden));
      }
      await p.fill('#tk-q', 'ui345');
      await p.waitForTimeout(1500);
      const rows = p.locator('#tk-table tbody tr');
      ok(tag + 'tokenadmin: every token still seen (other domains too)', await rows.count() === 6, await rows.count());
      // the menu on a token
      await rows.nth(0).click({ button: 'right' });
      await p.waitForTimeout(400);
      const menu = p.locator('.tk-menu');
      const offTexts = await menu.locator('.tk-mi.off, .tk-mi[disabled], .tk-mi[aria-disabled=true]').allInnerTexts();
      ok(tag + 'tokenadmin: the menu says the role may not take it away', offTexts.some(x => /may not|nesmí/.test(x)), JSON.stringify(offTexts));
      ok(tag + 'tokenadmin: the menu offers the QR code (given)', /QR/.test(await menu.innerText()));
      if (big) await p.screenshot({ path: SHOT + '/tokadmin-menu-' + lang + '.png' });
      await p.keyboard.press('Escape');
      // choosing: many at once switched off for the role
      const cbs = p.locator('#tk-table tbody input.tk-cb');
      ok(tag + 'tokenadmin: nothing to choose with, many at once is off', await cbs.count() === 0 || await p.evaluate(() => {
        var bar = document.querySelector('.tk-selbar'); return !bar || !bar.querySelector('button.danger');
      }));
      // a token of another domain refused by the server
      const r = await p.evaluate(async () => {
        const x = await fetch('?api=token', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({action: 'disable', name: 'ui345-05@other.test'})});
        return [x.status, await x.text()];
      });
      ok(tag + 'tokenadmin: a token of another domain refused', r[0] === 403 && /ui\.test/.test(r[1]), r.join(' '));
      const r2 = await p.evaluate(async () => {
        const x = await fetch('?api=token', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({action: 'disable', name: 'ui345-01@ui.test'})});
        return [x.status, await x.text()];
      });
      ok(tag + 'tokenadmin: its own domain switched off', r2[0] === 200, r2.join(' '));
      const r3 = await p.evaluate(async () => {
        const x = await fetch('?api=events'); return x.status;
      });
      ok(tag + 'tokenadmin: the events still answered (Help desk sees them)', r3 === 200, r3);
      const r4 = await p.evaluate(async () => { const x = await fetch('?api=settings'); return x.status; });
      ok(tag + 'tokenadmin: the settings refused', r4 === 403, r4);
      // a token's window: Take away greyed out with the lock (a token still waiting has it)
      const openTok = async n => {
        await p.locator('#tk-table tbody tr', { hasText: n }).first().click();
        await p.waitForTimeout(1500);
      };
      await openTok('ui345-01@ui.test');
      ok(tag + 'tokenadmin: the code now offered (given)', await p.locator('.tw-code').count() === 1);
      ok(tag + 'tokenadmin: the QR code offered (given)', await p.locator('.modal button, #modal button', { hasText: /^(Show|Zobrazit)$/ }).count() >= 1);
      ok(tag + 'tokenadmin: told the note is not seen', /note|Poznámka/i.test(await p.locator('.rbac-hid').innerText().catch(() => '')));
      if (big) await p.screenshot({ path: SHOT + '/tokadmin-keys-' + lang + '.png' });
      await p.locator('.tw-code').click();
      await p.waitForTimeout(1200);
      ok(tag + 'tokenadmin: the code now shown', /\d{3}\s?\d{3}/.test(await p.locator('.tw-code').innerText()), await p.locator('.tw-code').innerText());
      await p.keyboard.press('Escape');
      await p.waitForTimeout(500);
      if (await p.locator('#modal').isVisible()) { await p.evaluate(() => closeModal()); await p.waitForTimeout(400); }
      await openTok('ui345-04@ui.test');
      let locked = p.locator('button.rbac-no');
      const lt = await locked.allInnerTexts();
      ok(tag + 'tokenadmin: Take away greyed out with its lock', lt.length === 1 && /Take|Odebrat/.test(lt[0]), lt);
      ok(tag + 'tokenadmin: the note not seen - not there to write over', !/Note|Poznámka/.test(await p.locator('.tokwin .tw-grid').innerText()));
      if (await locked.count()) {
        const t = await locked.first().evaluate(e => [e.getAttribute('title'), e._explainHtml, e.getAttribute('aria-label')].filter(Boolean).join(' | '));
        ok(tag + 'tokenadmin: and says why', /Roles|Role/.test(t || ''), t);
      }
      if (big) await p.screenshot({ path: SHOT + '/tokadmin-pending-' + lang + '.png' });
      await p.keyboard.press('Escape');
      await p.waitForTimeout(500);
      if (await p.locator('#modal').isVisible()) { await p.evaluate(() => closeModal()); await p.waitForTimeout(400); }
      // a token of another domain: its buttons greyed out, saying whose it looks after
      await openTok('ui345-05@other.test');
      locked = p.locator('button.rbac-no');
      ok(tag + 'tokenadmin: another domain - its buttons greyed out', await locked.count() >= 3, await locked.allInnerTexts());
      ok(tag + 'tokenadmin: another domain - no code now, no QR code', await p.locator('.tw-code').count() === 0);
      if (await locked.count()) {
        const t = await locked.first().evaluate(e => [e.getAttribute('title'), e._explainHtml, e.getAttribute('aria-label')].filter(Boolean).join(' | '));
        ok(tag + 'tokenadmin: and names the domain looked after', (t || '').includes('@ui.test'), t);
      }
      if (big) await p.screenshot({ path: SHOT + '/tokadmin-token-' + lang + '.png' });
      ok(tag + 'tokenadmin: no errors on the page', !p.errs.length, p.errs.join(' | '));
      await ctx.close();
    }
  } catch (e) {
    ok('the test ran through', false, e.stack);
  } finally {
    seed('down');
    await b.close();
  }
  const n = R.filter(x => x).length;
  console.log('ALL ' + n + ' / ' + R.length);
})();
