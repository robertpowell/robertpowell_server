"""Who is a person, who is a search engine, and who can be ignored (FFC-58, 19 Dec 2026).

Shared by the site visitor reports. Box-neutral on purpose: no paths, site names or
addresses live here. Each report passes its own lists (see load_ranges / Lists), so
the same rules can run on fleetfootclinic.co.uk, robertpowell.net and ropo.uk.

The aim (RoPo, 19 Dec 2026): find the genuine visitors, show that the search engines
we allow have crawled the site, and sort everyone else into "probably a person" or
"safe to ignore". It changes what the report says, never who gets in: nothing here
blocks anyone.

Tiers, best first:
  person    behaves like a real browser (fetched the page's own CSS/JS) from a home or
            mobile network or iCloud Private Relay, or did so from this address in the
            last 30 days (browsers cache the files for 30 days, so a returning visitor
            fetches the page alone)
  probably  browser-like but through a VPN / data centre, or pictures only, or came
            from a search but fetched no page files
  unclear   home or mobile network, pages only, no page files, no search referrer
            (link previews, prefetch, some privacy tools - or a person we cannot tell)
  ignore    declared bots, monitors, fake search engines, data-centre addresses that
            fetch pages only
  search    a verified search engine crawler (published IP lists), reported apart
"""
import bisect
import ipaddress
import json
import re

PERSON, PROBABLY, UNCLEAR, IGNORE, SEARCH = "person", "probably", "unclear", "ignore", "search"
TIER_ORDER = {PERSON: 0, PROBABLY: 1, UNCLEAR: 2, IGNORE: 3, SEARCH: 4}

# What a crawler claims to be, from its user agent. A claim is only believed when the
# address is in that engine's published list; otherwise it is a fake.
CLAIMS = [
    ("Google", re.compile(r"Googlebot|Google-InspectionTool|GoogleOther|Storebot-Google|AdsBot-Google|"
                          r"Mediapartners-Google|APIs-Google|Google-Site-Verification|FeedFetcher-Google|"
                          r"Google-Read-Aloud|Chrome-Lighthouse|Google-Extended", re.I)),
    ("Bing", re.compile(r"bingbot|BingPreview|msnbot|AdIdxBot", re.I)),
    ("Apple", re.compile(r"Applebot", re.I)),
]

# Where a visitor came from. Order matters: Maps before the general Google rule.
SEARCH_REFS = [
    ("Google Maps", re.compile(r"^https?://(?:www\.)?google\.[a-z.]+/maps|^https?://maps\.google\.|"
                               r"^android-app://com\.google\.android\.apps\.maps", re.I)),
    ("Google", re.compile(r"^https?://(?:www\.)?google\.[a-z.]+(?:/|$)|"
                          r"^android-app://com\.google\.android\.googlequicksearchbox", re.I)),
    ("Bing", re.compile(r"^https?://(?:www\.|cn\.)?bing\.com(?:/|$)", re.I)),
    ("DuckDuckGo", re.compile(r"^https?://(?:www\.|html\.|lite\.)?duckduckgo\.com", re.I)),
    ("Yahoo", re.compile(r"^https?://(?:[a-z]+\.)*search\.yahoo\.com|^https?://(?:uk\.)?yahoo\.com", re.I)),
    ("Ecosia", re.compile(r"^https?://(?:www\.)?ecosia\.org", re.I)),
    ("Brave", re.compile(r"^https?://search\.brave\.com", re.I)),
    ("ChatGPT", re.compile(r"^https?://(?:www\.)?chatgpt\.com|^https?://chat\.openai\.com", re.I)),
    ("Copilot", re.compile(r"^https?://copilot\.microsoft\.com", re.I)),
    ("Perplexity", re.compile(r"^https?://(?:www\.)?perplexity\.ai", re.I)),
    ("Apple Maps", re.compile(r"^https?://maps\.apple\.com", re.I)),
    ("Yandex", re.compile(r"^https?://(?:www\.)?yandex\.", re.I)),
]

# Google tags links clicked in its AI answers (AI Overviews, AI Mode) with googsrc=ai-<country>.
GOOGLE_AI = re.compile(r"[?&]googsrc=ai", re.I)

# Page files a real browser asks for with the page. Pictures alone are weaker evidence
# (image search and link previews fetch pictures too), so they are counted apart.
# A tool that says what it is: scanners and crawlers usually put an info link ("+https://...") or a
# bot word in their user agent (e.g. InternetMeasurement). An address none of whose user agents is a
# browser's ("Mozilla/...") is a tool too (GSA-Research/1.0, WhatsApp link previews) - but a phone
# also fetches its home-screen icon with a system agent (iOS "NetworkingExtension"), so a non-browser
# agent next to a browser one is fine.
BOT_SIGN = re.compile(r"\+https?://|\b(?:bot|crawler|spider|scanner|measurement)\b", re.I)


