# The looks of the pages

Since 1.0.365 the pages (the administration, the enrolment pages, the sign-in pages) come in two
looks. Everything works the same in both: the same buttons, the same pages, the same rights. Only
the stylesheets differ.

| Look | What it is |
|---|---|
| **Classic** (as it comes) | The look the pages have always had: dark, with the system's own face. |
| **Spectro** | The look of the Spectro design system: flat cards, the Zalando Sans face, sentence case. Dark, light, or *as the device* (the device's own light or dark, changing with it). |

## Who chooses

- **For everybody**: Settings → Appearance → *For everybody* (a full administrator only), or on
  the server:

  ```bash
  otp --set ui_look=spectro
  ```
  ```bash
  otp --set ui_theme=light
  ```

  `ui_look` is `classic` or `spectro`; `ui_theme` is `dark`, `light` or `system` and counts only
  for Spectro. Both are ordinary settings: kept in the database (in HA both nodes show the same
  look), and each change is an event, and so goes to the SIEM. A change from the command line
  shows on the pages within a few seconds, as every other setting.
- **For oneself**: Settings → Appearance → *For you alone*, or the account dialog (the name at the
  top right) → *Appearance*. *As the server* follows what is set for everybody. Kept with the
  account, so it holds on every device; each change is an event.

## Before signing in

The sign-in page and the enrolment pages do not know who is looking. A browser that signed in with
a look of its own keeps it in two cookies, `otp_look` and `otp_theme` (nothing secret in them;
`Secure`, `SameSite=Strict`, a year). *As the server* leaves no cookie, so those pages show the
server's look as it is now. A cookie of no known look is ignored.

## The files

- `web/assets/otp.css`, `web/assets/hload.css` - Classic, as before.
- `web/assets/looks/spectro/theme.css` - Spectro's colours, sizes and faces (its tokens).
- `web/assets/looks/spectro/otp.css`, `hload.css` - Spectro's copies of the two stylesheets, on
  the tokens.
- `web/assets/fonts/` - Zalando Sans (SIL OFL 1.1) and Roboto Mono (Apache 2.0), with their
  licences. Served by this server; nothing is loaded from the internet, and the pages'
  Content-Security-Policy allows fonts from this server only.

`install.sh` puts the whole `web/assets` tree in place, folders included. An upgrade from the pages
does the same.

## For those who build the pages

Every rule of a Classic stylesheet has its Spectro counterpart. After a change to a Classic
stylesheet:

```bash
python3 build/tools/look_sync.py
```

brings the change into the Spectro copy (a three-way merge against the last synced Classic in
`build/tools/looks/spectro/base/`), and

```bash
python3 build/tools/ui_lint.py
```

says where a colour, a size or a corner is not on the Spectro tokens. The tests of 1.0.365
(`tests/r365/`) run both and want nothing found.
