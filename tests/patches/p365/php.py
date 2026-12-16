"""1.0.365: the look a page is drawn in - picked, remembered, its stylesheets."""
W = '/home/claude/build/out/otp-1.0.365/web/'


def edit(f, pairs):
    s = open(W + f).read()
    for a, b in pairs:
        assert s.count(a) == 1, (f, a[:70], s.count(a))
        s = s.replace(a, b)
    open(W + f, 'w').write(s)


edit('otp-page.php', [
    ("""/** Answer `?api=lang` - one language's texts as a script - and stop. */""",
     """/* ---- the look (1.0.365) -----------------------------------------------------
   Classic - the pages as they always were, and the default - or Spectro (the Spectro design
   system's, from acme 1.0.195): flat, its own type, and its colours dark, light or as the device.
   The person's own choice, then this browser's (the cookies of the last sign-in in it - the
   sign-in pages and the enrolment pages are drawn before anybody is known), then the server's
   (Settings → Appearance). Each of the two on its own: a look of one's own, the server's colours. */
const OTP_LOOKS = ['classic', 'spectro'];
const OTP_THEMES = ['dark', 'light', 'system'];

function otp_look_pick(?array $me, $server): array
{
    $server = is_array($server) ? $server : [];
    /* The account's choices can come as an object (an empty one): never read as an array then. */
    $prefs = ($me && isset($me['prefs']) && is_array($me['prefs'])) ? $me['prefs'] : [];
    $out = [];
    foreach (['look' => OTP_LOOKS, 'theme' => OTP_THEMES] as $k => $ok) {
        $want = (string) ($prefs[$k] ?? '');
        if ($want === '' && !$me) {
            $want = (string) ($_COOKIE['otp_' . $k] ?? '');
        }
        if (!in_array($want, $ok, true)) {
            $want = (string) ($server[$k] ?? '');
        }
        $out[$k] = in_array($want, $ok, true) ? $want : $ok[0];
    }
    return $out;
}

/** This browser's cookies kept in step with a signed-in person's look, so the pages drawn before
    anybody signs in come in it too. Nothing secret in them. */
function otp_look_remember(?array $me, array $look): void
{
    if (!$me) {
        return;
    }
    foreach ($look as $k => $v) {
        if (($_COOKIE['otp_' . $k] ?? '') !== $v) {
            setcookie('otp_' . $k, $v, ['expires' => time() + 365 * 86400, 'path' => '/',
                      'secure' => otp_https(), 'httponly' => false, 'samesite' => 'Strict']);
        }
    }
}

/** Where a stylesheet of the pages is for a look: Spectro's own copy (assets/looks/spectro/,
    build/tools/look_sync.py keeps it in step); the Classic look's, or one Spectro has no copy of,
    the one in assets/ - as before. */
function otp_css(string $file, string $look, string $base = '/'): string
{
    $rel = 'assets/' . $file;
    if ($look === 'spectro' && is_file(__DIR__ . '/assets/looks/spectro/' . $file)) {
        $rel = 'assets/looks/spectro/' . $file;
    }
    return $base . $rel . '?v=' . OTP_VERSION . '-' . (int) @filemtime(__DIR__ . '/' . $rel);
}

/** The attributes of <html> for a look: the stylesheets ask for them. */
function otp_look_attrs(array $look): string
{
    return ' data-look="' . h($look['look'] ?? 'classic') . '" data-theme="' . h($look['theme'] ?? 'dark') . '"';
}

/** Answer `?api=lang` - one language's texts as a script - and stop. */"""),
    ("""function otp_head(string $title, string $lang, bool $load, string $nonce, string $base,
                  string $short = 'otp'): void
{
    $langs = otp_langs();""",
     """function otp_head(string $title, string $lang, bool $load, string $nonce, string $base,
                  string $short = 'otp', array $look = ['look' => 'classic', 'theme' => 'dark']): void
{
    $spectro = ($look['look'] ?? '') === 'spectro';
    $langs = otp_langs();"""),
    ("""    echo '<meta name="theme-color" content="#0d1117">' . "\\n";
""",
     """    if (!$spectro) {
        echo '<meta name="theme-color" content="#0d1117">' . "\\n";
    } else {
        // the browser's own bar in the colour of a Spectro card, light and dark (1.0.365)
        $chrome = ['dark' => '#1c2024', 'light' => '#f6f9fb'];
        if (($look['theme'] ?? '') === 'system') {
            foreach ($chrome as $scheme => $hex) {
                echo '<meta name="theme-color" media="(prefers-color-scheme: ' . $scheme . ')" content="'
                   . $hex . '">' . "\\n";
            }
        } else {
            echo '<meta name="theme-color" content="' . $chrome[($look['theme'] ?? '') === 'light' ? 'light' : 'dark']
               . '">' . "\\n";
        }
    }
"""),
    ("""    echo '<link rel="stylesheet" nonce="' . h($nonce) . '" href="' . h($base) . 'assets/otp.css?v='
       . h($v) . '">' . "\\n";
}""",
     """    if (!$spectro) {
        echo '<link rel="stylesheet" nonce="' . h($nonce) . '" href="' . h($base) . 'assets/otp.css?v='
           . h($v) . '">' . "\\n";
    } else {
        // its tokens first (1.0.365): every rule after them names its colours by them
        echo '<link rel="stylesheet" nonce="' . h($nonce) . '" href="'
           . h(otp_css('looks/spectro/theme.css', 'classic', $base)) . '">' . "\\n";
        echo '<link rel="stylesheet" nonce="' . h($nonce) . '" href="'
           . h(otp_css('otp.css', 'spectro', $base)) . '">' . "\\n";
    }
    // what the scripts draw by (the chart's colours) and Settings → Appearance read (1.0.365)
    echo '<script nonce="' . h($nonce) . '">window.OTP_LOOK = '
       . json_encode(['look' => $look['look'] ?? 'classic', 'theme' => $look['theme'] ?? 'dark']) . ";</script>\\n";
}"""),
])