# Link previews: an app fetched a preview of the site's link, because someone shared it or because the
# phone refreshed one it already had (see shares()). iMessage, and other iPhone apps, fetch the page
# as "facebookexternalhit ... Twitterbot" and the icon and pictures as "NetworkingExtension/... iOS/...";
# WhatsApp, Slack, Telegram, Discord and LinkedIn name themselves.
LINK_PREVIEW = re.compile(r"^NetworkingExtension/|facebookexternalhit|Facebot|Twitterbot|^WhatsApp/|"
                          r"Slackbot-LinkExpanding|TelegramBot|Discordbot|LinkedInBot|SkypeUriPreview|"
                          r"Iframely|Embedly", re.I)
PREVIEW_WHY = "link preview (an app fetched a preview of the link)"


def link_preview(uas):
    named = [u for u in uas if u not in ("", "-")]
    return bool(named) and all(LINK_PREVIEW.search(u) for u in named)


PREVIEW_APPS = [  # first match wins; iMessage sends the Facebook and Twitter names together
    ("iMessage", re.compile(r"^NetworkingExtension/|facebookexternalhit.*Twitterbot", re.I)),
    ("WhatsApp", re.compile(r"^WhatsApp/", re.I)),
    ("Facebook", re.compile(r"facebookexternalhit|Facebot", re.I)),
    ("X / Twitter", re.compile(r"Twitterbot", re.I)),
    ("Slack", re.compile(r"Slackbot-LinkExpanding", re.I)),
    ("Telegram", re.compile(r"TelegramBot", re.I)),
    ("Discord", re.compile(r"Discordbot", re.I)),
    ("LinkedIn", re.compile(r"LinkedInBot", re.I)),
    ("Skype / Teams", re.compile(r"SkypeUriPreview", re.I)),
    ("other app", LINK_PREVIEW),
]


def preview_app(ua):
    for name, rx in PREVIEW_APPS:
        if rx.search(ua or ""):
            return name
    return None


# The site's own Share button (FFC-63) hands out one link with this marker, the same for everyone.
SHARED_LINK = re.compile(r"[?&]from=share(?=&|$)", re.I)


def from_shared_link(path):
    return bool(SHARED_LINK.search(path or ""))


ICON = re.compile(r"/(?:favicon\.ico|apple-touch-icon[\w.-]*\.png)$", re.I)
PREVIEW_GAP = 600   # seconds: fetches closer together than this are one preview


def share_source(ip):
    """One phone or household: the IPv4 address, or the /64 of an IPv6 one (phones change the rest)."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    return ip if a.version == 4 else str(ipaddress.ip_network((a, 64), strict=False))


def share_events(rows):
    """Link previews as separate events, oldest first: [{app, ip, source, first, last, paths}].
    An app asking only for the site's icons is not a preview of a link, so it makes no event."""
    events, latest = [], {}
    for r in sorted((r for r in rows if r.get("dt")), key=lambda r: r["dt"]):
        app = preview_app(r.get("ua", ""))
        p = r.get("path", "").split("?", 1)[0]
        if not app or r.get("refused") or ICON.search(p):
            continue
        key = (app, share_source(r["ip"]))
        e = latest.get(key)
        if e is None or (r["dt"] - e["last"]).total_seconds() > PREVIEW_GAP:
            e = latest[key] = {"app": app, "ip": r["ip"], "source": key[1], "first": r["dt"], "paths": []}
            events.append(e)
        e["last"] = r["dt"]
        if not STYLE_OR_SCRIPT.search(p) and not PICTURE.search(p) and p not in e["paths"]:
            e["paths"].append(p)
    return events


def shares(rows, earlier=()):
    """(possible shares, refreshes), both oldest first (FFC-58, corrected 26 Dec 2026).

    The first preview from a phone or household is a POSSIBLE share. Later ones are refreshes: iPhones
    fetch the same preview again by themselves once it is about 4 days old (26 of 37 repeat gaps on FFC,
    7 Nov to 26 Dec 2026, were 4.0 to 5.0 days). A second real share from the same home lands there too.
    `earlier` holds the (app, source) pairs already seen before these rows."""
    seen, first, again = set(earlier), [], []
    for e in share_events(rows):
        key = (e["app"], e["source"])
        (again if key in seen else first).append(e)
        seen.add(key)
    return first, again


def declared_tool(uas):
    named = [u for u in uas if u not in ("", "-")]
    return bool(named) and (any(BOT_SIGN.search(u) for u in named)
                            or not any(u.startswith("Mozilla/") for u in named))

