<?php
/**
 * otp-page.php — what both pages share: the headers, the languages, the head.
 *
 * Included by index.php (the enrolment pages) and admin/index.php (the
 * administration pages), never a page of its own. Everything here is how
 * isemon's dashboard draws itself, so that the two look and behave alike:
 * one nonce per page in the Content-Security-Policy, nothing loaded from
 * anywhere but this server, and the words swapped into the chosen language
 * before the browser paints them.
 */
declare(strict_types=1);

if (PHP_SAPI !== 'cli' && isset($_SERVER['SCRIPT_FILENAME'])
        && realpath((string) $_SERVER['SCRIPT_FILENAME']) === realpath(__FILE__)) {
    http_response_code(404);
    exit;
}

const OTP_VERSION = '1.0.368';
const OTP_LANG_CODE = '/^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$/';

header('Cache-Control: no-cache, no-store, must-revalidate');
header('Pragma: no-cache');
header('X-Content-Type-Options: nosniff');
header('Referrer-Policy: no-referrer');

/* The address bar, as it was typed. nginx counts sign-in attempts by looking
   for api=login in it, and PHP takes the last of two `api=` or decodes `%61pi`
   into `api` where nginx does not; a request written so that the two read it
   differently is nobody's, and is refused before either page looks at it. */
$otp_query = (string) ($_SERVER['QUERY_STRING'] ?? '');
if (substr_count($otp_query, 'api=') > 1 || preg_match('/(^|&)[^=&]*%/', $otp_query)
    // ...nor in its value (1.0.33): api=lo%67in is login to PHP and not to
    // nginx, which then counted no sign-in attempt at all. No endpoint name
    // has anything to escape.
    || preg_match('/(^|&)api=[^&]*[%+]/', $otp_query)
    // ...nor a name PHP reads otherwise than nginx (1.0.61): "+api=login" is
    // api=login to PHP, its leading space dropped, and not to nginx's count.
    || preg_match('/(^|&)(?![A-Za-z0-9_-]*(=|&|$))/', $otp_query)) {
    http_response_code(400);
    header('Content-Type: application/json; charset=utf-8');
    echo json_encode(['ok' => false, 'error' => 'that address is not one of this page\'s']);
    exit;
}
unset($otp_query);

$nonce = base64_encode(random_bytes(16));
/* The page's policy (1.0.285: one function - the administration sends it again, before any output, with
   the address of the certificate's port for pictures when the card of the sign-in is watched). */
function otp_csp(string $nonce, string $img_also = ''): void
{
    header("Content-Security-Policy: default-src 'self'; "
         . "script-src 'self' 'nonce-$nonce'; "
         . "style-src 'self' 'unsafe-inline'; style-src-elem 'self' 'nonce-$nonce'; "
         . "img-src 'self' data:" . ($img_also !== '' ? ' ' . $img_also : '') . "; connect-src 'self'; font-src 'self'; object-src 'none'; "
         . "base-uri 'none'; form-action 'self'; frame-ancestors 'none'", true);
}
otp_csp($nonce);

