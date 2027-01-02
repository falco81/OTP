"""1.0.380 web: every setting the server keeps as many lines (SETTING_TALL) is a box of many lines on
the page - a one-line field dropped the line breaks of a certificate pasted in.
python3 web.py <out/otp-VER/web>"""
import sys, pathlib
W = pathlib.Path(sys.argv[1])
p = W / 'assets/admin.js'
s = p.read_text()
a = """var TALL = {portal_help: 1, portal_groups: 1, sms_body: 1, sms_headers: 1, isemon_targets: 1, admin_group_full: 1,
            admin_group_token: 1, admin_group_readonly: 1};"""
assert s.count(a) == 1
s = s.replace(a, """/* As the server's SETTING_TALL (1.0.380): a certificate in a one-line field lost its line breaks -
   the browser drops them from an <input> - and TLS could not read it. */
var TALL = {portal_help: 1, portal_groups: 1, sms_body: 1, sms_headers: 1, isemon_targets: 1, admin_group_full: 1,
            admin_group_token: 1, admin_group_readonly: 1, isemon_ca: 1, siem_ca: 1, acme_ca_pem: 1, mail_ca: 1};
var TALL_PEM = {isemon_ca: 1, siem_ca: 1, acme_ca_pem: 1, mail_ca: 1};""")
a = """    input = el('textarea');
    input.value = s.value === null || s.value === undefined ? '' : String(s.value);
    input.rows = s.key === 'portal_help' ? 6 : 2;"""
assert s.count(a) == 1
s = s.replace(a, """    input = el('textarea');
    input.value = s.value === null || s.value === undefined ? '' : String(s.value);
    input.rows = s.key === 'portal_help' ? 6 : (TALL_PEM[s.key] ? 5 : 2);
    if (TALL_PEM[s.key]) {
      input.classList.add('mono');
      input.spellcheck = false;
      input.placeholder = '-----BEGIN CERTIFICATE-----';
    }""")
p.write_text(s)
print('web 380 ok')