STYLE_OR_SCRIPT = re.compile(r"\.(?:css|js)$", re.I)
PICTURE = re.compile(r"\.(?:webp|png|jpe?g|gif|svg|ico|avif)$", re.I)


class RangeSet:
    """A set of CIDR ranges with fast membership tests (sorted, merged intervals)."""

    def __init__(self, cidrs=()):
        spans = {4: [], 6: []}
        for c in cidrs:
            try:
                n = ipaddress.ip_network(str(c).strip(), strict=False)
            except ValueError:
                continue
            spans[n.version].append((int(n.network_address), int(n.broadcast_address)))
        self._lo, self._hi = {}, {}
        for v, s in spans.items():
            s.sort()
            merged = []
            for lo, hi in s:
                if merged and lo <= merged[-1][1] + 1:
                    merged[-1][1] = max(merged[-1][1], hi)
                else:
                    merged.append([lo, hi])
            self._lo[v] = [m[0] for m in merged]
            self._hi[v] = [m[1] for m in merged]
        self.size = sum(len(x) for x in self._lo.values())

    def __contains__(self, ip):
        try:
            a = ipaddress.ip_address(ip)
        except ValueError:
            return False
        lo, hi = self._lo.get(a.version, []), self._hi.get(a.version, [])
        i = bisect.bisect_right(lo, int(a)) - 1
        return i >= 0 and int(a) <= hi[i]

    def __len__(self):
        return self.size


def prefixes_from_json(path):
    """Google / Bing / Apple publish {"prefixes": [{"ipv4Prefix": ...} | {"ipv6Prefix": ...}]}."""
    with open(path) as f:
        d = json.load(f)
    return [p.get("ipv4Prefix") or p.get("ipv6Prefix") for p in d.get("prefixes", [])
            if p.get("ipv4Prefix") or p.get("ipv6Prefix")]


def prefixes_from_php_cache(path):
    """FFC's PHP caches: return ['ipv4' => ['a.b.c.d/n', ...], 'ipv6' => [...]]."""
    with open(path) as f:
        return re.findall(r"'([0-9A-Fa-f:.]+/\d+)'", f.read())


class Lists:
    """Everything the rules need from the box. Missing lists are recorded in .missing so the
    report can say which checks it could not make (degrade honestly, never silently)."""

    def __init__(self, engines=(), relay=(), monitors=(), hosting_asns=None, monitor_ua=None, bot_ua=None):
        # engines: [(engine, purpose, loader_callable_returning_cidrs, source_label)]
        self.missing = []
        self.engines = []
        for engine, purpose, load, label in engines:
            try:
                rs = RangeSet(load())
                if not len(rs):
                    raise ValueError("empty")
                self.engines.append((engine, purpose, rs))
            except Exception as e:
                self.missing.append(f"{engine} {purpose} list ({label}): {e}")
        self.relay = RangeSet()
        for load, label in relay:
            try:
                self.relay = RangeSet(load())
            except Exception as e:
                self.missing.append(f"iCloud Private Relay list ({label}): {e}")
        self.monitors = RangeSet(monitors)
        self.hosting_asns = dict(hosting_asns or {})
        self.monitor_ua = monitor_ua
        self.bot_ua = bot_ua

    def engine_of(self, ip):
        for engine, purpose, rs in self.engines:
            if ip in rs:
                return engine, purpose
        return None


def claimed_engine(ua):
    for name, rx in CLAIMS:
        if rx.search(ua or ""):
            return name
    return None


def search_source(ref):
    ref = (ref or "").strip()
    if ref in ("", "-"):
        return None
    for name, rx in SEARCH_REFS:
        if rx.search(ref):
            return name
    return None


def network(ip, asn, lists):
    """'relay' (iCloud Private Relay, a person on an Apple device), 'hosting' (data centre or VPN),
    'home' (anything else with an ASN: home broadband, mobile, office), or 'unknown'."""
    if ip in lists.relay:
        return "relay"
    if asn in lists.hosting_asns:
        return "hosting"
    return "home" if asn else "unknown"


