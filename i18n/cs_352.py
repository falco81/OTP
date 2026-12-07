# 1.0.352: the directory report; Look now turning; the look at the accounts switched on and off.
S352 = {
    # settings: labels
    'A directory report by mail': 'Report adresáře mailem',
    'Password expiring within (days)': 'Heslo vyprší do (dní)',
    'Account expiring within (days)': 'Účet vyprší do (dní)',
    'Tokens not used for (days)': 'Tokeny nepoužité (dní)',
    'Accounts not looked at': 'Neověřené účty',
    'Not sent when all is well': 'Neposílat, když je vše v pořádku',
    "Look at the owners' accounts in the directory by itself": 'Ověřovat účty vlastníků v adresáři samočinně',
    # settings: help
    'A report by mail of the accounts in the directory (Active Directory, LDAP) that own a token and are not as they should be: gone from the directory while the token is still here, switched off, locked out, the password or the account expired or about to, the tokens not used for long, the accounts that could not be looked at. As they are at the time it is made - from what the background look at the accounts found (Tokens, every few hours as set there). Its own addresses, schedule and contents below. One node of a cluster sends it.':
        'Report mailem o účtech v adresáři (Active Directory, LDAP), které mají token a nejsou v pořádku: zmizely z adresáře, ale token tu zůstal, jsou vypnuté, zamčené, vypršelo jim heslo nebo účet, nebo brzy vyprší, tokeny dlouho nepoužité, účty, které se nepodařilo ověřit. Stav v okamžiku vytvoření – podle toho, co zjistilo ověřování účtů na pozadí (Tokeny, každých několik hodin podle nastavení tam). Vlastní adresy, plán a obsah níže. V clusteru ho posílá jeden uzel.',
    'Addresses, separated by commas - the people who look after the accounts. Empty: the ones the report goes to, else the alerts’.':
        'Adresy oddělené čárkami – lidé, kteří se o účty starají. Prázdné: adresy reportu, jinak upozornění.',
    'A day, a week or a month - each one says how the accounts are then, and marks what is new since the one before.':
        'Den, týden nebo měsíc – každý report říká, jak na tom účty právě jsou, a označí, co je nového od předchozího.',
    'The day a weekly directory report goes.': 'Den, kdy odchází týdenní report adresáře.',
    'The account is no longer in the directory - deleted or renamed - but its token is still here.':
        'Účet už v adresáři není – byl smazán nebo přejmenován – ale jeho token tu stále je.',
    'The account is switched off in the directory.': 'Účet je v adresáři vypnutý.',
    'The directory has locked the account out (too many wrong passwords).': 'Adresář účet zamkl (příliš mnoho špatných hesel).',
    'The account’s password has expired - a sign-in with it fails until it is changed.':
        'Heslo účtu vypršelo – přihlášení s ním selže, dokud se nezmění.',
    'The account itself has expired (accountExpires).': 'Vypršel samotný účet (accountExpires).',
    'The password expires within so many days (Active Directory’s msDS-UserPasswordExpiryTimeComputed). 0: not in the report.':
        'Heslo vyprší do tolika dní (msDS-UserPasswordExpiryTimeComputed v Active Directory). 0: v reportu není.',
    'The account expires within so many days. 0: not in the report.': 'Účet vyprší do tolika dní. 0: v reportu není.',
    'Tokens not used to sign in for so many days, or never since they were made - whether or not their realm has a directory. 0: not in the report.':
        'Tokeny nepoužité k přihlášení tolik dní, nebo vůbec od vytvoření – ať má jejich realm adresář, nebo ne. 0: v reportu není.',
    'Tokens of a realm with a directory whose owner could not be looked at, or not lately - a directory that did not answer, or the look switched off.':
        'Tokeny realmu s adresářem, jejichž vlastníka se nepodařilo ověřit, nebo už dlouho ne – adresář neodpověděl, nebo je ověřování vypnuté.',
    'On: when none of the above holds an account, the report is not sent. Off: it goes all the same and says all is well.':
        'Zapnuto: když žádná z částí výše nezahrnuje žádný účet, report se nepošle. Vypnuto: pošle se i tak a řekne, že je vše v pořádku.',
    "On: each token's owner is looked up in the directory of their realm in the background, every so many hours as set below. Off: only when Look now is pressed on the Tokens page - the flags, the filters and the directory report then say what that last look found.":
        'Zapnuto: vlastník každého tokenu se na pozadí vyhledá v adresáři své realmy, každých tolik hodin, kolik je nastaveno níže. Vypnuto: jen po stisku Ověřit teď na stránce Tokeny – příznaky, filtry i report adresáře pak říkají, co zjistilo poslední ověření.',
    # the pane
    'The directory report': 'Report adresáře',
    'It goes every day.': 'Posílá se každý den.',
    'It goes every week.': 'Posílá se každý týden.',
    'It goes every month.': 'Posílá se každý měsíc.',
    'This one went.': 'Tento už odešel.',
    'It goes to': 'Posílá se na',
    'No address to send it to yet.': 'Zatím není adresa, kam ho poslat.',
    'Off - switch on A directory report by mail in the settings below, and choose what goes in it. Looking at it here works all the same.':
        'Vypnuto – zapněte Report adresáře mailem v nastavení níže a vyberte, co v něm má být. Prohlédnout si ho tady jde i tak.',
    "The owners' accounts are not looked at by themselves - the report says what the last Look now found.":
        'Účty vlastníků se samočinně neověřují – report říká, co zjistilo poslední Ověřit teď.',
    'Settings → Tokens': 'Nastavení → Tokeny',
    'The directory report as the mail will look, with the accounts as they are now - nothing is sent.':
        'Report adresáře tak, jak bude vypadat v mailu, s účty v dnešním stavu – nic se neposílá.',
    'Send the directory report': 'Poslat report adresáře',
    'directory report': 'report adresáře',
    'How often, or not by itself at all - Settings → Tokens': 'Jak často, nebo vůbec ne samočinně – Nastavení → Tokeny',
    "The owners' accounts were looked at": 'Účty vlastníků jsou ověřené',
    # the API
    "no address to send the directory report to - Send it to, or the report's or the alerts' addresses":
        'není adresa, kam report adresáře poslat – Poslat na, nebo adresy reportu či upozornění',
}
P352 = {
    'The directory report goes now to {0}.': 'Report adresáře teď odejde na {0}.',
    'the directory report went to {0}': 'report adresáře odešel na {0}',
    '{0} sent the directory report to {1}': '{0} poslal(a) report adresáře na {1}',
    '{0} sent the directory report to {1} - it did not go: {2}': '{0} poslal(a) report adresáře na {1} – neodešel: {2}',
}