function h($value): string
{
    return htmlspecialchars((string) $value, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
}

/* The body as it came, objects kept objects (1.0.61): decoded into arrays,
   {} went on to the daemon as [] and was refused as "not an object". */
function sent_json(): object
{
    $raw = file_get_contents('php://input');
    $got = $raw === false || $raw === '' ? null : json_decode($raw, false);
    return is_object($got) ? $got : new stdClass();
}

function sent_body(): array
{
    $raw = file_get_contents('php://input');
    $got = $raw === false || $raw === '' ? null : json_decode($raw, true);
    return is_array($got) ? $got : [];
}

/* ---- the languages ---------------------------------------------------------
   Exactly isemon's: every word is English in the code, and a file in lang/
   says what each English text is in that language. A file that is missing or
   broken is simply not offered, and the page is the English it always was. */
function otp_lang_dir(): string
{
    return __DIR__ . '/lang';
}

function otp_langs(): array
{
    static $known = null;
    if ($known !== null) {
        return $known;
    }
    $known = [];
    foreach (@glob(otp_lang_dir() . '/*.json') ?: [] as $file) {
        $code = basename($file, '.json');
        if (!preg_match(OTP_LANG_CODE, $code) || !is_readable($file)) {
            continue;
        }
        $fh = @fopen($file, 'rb');
        if (!$fh) {
            continue;
        }
        $head = (string) @fread($fh, 8192);
        fclose($fh);
        if (!preg_match('/"_meta"\s*:\s*(\{[^{}]*\})/s', $head, $m)) {
            continue;
        }
        $meta = json_decode($m[1], true);
        if (!is_array($meta) || ($meta['code'] ?? '') !== $code) {
            continue;
        }
        $name = trim((string) ($meta['name'] ?? ''));
        $known[$code] = ['code' => $code, 'name' => $name !== '' ? $name : $code,
                         'english' => trim((string) ($meta['english'] ?? $name)) ?: $code,
                         'file' => $file, 'mtime' => (int) @filemtime($file)];
    }
    ksort($known);
    return $known;
}

function otp_lang_pack(string $code): ?array
{
    $langs = otp_langs();
    if (!isset($langs[$code])) {
        return null;
    }
    $raw = @file_get_contents($langs[$code]['file']);
    $all = is_string($raw) ? json_decode($raw, true) : null;
    if (!is_array($all)) {
        return null;
    }
    $pack = ['code' => $code, 'strings' => [], 'patterns' => [], 'rich' => []];
    foreach (['strings', 'patterns', 'rich'] as $part) {
        foreach (($all[$part] ?? []) as $entry) {
            if (!is_array($entry)) {
                continue;
            }
            $from = (string) ($entry['source'] ?? '');
            $to   = (string) ($entry['text'] ?? '');
            if ($from === '' || $to === '' || $to === $from) {
                continue;
            }
            if ($part === 'patterns') {
                $pack[$part][] = [$from, $to];
            } else {
                $pack[$part][$from] = $to;
            }
        }
    }
    $pack['strings'] = (object) $pack['strings'];
    $pack['rich']    = (object) $pack['rich'];
    return $pack;
}

/** The language a page is drawn in: the person's own choice, then this
    browser's, then what the installation says, then English. */
function otp_lang_pick(?array $me, string $default): string
{
    $want = '';
    if ($me && isset($me['prefs']) && is_array($me['prefs'])) {
        $want = (string) ($me['prefs']['lang'] ?? '');
    }
    if ($want === '') {
        $want = (string) ($_COOKIE['otp_lang'] ?? '');
    }
    if ($want === '') {
        $want = $default;
    }
    $langs = otp_langs();
    return ($want !== '' && isset($langs[$want])) ? $want : 'en';
}

/* ---- the look (1.0.365) -----------------------------------------------------
   Classic - the pages as they always were, and the default - or Spectro (the Spectro design
   system's, from acme 1.0.195): flat, its own type, and its colours dark, light or as the device.
   The person's own choice, then this browser's (the cookies of the last sign-in in it - the
   sign-in pages and the enrolment pages are drawn before anybody is known), then the server's
   (Settings → Appearance). Each of the two on its own: a look of one's own, the server's colours. */
const OTP_LOOKS = ['classic', 'spectro'];
const OTP_THEMES = ['dark', 'light', 'system'];

function otp_look_pick(?array $me, $server, bool $cookie = true): array
{
    $server = is_array($server) ? $server : [];
    /* The account's choices can come as an object (an empty one): never read as an array then. */
    $prefs = ($me && isset($me['prefs']) && is_array($me['prefs'])) ? $me['prefs'] : [];
    $out = [];
    foreach (['look' => OTP_LOOKS, 'theme' => OTP_THEMES] as $k => $ok) {
        $want = (string) ($prefs[$k] ?? '');
        if ($want === '' && !$me && $cookie) {
            $want = (string) ($_COOKIE['otp_' . $k] ?? '');
        }
        if (!in_array($want, $ok, true)) {
            $want = (string) ($server[$k] ?? '');
        }
        $out[$k] = in_array($want, $ok, true) ? $want : $ok[0];
    }
    return $out;
}

/** A person's own look and colours as kept with the account ('' each: as the server). */
function otp_look_own(?array $me): array
{
    $p = ($me && isset($me['prefs']) && is_array($me['prefs'])) ? $me['prefs'] : [];
    $look = (string) ($p['look'] ?? '');
    $theme = (string) ($p['theme'] ?? '');
    return ['look' => in_array($look, OTP_LOOKS, true) ? $look : '',
            'theme' => in_array($theme, OTP_THEMES, true) ? $theme : ''];
}

/** This browser's cookies kept in step with a signed-in person's look, so the pages drawn before
    anybody signs in come in it too. Nothing secret in them. */
function otp_look_remember(?array $me, array $look): void
{
    if (!$me) {
        return;
    }
    // One's own choice only: "as the server" leaves no cookie, so the server's look - as it is
    // now - is what the pages before signing in show (a cookie of it would hold an old one).
    $own = otp_look_own($me);
    foreach (['look', 'theme'] as $k) {
        $v = $own['look'] === '' ? '' : $own[$k];
        if ($k === 'theme' && $v === '' && $own['look'] !== '') {
            $v = $look['theme'] ?? '';
        }
        if (($_COOKIE['otp_' . $k] ?? '') === $v) {
            continue;
        }
        setcookie('otp_' . $k, $v, ['expires' => $v === '' ? time() - 86400 : time() + 365 * 86400, 'path' => '/',
                  'secure' => otp_https(), 'httponly' => false, 'samesite' => 'Strict']);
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

/** Answer `?api=lang` - one language's texts as a script - and stop. */
function otp_serve_lang(): void
{
    $code = (string) ($_GET['code'] ?? '');
    $pack = preg_match(OTP_LANG_CODE, $code) ? otp_lang_pack($code) : null;
    header('Content-Type: application/javascript; charset=utf-8');
    if ($pack === null) {
        header('Cache-Control: no-store');
        echo "/* no such language here: the page stays in English */\n";
        exit;
    }
    header('Cache-Control: private, max-age=31536000, immutable');
    header_remove('Pragma');
    echo 'window.OTP_LANG_PACK = '
        . json_encode($pack, JSON_UNESCAPED_UNICODE | JSON_HEX_TAG | JSON_HEX_AMP
                             | JSON_UNESCAPED_SLASHES) . ";\n";
    exit;
}

/** The language list, English first. */
function otp_lang_list(): array
{
    $langs = otp_langs();
    $out = [isset($langs['en'])
        ? ['code' => 'en', 'name' => $langs['en']['name'], 'english' => $langs['en']['english']]
        : ['code' => 'en', 'name' => 'English', 'english' => 'English']];
    foreach ($langs as $one) {
        if ($one['code'] !== 'en') {
            $out[] = ['code' => $one['code'], 'name' => $one['name'], 'english' => $one['english']];
        }
    }
    return $out;
}

/** Requests that were never this page's: refused before anything is read,
    as on isemon - JSON only, same origin only, a few hundred bytes. */
function otp_guard_post(): void
{
    $told = (int) ($_SERVER['CONTENT_LENGTH'] ?? 0);
    $kind = strtolower((string) ($_SERVER['CONTENT_TYPE'] ?? ''));
    /* A database being put back (1.0.10, as isemon's): the file itself as the
       body, with a header of ours a form on another page cannot send, and a
       kind such a form cannot send without asking either. Never multipart. */
    // ...and a new version of otp sent from the pages, the same way (1.0.37).
    $restore = in_array(($_GET['api'] ?? ''), ['db-restore', 'upgrade-package', 'rbackup-upload'], true)
        && strpos($kind, 'application/octet-stream') === 0
        && (string) ($_SERVER['HTTP_X_OTP_RESTORE'] ?? '') === '1';
    if ($told > 8 * 1024 * 1024 && !$restore) {
        http_response_code(413);
        header('Content-Type: application/json; charset=utf-8');
        echo json_encode(['ok' => false, 'error' => 'that is too much to send here']);
        exit;
    }
    $from = (string) ($_SERVER['HTTP_SEC_FETCH_SITE'] ?? '');
    /* A browser that says nothing of where the request came from, but sends
       an Origin of another site (1.0.101): refused as a cross-site one. */
    $origin = (string) ($_SERVER['HTTP_ORIGIN'] ?? '');
    $foreign = false;
    if ($from === '' && $origin !== '' && $origin !== 'null') {
        $oh = strtolower((string) parse_url($origin, PHP_URL_HOST));
        $op = parse_url($origin, PHP_URL_PORT);
        $hh = strtolower((string) ($_SERVER['HTTP_HOST'] ?? ''));
        $want = $oh . ($op ? ':' . $op : '');
        $foreign = $oh === '' || ($hh !== $want && $hh !== $oh);
    }
    if ((strpos($kind, 'application/json') !== 0 && !$restore)
            || ($from !== '' && $from !== 'same-origin' && $from !== 'none') || $foreign) {
        http_response_code(403);
        header('Content-Type: application/json; charset=utf-8');
        echo json_encode(['ok' => false, 'error' => 'that request did not come from this page']);
        exit;
    }
}

/** The head of a page: the language, the words-swapper, the style; the icon and the name of a
    shortcut on a home screen (1.0.254: Safari on an iPad took a picture of the page). */
function otp_head(string $title, string $lang, bool $load, string $nonce, string $base,
                  string $short = 'otp', array $look = ['look' => 'classic', 'theme' => 'dark']): void
{
    $spectro = ($look['look'] ?? '') === 'spectro';
    $langs = otp_langs();
    $v = OTP_VERSION . '-' . (int) @filemtime(__DIR__ . '/assets/otp.css')
       . '-' . (int) @filemtime(__DIR__ . '/assets/core.js');
    echo "<meta charset=\"utf-8\">\n";
    echo "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n";
    echo '<title>' . h($title) . "</title>\n";
    echo '<link rel="icon" href="' . h($base) . 'assets/favicon.svg" type="image/svg+xml">' . "\n";
    echo '<link rel="apple-touch-icon" href="' . h($base) . 'assets/apple-touch-icon.png?v=' . h(OTP_VERSION) . '">' . "\n";
    echo '<meta name="apple-mobile-web-app-title" content="' . h(preg_match('/^.{1,24}/us', $short, $m) ? $m[0] : 'otp') . '">' . "\n";
    if (!$spectro) {
        echo '<meta name="theme-color" content="#0d1117">' . "\n";
    } else {
        // the browser's own bar in the colour of a Spectro card, light and dark (1.0.365)
        $chrome = ['dark' => '#1c2024', 'light' => '#f6f9fb'];
        if (($look['theme'] ?? '') === 'system') {
            foreach ($chrome as $scheme => $hex) {
                echo '<meta name="theme-color" media="(prefers-color-scheme: ' . $scheme . ')" content="'
                   . $hex . '">' . "\n";
            }
        } else {
            echo '<meta name="theme-color" content="' . $chrome[($look['theme'] ?? '') === 'light' ? 'light' : 'dark']
               . '">' . "\n";
        }
    }
    if ($load) {
        echo '<script nonce="' . h($nonce) . '" src="?api=lang&amp;code=' . h(rawurlencode($lang))
           . '&amp;v=' . (int) ($langs[$lang]['mtime'] ?? 0) . '"></script>' . "\n";
    }
    echo '<script nonce="' . h($nonce) . '">window.OTP_LANGS = '
       . json_encode(otp_lang_list(), JSON_UNESCAPED_UNICODE | JSON_HEX_TAG | JSON_HEX_AMP)
       . '; window.OTP_LANG = ' . json_encode($lang) . ";</script>\n";
    echo '<script nonce="' . h($nonce) . '" src="' . h($base) . 'assets/i18n.js?v=' . h($v)
       . '"></script>' . "\n";
    if (!$spectro) {
        echo '<link rel="stylesheet" nonce="' . h($nonce) . '" href="' . h($base) . 'assets/otp.css?v='
           . h($v) . '">' . "\n";
    } else {
        // its tokens first (1.0.365): every rule after them names its colours by them
        echo '<link rel="stylesheet" nonce="' . h($nonce) . '" href="'
           . h(otp_css('looks/spectro/theme.css', 'classic', $base)) . '">' . "\n";
        echo '<link rel="stylesheet" nonce="' . h($nonce) . '" href="'
           . h(otp_css('otp.css', 'spectro', $base)) . '">' . "\n";
    }
    // what the scripts draw by (the chart's colours) and Settings → Appearance read (1.0.365)
    echo '<script nonce="' . h($nonce) . '">window.OTP_LOOK = '
       . json_encode(['look' => $look['look'] ?? 'classic', 'theme' => $look['theme'] ?? 'dark']) . ";</script>\n";
}
