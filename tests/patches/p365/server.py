"""1.0.365: the pages' look - Classic (as before, the default) or Spectro (dark, light, as the
device) - for everyone (Settings -> Appearance) and for each account."""
import sys
P = '/home/claude/build/parts/'


def edit(f, pairs):
    s = open(P + f).read()
    for a, b in pairs:
        assert s.count(a) == 1, (f, a[:70], s.count(a))
        s = s.replace(a, b)
    open(P + f, 'w').write(s)


edit('00_head.py', [
    ("    'ui_lang': 'cs',\n",
     "    'ui_lang': 'cs',\n"
     "    # The pages' look (1.0.365): classic, as they always were, or Spectro; and Spectro's colours.\n"
     "    'ui_look': 'classic',\n"
     "    'ui_theme': 'dark',\n"),
    ("'ui_lang': ('cs', 'en'), ",
     "'ui_lang': ('cs', 'en'), 'ui_look': ('classic', 'spectro'),\n"
     "    'ui_theme': ('dark', 'light', 'system'), "),
    ("    'ui_lang': {'cs': 'Čeština', 'en': 'English'},\n",
     "    'ui_lang': {'cs': 'Čeština', 'en': 'English'},\n"
     "    'ui_look': {'classic': 'Classic', 'spectro': 'Spectro'},\n"
     "    'ui_theme': {'dark': 'dark', 'light': 'light', 'system': 'as the device'},\n"),
    ("    'ui_lang': 'Language of the pages',\n",
     "    'ui_lang': 'Language of the pages',\n"
     "    'ui_look': 'Look of the pages',\n"
     "    'ui_theme': 'Colours of the Spectro look',\n"),
    ("    'ui_lang': 'The language every page opens in until somebody chooses another for '\n"
     "               'themselves.',\n",
     "    'ui_lang': 'The language every page opens in until somebody chooses another for '\n"
     "               'themselves.',\n"
     "    'ui_look': 'How every page looks until somebody chooses another look for themselves: '\n"
     "               'Classic, as the pages always were, or Spectro - flat, calm, a type of its own, '\n"
     "               'dark, light or as the device is set.',\n"
     "    'ui_theme': 'The Spectro look\\'s colours for everybody who has not chosen their own: dark, '\n"
     "                'light, or as each device is set (and changing with it). The Classic look is '\n"
     "                'dark whatever this says.',\n"),
    ("    'about': ['site_name', 'ui_lang', ",
     "    'look': ['ui_look', 'ui_theme'],\n"
     "    'about': ['site_name', 'ui_lang', "),
    ("ONLY_WHEN = {\n",
     "ONLY_WHEN = {\n    'ui_theme': ['ui_look', 'spectro'],\n"),
])

edit('50_storage.py', [
    ("        # The performance meter's looks (1.0.253).\n"
     "        for k, kinds in (('hload', LOAD_LOOKS), ('hpanel', LOAD_PANELS)):\n",
     "        # The pages' look and colours of one's own (1.0.365): '' is as the server says.\n"
     "        for k, kinds in (('look', ('', 'classic', 'spectro')),\n"
     "                         ('theme', ('', 'dark', 'light', 'system'))):\n"
     "            if k in prefs:\n"
     "                if str(prefs[k] if prefs[k] is not None else '') not in kinds:\n"
     "                    raise ValueError('no such %s of the pages: %s' % (k, prefs[k]))\n"
     "                out[k] = str(prefs[k] or '')\n"
     "        # The performance meter's looks (1.0.253).\n"
     "        for k, kinds in (('hload', LOAD_LOOKS), ('hpanel', LOAD_PANELS)):\n"),
])

edit('90_api.py', [
    ("    look = {k: b[k] for k in ('hload', 'hpanel') if k in b}\n",
     "    look = {k: b[k] for k in ('hload', 'hpanel', 'look', 'theme') if k in b}\n"),
    ("    h.store.set_account(acc['name'], prefs=json.dumps(prefs))\n"
     "    # What changed, each choice at most once a minute (1.0.357).\n",
     "    # '' is as the server says (1.0.365): not kept at all.\n"
     "    for k in ('look', 'theme'):\n"
     "        if prefs.get(k, None) == '':\n"
     "            del prefs[k]\n"
     "    h.store.set_account(acc['name'], prefs=json.dumps(prefs))\n"
     "    # What changed, each choice at most once a minute (1.0.357).\n"),
    ("                                                      'hpanel': 'panel of the performance meter'}\n",
     "                                                      'hpanel': 'panel of the performance meter',\n"
     "                                                      'look': 'look of the pages',\n"
     "                                                      'theme': 'colours of the Spectro look'}\n"),
    ("           'lang': CONFIG.get('ui_lang') or 'cs', 'node': node_name(),",
     "           'lang': CONFIG.get('ui_lang') or 'cs', 'node': node_name(),\n"
     "           # the pages' look for everybody (1.0.365): the sign-in pages are drawn in it\n"
     "           'look': CONFIG.get('ui_look') if CONFIG.get('ui_look') in ('classic', 'spectro') else 'classic',\n"
     "           'theme': CONFIG.get('ui_theme') if CONFIG.get('ui_theme') in ('dark', 'light', 'system') else 'dark',"),
])
print('server 365 ok')

edit('90_api.py', [
    ("            'lang': CONFIG.get('ui_lang') or 'cs', 'issuer': CONFIG.get('totp_issuer') or '',",
     "            'lang': CONFIG.get('ui_lang') or 'cs', 'issuer': CONFIG.get('totp_issuer') or '',\n"
     "            'look': CONFIG.get('ui_look') if CONFIG.get('ui_look') in ('classic', 'spectro') else 'classic',\n"
     "            'theme': CONFIG.get('ui_theme') if CONFIG.get('ui_theme') in ('dark', 'light', 'system') else 'dark',"),
])
print('portal info 365 ok')