def assess(ip, hits, asn, lists, history=frozenset(), known=False, page_test=None):
    """Sort one address. hits: its log rows (dicts with ua, path, status, ref, refused).
    history: addresses that fetched the page's CSS/JS in the look-back window (returning
    browsers). page_test(row) -> True when the row served something a person sees.
    Returns a dict: tier, why (one short reason), net, search_from, engine, purpose,
    browser ('styles' | 'pictures' | ''), returning (bool)."""
    out = {"tier": IGNORE, "why": "", "net": "", "search_from": "", "engine": "", "purpose": "",
           "browser": "", "returning": False}
    uas = [h.get("ua", "") for h in hits]
    eng = lists.engine_of(ip)
    claim = next((c for c in (claimed_engine(u) for u in uas) if c), None)
    if eng:
        out.update(tier=SEARCH, engine=eng[0], purpose=eng[1], why=f"{eng[0]} ({eng[1]}), verified address")
        return out
    if claim:
        out.update(why=f"says it is {claim} but the address is not {claim}'s")
        return out
    if known:
        out.update(tier=PERSON, why="you")
        return out
    if ip in lists.monitors or (lists.monitor_ua and any(lists.monitor_ua.search(u) for u in uas)):
        out.update(why="monitor")
        return out
    if link_preview(uas):
        out.update(why=PREVIEW_WHY)
        return out
    if (lists.bot_ua and any(lists.bot_ua.search(u) for u in uas)) or all(u in ("", "-") for u in uas) \
            or declared_tool(uas):
        out.update(why="says it is a bot")
        return out

    served = [h for h in hits if not h.get("refused")]
    paths = [h.get("path", "").split("?", 1)[0] for h in served]
    styles = any(STYLE_OR_SCRIPT.search(p) for p in paths)
    pictures = any(PICTURE.search(p) for p in paths)
    out["browser"] = "styles" if styles else ("pictures" if pictures else "")
    out["returning"] = ip in history
    pages = [h for h in served if page_test is None or page_test(h)]
    out["search_from"] = next((s for s in (search_source(h.get("ref")) for h in served) if s), "")
    if any(GOOGLE_AI.search(h.get("path", "")) for h in served):
        out["search_from"] = "Google AI"   # a link in Google's AI Overview / AI Mode answer
    out["net"] = net = network(ip, asn, lists)
    if not pages:
        out.update(tier=IGNORE, why="got no page")
        return out

    browserish = styles or out["returning"]
    if net in ("home", "relay", "unknown"):
        if styles:
            out.update(tier=PERSON, why="real browser")
        elif out["returning"]:
            out.update(tier=PERSON, why="came back (page files already cached)")
        elif pictures:
            out.update(tier=PROBABLY, why="pictures only")
        elif out["search_from"]:
            out.update(tier=PROBABLY, why="no page files")
        elif net == "relay":
            # iCloud Private Relay is for paying iCloud+ users on Apple devices, and its addresses change,
            # so a returning iPhone with the files cached arrives "pages only" from a new address.
            out.update(tier=PROBABLY, why="pages only; Relay address changes, files likely cached")
        else:
            out.update(tier=UNCLEAR, why="pages only, no page files")
    else:  # hosting / VPN
        if browserish or pictures:
            out.update(tier=PROBABLY, why="browser via VPN or data centre")
        elif out["search_from"]:
            out.update(tier=PROBABLY, why="via VPN or data centre")
        else:
            out.update(tier=IGNORE, why="data centre, pages only")
    return out


def crawl_summary(rows, lists, page_test=None, tz=None):
    """Per verified engine and purpose: requests, pages served, redirects, errors, robots.txt and
    sitemap fetches, distinct addresses, days seen (in tz), first and last time. Plus fake claims
    per engine."""
    eng, fakes = {}, {}
    for r in rows:
        ip, ua = r["ip"], r.get("ua", "")
        e = lists.engine_of(ip)
        if e:
            s = eng.setdefault(e, {"requests": 0, "pages": 0, "redirects": 0, "errors": 0, "robots": 0,
                                   "sitemap": 0, "ips": set(), "first": None, "last": None, "paths": {}})
            st, path = r.get("status", ""), r.get("path", "").split("?", 1)[0]
            s["requests"] += 1
            s["ips"].add(ip)
            dt = r.get("dt")
            s["first"] = dt if s["first"] is None or (dt and dt < s["first"]) else s["first"]
            s["last"] = dt if s["last"] is None or (dt and dt > s["last"]) else s["last"]
            if dt:
                s.setdefault("days", set()).add((dt.astimezone(tz) if tz else dt).date())
            if path.endswith("/robots.txt"):
                s["robots"] += 1
            elif "sitemap" in path.lower():
                s["sitemap"] += 1
            elif st.startswith("3") and st != "304":
                s["redirects"] += 1
            elif st[:1] in ("4", "5"):
                s["errors"] += 1
                s.setdefault("error_paths", {}).setdefault(f"{st} {path}", 0)
                s["error_paths"][f"{st} {path}"] += 1
            elif page_test is None or page_test(r):
                s["pages"] += 1
                s["paths"][path] = s["paths"].get(path, 0) + 1
        else:
            c = claimed_engine(ua)
            if c:
                f = fakes.setdefault(c, {"requests": 0, "ips": set()})
                f["requests"] += 1
                f["ips"].add(ip)
    return eng, fakes
