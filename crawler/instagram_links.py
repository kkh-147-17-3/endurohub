"""Public organizer links from untrusted Instagram captions and profile websites."""

import re
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit, urlunsplit


# Reviewed race sites only. Adding an account to the watchlist must not grant network access.
_SOURCES = {
    "xcworks.com": ("XCWORKS", ("cycling",)),
    "osk.run": ("아웃도어스포츠코리아", ("trail_running",)),
    "jejutrail.com": ("트레일월드", ("trail_running",)),
    "yhitf.co.kr": ("연합뉴스 하남 국제 트레일런 페스티벌", ("trail_running",)),
    "zeiss-smilerace.kr": ("자이스 스마일 레이스 사무국", ("marathon",)),
    "emarathon.or.kr": ("런코리아", ("marathon",)),
    "seoul-marathon.com": ("서울마라톤", ("marathon",)),
    "mara1080.com": ("전국마라톤협회", ("marathon",)),
    "fest.kakaopay.com": ("카카오페이", ("marathon",)),
    "hugrun.kr": ("동방사회복지회", ("marathon",)),
    "heartrun.co.kr": ("하트-하트재단", ("marathon",)),
    "runnershood.com": ("러너스후드", ("marathon",)),
    "cngmarathon.co.kr": ("창녕군체육회", ("marathon",)),
    "rocknrun.kr": ("장수트레일레이스", ("trail_running",)),
    "eco-line.co.kr": ("에코라인", ("trail_running",)),
    "ktra.kr": ("대한트레일러닝협회", ("trail_running",)),
    "daegwallyeongrun.com": ("대관령 시리즈", ("trail_running",)),
    "cuk-sports.com": ("무등산 더블하트 국제 트레일런", ("trail_running",)),
    "jejuoreumtrailrunning.com": ("제주오름트레일런", ("trail_running",)),
    "korea50k.com": ("KOREA50K", ("trail_running",)),
    "utnp.kr": ("울주트레일나인피크", ("trail_running",)),
    "triathlon.or.kr": ("대한철인3종협회", ("triathlon", "duathlon", "aquathlon")),
    "korswim.co.kr": ("대한수영연맹", ("swimming",)),
    "kjaq.kr": ("제주특별자치도수영연맹", ("swimming",)),
    "akows.com": ("한국바다수영협회", ("swimming",)),
    "speedagency.kr": ("스피드에이전시", ("cycling", "trail_running")),
    "bikelife.cycling.or.kr": ("대한사이클연맹 생활체육", ("cycling",)),
    "thebike.co.kr": ("더바이크", ("cycling",)),
}
# No subdomain wildcards. Campaigns on multi-purpose sites are restricted to a single page.
_CAMPAIGNS = {"fest.kakaopay.com": "/esg/longrun/offline", "runnershood.com": "/24"}
_ZEISS_PATHS = {"/", "/marathon/code/8050/", "/marathon/code/8050/sub01-01.php",
                "/marathon/code/8050/sub02-01.php"}
_ROCKNRUN_PATHS = {"/2026NTR_INFO", "/2026NTR_REGISTRATION", "/jangsunighttrail-info",
                   "/JANGSUNIGHTTRAIL-Registration", "/coolvalleytrailrace_info", "/coolvalleytrailrace_registration",
                   "/YEOSUTRAILRACE_info", "/YEOSUTRAILRACE_registration"}
_MARA1080_EVENT = re.compile(r"/event/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}/?")
_HOSTS = dict(_SOURCES)
_HOSTS.update({"www." + k: v for k, v in _SOURCES.items() if k not in ("fest.kakaopay.com", "bikelife.cycling.or.kr")})
_HOSTNAME = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}")
_IGNORE = ("instagram.com", "facebook.com", "cdninstagram.com", "fbcdn.net", "localhost", "local", "internal", "lan")
_BARE = "|".join(map(re.escape, _SOURCES))
_LINK = re.compile(
    r"(?<![a-z0-9_@./\\-])(?:[a-z][a-z0-9+.-]*://|www\.|(?:" + _BARE + r")(?![a-z0-9_-]))"
    r"""[^\s<>"'“”‘’()\[\]{}〈〉「」『』【】、，。！｜|\u2600-\u27bf\U0001f300-\U0001faff]*""",
    re.I,
)
_TRACKING = {"fbclid", "gclid", "igsh", "igshid", "ig_rid", "ig_mid", "ig_web_copy_link", "ig_web_button_share_sheet"}
_PUBLIC_IDS = {"tourcd", "game_code", "r_idx", "wr_id", "page", "idx", "sYear", "id", "no", "seq", "v"}
_PUBLIC_PARAMS = {
    "mode": r"info|overview|view|read",
    "vType": "list",
    "submode": "contents",
    "field": r"tour_(?:item|participation_requirement|participation_type)",
    "bo_table": r"board[0-9_]{1,20}",
}
# Restrict public navigation. No actions, callbacks, search terms or arbitrary query strings.
_PAGE = re.compile(
    r"(?:[0-9]{1,16}|ko|kr|en|bbs|board|view|detail|read|notice|notices|shop_view|main|index|home|about|"
    r"sub[0-9_]+|info[0-9]*|more|gcathp5|s5p1|overview|tour|guide|introduction|intro|schedule|course|"
    r"register|registration|entry|apply|program|event[s]?|race[s]?|marathon|trail|jtr|sntr|utnp|go-winter|go-summer|"
    r"대회(?:개요|안내|일정)?|참가(?:신청|안내)|접수(?:안내)?|(?:jtr|sntr|race|event|marathon)[_-]?(?:20[0-9]{2}|registration|guide))"
    r"(?:\.html?|\.php|\.asp[x]?|\.jsp)?", re.I | re.ASCII,
)
_POSTER = re.compile(r"[a-z0-9가-힣_()-][a-z0-9가-힣 _.()-]*\.(?:png|jpe?g|webp)", re.I | re.ASCII)
_ASSET_DIR = re.compile(
    r"assets?|static|media|images?|img|files?|posters?|attach|uploads?|up_file|wp-content|data|editor",
    re.I | re.ASCII,
)


