"""1.0.356 (web, OUTDIR): the role switch "See a new token when making it" - the Roles pane, the dialog that
makes a token (by mail only where the role does not see it) and what it shows when made."""
import sys, pathlib
OUT = pathlib.Path(sys.argv[1])


def edit(path, pairs):
    p = pathlib.Path(path)
    s = p.read_text()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (str(p), n, a[:90])
        s = s.replace(a, b)
    p.write_text(s)


edit(OUT / 'web/assets/admin.js', [
("""  'tok.qr': ['See the QR code and key', 'What the phone scans - a new key waiting too. Every look is an event.', 'key'],""",
 """  'tok.made': ['See a new token when making it', 'Its QR code, key and recovery codes on the screen, once - on, as before. Off: the token goes to its owner by mail only.', 'token'],
  'tok.qr': ['See the QR code and key', 'What the phone scans - a new key waiting too. Every look is an event.', 'key'],"""),
("""'Each of these hands a way to sign somebody in over. Off, as before: a full administrator\\'s alone. Every use is written down as an event.'""",
 """'Each of these hands a way to sign somebody in over. Off, as before: a full administrator\\'s alone - but the first, a token one makes, shown as it always was. Every use is written down as an event.'"""),
("""      nk.appendChild(el('span', '', 'Showing keys is switched off on Settings - The tokens: these do nothing now - a full administrator does not see them either.'));""",
 """      nk.appendChild(el('span', '', 'Showing keys is switched off on Settings - The tokens: these do nothing now - a full administrator does not see them either. A token one makes is shown all the same, where the first allows it.'));"""),
# the dialog
("""    if (off) send._input.disabled = true;
    var mobile = '', dirMail = '', looked = false, destByHand = false;""",
 """    if (off) send._input.disabled = true;
    /* A role that does not see a new token (1.0.356): it goes to its owner by mail, or is not made. */
    var seeNew = rbacKey('tok.made');
    if (!seeNew) {
      send._input.checked = true;
      send._input.disabled = true;
      var mo = el('p', 'note ' + (off ? 'bad' : 'warn') + ' small', off
        ? 'Your role does not see a new token\\'s QR code, and sending mail is switched off - a full administrator makes it.'
        : 'Your role does not see a new token\\'s QR code or key: it goes to its owner by mail, and is shown nowhere here.');
      mo.id = 'tk-made-mail';
      sec2.insertBefore(mo, g2);
    }
    var mobile = '', dirMail = '', looked = false, destByHand = false;"""),
("""      if (mail && !off && !send._get()) { send._input.checked = true; autoSend = true; paint(); }""",
 """      if (mail && !off && !send._get()) { send._input.checked = true; autoSend = seeNew; paint(); }"""),
("""      if (send._get() && !addr.value.trim()) { said.className = 'said bad'; said.textContent = 'a mail address to send it to'; return; }""",
 """      if (!seeNew && off) { said.className = 'said bad'; said.textContent = 'sending mail is switched off - your role makes a token only to go by mail'; return; }
      if (send._get() && !addr.value.trim()) { said.className = 'said bad'; said.textContent = 'a mail address to send it to'; return; }"""),
# what is shown once made
("""    var grid = el('div', 'enrol');
    var qr = el('div', 'qrbox');
    var img = el('img'); img.src = made.qr; img.alt = 'QR code';""",
 """    if (made.hidden) {
      /* Not shown to this role (1.0.356): the mail has it. */
      var hn = el('p', 'note', 'Its QR code, key and recovery codes are not shown here - your role sends a new token to its owner by mail only.');
      hn.id = 'tk-made-hidden';
      body.appendChild(hn);
      return;
    }
    var grid = el('div', 'enrol');
    var qr = el('div', 'qrbox');
    var img = el('img'); img.src = made.qr; img.alt = 'QR code';"""),
("""  }, [{words: 'Print', icon: 'download', go: printModal}, {words: 'Close', close: true}], 'medium');
}

/** Make a token - or replace one""",
 """  }, (made.hidden ? [] : [{words: 'Print', icon: 'download', go: printModal}]).concat([{words: 'Close', close: true}]), 'medium');
}

/** Make a token - or replace one"""),
("""    if ((made.scratch || []).length) {
      body.appendChild(el('h3', 'peek-h', 'Recovery codes'));""",
 """    if (made.hidden) body.appendChild(el('p', 'note', 'Its recovery codes are not shown to your role: somebody who may see them makes new ones when they are needed.'));
    if ((made.scratch || []).length) {
      body.appendChild(el('h3', 'peek-h', 'Recovery codes'));"""),
])