edit('admin/index.php', [
    ("""    $keep = ['lang' => (string) ($health['lang'] ?? 'cs'), 'database' => ['ok' => true],
             'users' => 1];""",
     """    $keep = ['lang' => (string) ($health['lang'] ?? 'cs'), 'database' => ['ok' => true],
             'users' => 1];
    /* The look for everybody (1.0.365): what the sign-in page is drawn in - nothing more. */
    foreach (['look', 'theme'] as $k) {
        if (is_array($health) && isset($health[$k])) $keep[$k] = (string) $health[$k];
    }"""),
    ("""if ($me && !$pv_boot && ($_COOKIE['otp_lang'] ?? '') !== $lang) {""",
     """/* The look (1.0.365): the person's own, this browser's, the server's. */
$look    = otp_look_pick(is_array($me) ? $me : null, is_array($health) ? $health : []);
if (is_array($me) && !$pv_boot) {
    otp_look_remember($me, $look);
}
if ($me && !$pv_boot && ($_COOKIE['otp_lang'] ?? '') !== $lang) {"""),
    ("""<html lang="<?= h($lang) ?>" class="app-shell-root<?= $load ? ' i18n-wait' : '' ?>">
<head>
<?php otp_head($title, $lang, $load, $nonce, '/', $site !== '' ? $site : 'otp'); ?>
<link rel="stylesheet" nonce="<?= h($nonce) ?>" href="/assets/hload.css?v=<?= h(OTP_VERSION) ?>">""",
     """<html lang="<?= h($lang) ?>" class="app-shell-root<?= $load ? ' i18n-wait' : '' ?>"<?= otp_look_attrs($look) ?>>
<head>
<?php otp_head($title, $lang, $load, $nonce, '/', $site !== '' ? $site : 'otp', $look); ?>
<?php if ($look['look'] === 'classic'): ?>
<link rel="stylesheet" nonce="<?= h($nonce) ?>" href="/assets/hload.css?v=<?= h(OTP_VERSION) ?>">
<?php else: ?>
<link rel="stylesheet" nonce="<?= h($nonce) ?>" href="<?= h(otp_css('hload.css', $look['look'])) ?>">
<?php endif; ?>"""),
])

edit('index.php', [
    ("""$lang = otp_lang_pick(null, (string) ($info['lang'] ?? 'cs'));""",
     """$lang = otp_lang_pick(null, (string) ($info['lang'] ?? 'cs'));
/* The look (1.0.365): nobody here has an account of the pages - this browser's, then the server's. */
$look = otp_look_pick(null, is_array($info) ? $info : []);"""),
    ("""<html lang="<?= h($lang) ?>" class="app-shell-root<?= $load ? ' i18n-wait' : '' ?>">
<head>
<?php otp_head($title, $lang, $load, $nonce, '/', $title_ours ? 'OTP' : $title); ?>""",
     """<html lang="<?= h($lang) ?>" class="app-shell-root<?= $load ? ' i18n-wait' : '' ?>"<?= otp_look_attrs($look) ?>>
<head>
<?php otp_head($title, $lang, $load, $nonce, '/', $title_ours ? 'OTP' : $title, $look); ?>"""),
])
print('php 365 ok')