def review_host(url: str) -> str | None:
    """Return only a printable hostname, never credentials or private query parameters."""
    if not url or "\\" in url or re.search(r"[\x00-\x20\x7f]", url):
        return None
    try:
        parts = urlsplit(url if "://" in url else "//" + url)
        host = parts.hostname or ""
        if (parts.scheme not in {"", "https", "http"} or parts.username is not None
                or not parts.netloc.isascii() or len(host) > 253 or not _HOSTNAME.fullmatch(host)
                or any(host == suffix or host.endswith("." + suffix) for suffix in _IGNORE)):
            return None
        return host
    except ValueError:
        return None


def _path_ok(path: str, host: str) -> bool:
    if not path.startswith("/") or "//" in path:
        return False
    site = host.removeprefix("www.")
    if site == "xcworks.com":
        return path in {"/", "/main/main.html", "/sub/race.html"}
    if site == "osk.run":
        return path in {"/", "/46", "/158"}
    if site == "jejutrail.com":
        return path == "/"
    if site == "korea50k.com" and path in {"/racescheduleinfo", "/ccinfo"}:
        return True
    if site == "zeiss-smilerace.kr":
        return path in _ZEISS_PATHS
    if site == "yhitf.co.kr":
        return path in {"/", "/about", "/about/"}
    if site == "mara1080.com" and _MARA1080_EVENT.fullmatch(path):
        return True
    if site == "rocknrun.kr" and path.rstrip("/") in _ROCKNRUN_PATHS:
        return True
    if fixed := _CAMPAIGNS.get(site):
        return path.rstrip("/") == fixed
    if path == "/":
        return True
    parts = path.strip("/").split("/")
    if len(parts) > 6:
        return False
    if _POSTER.fullmatch(parts[-1]) and not path.endswith("/"):
        return all(_ASSET_DIR.fullmatch(part) or _PAGE.fullmatch(part) for part in parts[:-1])
    return all(_PAGE.fullmatch(part) for part in parts)


def normalize_link(url: str) -> str | None:
    """Require explicit HTTPS even for redirects. A review hostname is never a fetchable link."""
    if not url or len(url) > 2048 or (host := review_host(url)) not in _HOSTS:
        return None
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc.lower() not in {host, host + ":443"}:
        return None
    try:
        path = unquote(parts.path or "/", errors="strict")
        pairs = parse_qsl(parts.query, keep_blank_values=True, strict_parsing=True, max_num_fields=20, errors="strict")
    except ValueError:
        return None
    if re.search(r"%2f|%5c", parts.path, re.I) or not _path_ok(path, host):
        return None
    params: dict[str, str] = {}
    for key, value in pairs:
        if key.lower().startswith("utm_") or key.lower() in _TRACKING:
            continue
        if host.removeprefix("www.") == "xcworks.com" and path == "/sub/race.html":
            pattern = {"type": "view", "wrNo": r"[1-9][0-9]{0,7}"}.get(key)
        else:
            pattern = r"[0-9]{1,16}" if key in _PUBLIC_IDS else _PUBLIC_PARAMS.get(key)
        if not pattern or key in params or not re.fullmatch(pattern, value):
            return None
        params[key] = value
    site = host.removeprefix("www.")
    if site in {"xcworks.com", "osk.run", "jejutrail.com"}:
        if site == "xcworks.com" and path == "/sub/race.html" and params:
            if set(params) != {"type", "wrNo"}:
                return None
            params = {"type": "view", "wrNo": params["wrNo"]}
        elif params:
            return None
        host = "www." + site
    if site == "korea50k.com" and path in {"/racescheduleinfo", "/ccinfo"}:
        if params:
            return None
        host = site
    if params and (site in _CAMPAIGNS or site in {"zeiss-smilerace.kr", "yhitf.co.kr"}
                   or (site == "mara1080.com" and _MARA1080_EVENT.fullmatch(path))
                   or (site == "rocknrun.kr" and path.rstrip("/") in _ROCKNRUN_PATHS)):
        return None
    if site == "mara1080.com" and _MARA1080_EVENT.fullmatch(path):
        host, path = site, path.rstrip("/")
    if site in {"zeiss-smilerace.kr", "yhitf.co.kr"}:
        host = "www." + site
    return urlunsplit(("https", host, quote(path, safe="/()"), urlencode(params), ""))


def source_info(url: str) -> tuple[str, tuple[str, ...]] | None:
    """Site name and supported sports for a link passing the fetch policy."""
    clean = normalize_link(url)
    return _HOSTS.get(urlsplit(clean).hostname or "") if clean else None


def extract_urls(text: str) -> list[str]:
    """Find distinct targets. Rejected public links expose only a bare hostname for manual review."""
    results: dict[str, None] = {}
    for match in _LINK.finditer(text.replace("&amp;", "&")):
        raw = match.group().rstrip(".,!?;:…·")
        if "://" not in raw:
            raw = "https://" + raw
        if target := normalize_link(raw) or review_host(raw):
            results[target] = None
    return list(results)
