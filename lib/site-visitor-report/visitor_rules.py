"""Who counts as a visitor on ropo.uk and robertpowell.net (ROP-463, 1 Jan 2027).

The ONE place this is decided: the daily emails and the monthly email both ask sort_visitors(), so a
change here shows in both. The same file runs on both boxes; each box's site-visitor-report passes a
Box with its own logs, networks and addresses. It changes what the reports say, never who gets in.

It starts from FFC's rules (visitor_classify.py, kept identical to FFC's copy) and adds what a month of
these two boxes' logs showed (December 2026). Not a visitor:
  fast     3 or more different pages of one site within 10 seconds
  sites    3 or more of the box's sites within a minute
  fleet    one of 5 or more addresses using one small network (an IPv4 /24 or IPv6 /48)
  centre   a data centre or VPN with no sign of a person. Counted only when it loaded the page's own files
           AND came from a search or read two or more pages over at least 10 seconds
  tool     a browser name that says it is a tool ("compatible; ContactFinder/1.0")
  fakeref  says it came from a search with an address no browser sends
iCloud Private Relay is people on Apple devices: fast, sites, fleet and centre never apply to it.
"""
import gzip
import ipaddress
import os
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

import visitor_classify as vc

LOOKBACK_DAYS = 30
FAST_PAGES, FAST_SECONDS = 3, 10
SITES_COUNT, SITES_SECONDS = 3, 60
FLEET = 5
CENTRE_PAGES, CENTRE_SECONDS = 2, 10

REASONS = {     # key -> words in the emails, in the order they are listed
    "fast": "Ran through the pages too fast (3 or more in 10 seconds)",
    "sites": "Opened three or more of your sites within a minute",
    "fleet": "Crawler fleet (5 or more addresses on one small network)",
    "centre": "Data centre or VPN with no sign of a person",
    "tool": "Scanners and tools that say what they are",
    "fakeref": "Made-up search referrer",
    "fakeengine": "Pretending to be a search engine",
    "search": "Search engines (verified by address)",
    "preview": "Link previews",
    "signin": "Only asked for a sign-in or private page",
}

# Networks that are not home or mobile ones but whose names the boxes' HOSTING lists miss: colocation,
# transit, scanners, VPN and Tor operators seen fetching pages in December 2026.
MORE_HOSTING = re.compile(
    r"colocation|hostpapa|carinet|internap|valence technology|gsl networks|logicweb|31173|glesys|"
    r"internet vikings|custodiandc|techties|serv\.host|solid systems|yottasrc|proton ag|sundance international|"
    r"interworks|3xk|level 3 parent|cogent|gtt communications|hurricane electric|dedfiber|onyphe|web2objects|"
    r"nexeon|coloup|eisenia|sistemas informaticos|quintex|church of cyberology|applied privacy|f3 netze|"
    r"stiftung erneuerbare|unredacted|digitala fri|cw holdings|andelis|baxet|demenin|netcrafters|flash edge|"
    r"wholesale services|cnserver|clouvider|packethub|tefincom", re.I)
# "Mozilla/5.0 (compatible; Something)" is how tools introduce themselves; old Internet Explorer is the exception.
TOOL = re.compile(r"^Mozilla/5\.0 \(compatible;(?! MSIE)|^Mozilla/5\.0\s*$", re.I)
# A browser always sends at least "https://www.google.com/", and never the words that were searched for.
FAKE_REF = re.compile(r"^https?://(?:www\.)?(?:google|bing|duckduckgo|yahoo)\.[a-z.]+$|"
                      r"^https?://(?:www\.)?google\.[a-z.]+/search\?.*\bq=", re.I)
FILES_TOO = re.compile(r"\.css\.php$|\.asc$", re.I)                 # page files that do not look like one
MACHINE_FILES = re.compile(r"^/(robots\.txt|sitemap[\w.-]*\.xml|\.well-known/)", re.I)
SERVED = ("200", "206", "304")
LINE = re.compile(
    r'^(?:(?P<vhost>[\w.\-]+):\d+ )?(?P<ip>\S+) \S+ \S+ \[(?P<ts>[^\]]+)\] "(?P<req>(?:[^"\\]|\\.)*)" '
    r'(?P<status>\d{3}) \S+ "(?P<ref>(?:[^"\\]|\\.)*)" "(?P<ua>(?:[^"\\]|\\.)*)"(?: "(?P<host>(?:[^"\\]|\\.)*)")?')


class Box:
    """What one box tells the rules. Everything a rule needs and that differs between boxes is here.
      sites      site names, in report order
      logs       [(log path, site or None)]; None = the line itself names the site
      asset      regex of page files; not_page = regex of addresses that are not pages
      bot        regex of declared bots;  hosting = regex of data-centre network names
      org(ip)    network name ("" when unknown);  relay(ip) = True for iCloud Private Relay
      mine(ip)   "You" for the owner's addresses;  skip(ip) = True for the box itself (left out entirely),
                 or "previews" to read only that address's link previews (see shares())
      monitor(ip)  True for uptime checks and the other servers
      owner      regex of addresses only the signed-in owner is served (marks that address as "You")
      app        regex of apps whose screens change quickly: all their addresses are one page for "fast"
      private    regex of addresses never counted as shared
      signin     regex of sign-in and private pages: getting one is not a visit to a public site
      lists      folder with the search engines' published address lists"""

    def __init__(self, **kw):
        self.owner = self.app = self.private = self.signin = None
        self.not_page = None
        self.page_paths, self.agents = {}, {}       # answers already worked out
        self.__dict__.update(kw)


def agent(box, ua):
    """(declared bot or no name at all, link preview) for a browser name."""
    if ua not in box.agents:
        box.agents[ua] = (ua in ("", "-") or bool(box.bot.search(ua)), bool(vc.LINK_PREVIEW.search(ua)))
    return box.agents[ua]


ENGINES = [("Google", "search crawler", "common-crawlers.json"), ("Google", "site tools", "special-crawlers.json"),
           ("Google", "on request", "user-triggered-fetchers-google.json"),
           ("Bing", "search crawler", "bingbot.json"), ("Apple", "search crawler", "applebot.json")]


def make_lists(box):
    load = lambda f: lambda: vc.prefixes_from_json(os.path.join(box.lists, f))
    lists = vc.Lists(engines=[(e, p, load(f), f) for e, p, f in ENGINES], bot_ua=box.bot)
    return lists


def small_net(ip):
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    return str(ipaddress.ip_network((a, 24 if a.version == 4 else 48), strict=False))


def log_files(path, since):
    """The live log and the rotated copies that can hold lines from `since` on, oldest first."""
    out = []
    folder, name = os.path.split(path)
    for f in os.listdir(folder):
        m = re.fullmatch(re.escape(name) + r"(?:\.(\d+)(\.gz)?)?", f)
        p = os.path.join(folder, f)
        if m and os.path.getmtime(p) >= since.timestamp():
            out.append((int(m.group(1) or 0), p))
    return [p for _, p in sorted(out, reverse=True)]


_MON = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}


def _time(ts, cache={}):
    """'31/Dec/2026:23:59:01 +0000' -> datetime. Hours are cached: strptime on a million lines takes minutes."""
    key = ts[:14] + ts[20:]
    if key not in cache:
        cache[key] = datetime.strptime(ts[:14] + ":00:00" + ts[20:], "%d/%b/%Y:%H:%M:%S %z")
    return cache[key] + timedelta(minutes=int(ts[15:17]), seconds=int(ts[18:20]))


def read(box, start, end):
    """Every request from start up to end as (site, row), without the box's own. Unreadable files raise:
    a report built on half a log must fail, not look quiet."""
    names = {s: s for s in box.sites} | {"www." + s: s for s in box.sites}
    skip = {}
    for path, fixed in box.logs:
        for p in log_files(path, start):
            with (gzip.open if p.endswith(".gz") else open)(p, "rt", errors="replace") as fh:
                for line in fh:
                    # Cheap checks first: most lines are the owner's own dashboard and the box's checks.
                    w = line.split(" ", 2)
                    if len(w) < 3 or (fixed is None and w[0].split(":", 1)[0].lower() not in names):
                        continue
                    ip = w[0] if fixed else w[1]
                    if ip not in skip:
                        skip[ip] = box.skip(ip)
                    if skip[ip] and not (skip[ip] == "previews" and "facebookexternalhit" in line):
                        continue
                    m = LINE.match(line)
                    if not m:
                        continue
                    vhost, ip, ts, req, status, ref, ua, host = m.groups()
                    if ip not in skip:          # a site's own log can still name the site first
                        skip[ip] = box.skip(ip)
                    if skip[ip] and not (skip[ip] == "previews" and "facebookexternalhit" in line):
                        continue
                    try:
                        dt = _time(ts)
                    except ValueError:
                        continue
                    if dt < start or dt >= end:
                        continue
                    site = fixed or names[vhost.lower()]
                    if fixed is None and names.get((host or "").lower().split(":")[0]) != site:
                        continue            # asked for a bare address or another name: not a visit to this site
                    q = req.split(" ")
                    path_ = q[1] if len(q) > 1 else req[:60]
                    yield site, {"ip": ip, "dt": dt, "path": path_, "status": status, "ref": ref, "ua": ua,
                                 "refused": status == "403"}


def clean(path):
    return path.split("?", 1)[0]


def is_page(box, r):
    if r["status"] not in SERVED or r["refused"]:
        return False
    p = clean(r["path"])
    known = box.page_paths          # the same few addresses come back hundreds of thousands of times
    if p not in known:
        known[p] = not (box.asset.search(p) or FILES_TOO.search(p) or MACHINE_FILES.match(p)
                        or (box.not_page and box.not_page.search(p)) or (box.signin and box.signin.search(p)))
    return known[p]


def styled(r):
    p = clean(r["path"])
    return r["status"] in SERVED and bool(vc.STYLE_OR_SCRIPT.search(p) or p.endswith(".css.php"))


def most_within(events, seconds):
    """The most different things in any stretch of `seconds`. events = [(time, thing)], sorted."""
    best, i, seen = 0, 0, Counter()
    for j, (t, x) in enumerate(events):
        seen[x] += 1
        while (t - events[i][0]).total_seconds() > seconds:
            seen[events[i][1]] -= 1
            if not seen[events[i][1]]:
                del seen[events[i][1]]
            i += 1
        best = max(best, len(seen))
    return best


class Result:
    """verdicts {(site, ip): verdict}, rows {site: [rows]} of the window, earlier = link previews already seen
    before it, first = first log line time, missing = lists that could not be read."""


def sort_visitors(box, start, end, keep_rows=False):
    """Judge every address that used a browser name between start and end, looking back LOOKBACK_DAYS."""
    lists, res = make_lists(box), Result()
    hits, before = defaultdict(list), defaultdict(set)      # (site, ip) -> rows; site -> addresses that had the files
    rows, preview_rows = defaultdict(list), defaultdict(list)
    nets, pages, seen_on = defaultdict(set), defaultdict(list), defaultdict(list)
    owner = set()
    for site, r in read(box, start - timedelta(days=LOOKBACK_DAYS), end):
        ip, now = r["ip"], r["dt"] >= start
        if now and keep_rows:
            rows[site].append(r)
        bot, preview = agent(box, r["ua"])
        if preview and not now:
            preview_rows[site].append(r)
        if r["status"] == "200" and box.owner and box.owner.search(r["path"]) and not box.asset.search(clean(r["path"])):
            owner.add(ip)
        if bot:
            continue
        if now:
            hits[(site, ip)].append(r)
        elif styled(r):
            before[site].add(ip)
        if is_page(box, r):
            nets[small_net(ip)].add(ip)
            if now:
                key = "app" if box.app and box.app.search(r["path"]) else clean(r["path"])
                pages[(site, ip)].append((r["dt"], key))
                seen_on[ip].append((r["dt"], site))
    for ev in (*pages.values(), *seen_on.values()):
        ev.sort(key=lambda e: e[0])
    relay = {ip: box.relay(ip) for _, ip in hits}
    fast = {}
    for (site, ip), ev in pages.items():
        fast[ip] = max(fast.get(ip, 0), most_within(ev, FAST_SECONDS))
    hop = {ip: most_within(ev, SITES_SECONDS) for ip, ev in seen_on.items()}
    res.verdicts = {}
    for (site, ip), h in hits.items():
        org = box.org(ip)
        centre = bool(org) and not relay[ip] and bool(box.hosting.search(org) or MORE_HOSTING.search(org))
        lists.hosting_asns, lists.relay = ({1: org} if centre else {}), ({ip} if relay[ip] else ())
        mine = box.mine(ip) or ("You (signed in)" if ip in owner else "")
        # FFC's rules know styles by their ending; here some are made by PHP (contact.css.php).
        view = [{**r, "path": clean(r["path"])[:-4]} if clean(r["path"]).endswith(".css.php") else r for r in h]
        v = vc.assess(ip, view, 1 if org else None, lists, before[site], bool(mine), lambda r: is_page(box, r))
        v.update(known=mine, key="", org=org, n=len(h))
        ev = pages.get((site, ip), [])
        real = v["tier"] in (vc.PERSON, vc.PROBABLY, vc.UNCLEAR)
        if mine:
            v["tier"] = vc.PERSON
        elif box.monitor(ip):
            v.update(tier=vc.IGNORE, why="monitor", key="monitor")
        elif v["tier"] == vc.SEARCH:
            v["key"] = "search"
        elif v["why"] == vc.PREVIEW_WHY:
            v["key"] = "preview"
        elif v["why"].startswith("says it is ") and v["why"] != "says it is a bot":
            v["key"] = "fakeengine"
        elif v["why"] == "says it is a bot" or any(TOOL.search(r["ua"]) for r in h):
            v.update(tier=vc.IGNORE, why="says it is a tool", key="tool")
        elif v["why"] == "got no page":
            got = box.signin and any(r["status"] in SERVED and not r["refused"] and box.signin.search(clean(r["path"]))
                                     and not box.asset.search(clean(r["path"])) for r in h)
            v["key"] = "signin" if got else "nopage"
        elif any(FAKE_REF.search(r["ref"]) for r in h):
            v.update(tier=vc.IGNORE, why="made-up search referrer", key="fakeref")
        elif real and not relay[ip]:
            # These judge the address across the whole box: a crawler on one site is a crawler on the next.
            if fast.get(ip, 0) >= FAST_PAGES:
                v.update(tier=vc.IGNORE, why=f"{fast[ip]} pages in {FAST_SECONDS} seconds", key="fast")
            elif hop.get(ip, 0) >= SITES_COUNT:
                v.update(tier=vc.IGNORE, why=f"{hop[ip]} sites in a minute", key="sites")
            elif len(nets[small_net(ip)]) >= FLEET:
                v.update(tier=vc.IGNORE, why=f"{len(nets[small_net(ip)])} addresses on one network", key="fleet")
            elif centre:
                read_on = (len({p for _, p in ev}) >= CENTRE_PAGES
                           and (ev[-1][0] - ev[0][0]).total_seconds() >= CENTRE_SECONDS)
                if not (v["browser"] == "styles" and (v["search_from"] or read_on)):
                    v.update(tier=vc.IGNORE, why="data centre, no sign of a person", key="centre")
        elif v["tier"] == vc.IGNORE and not v["key"]:
            v["key"] = "centre"
        res.verdicts[(site, ip)] = v
    res.lists, res.rows, res.missing, res.owner = lists, rows, list(lists.missing), owner
    res.earlier = dict(preview_rows)
    return res


RELAY_SOURCE = "iCloud Private Relay"
# These fetch the preview from the app's own servers, several at once, so the address says nothing about who
# shared it and one share must not count once per server. iMessage, WhatsApp and unnamed apps use the phone.
SERVER_APPS = ("Facebook", "X / Twitter", "Slack", "Telegram", "Discord", "LinkedIn", "Skype / Teams")


def preview_events(box, rows, known):
    """Link previews that can be someone passing a page on, as events: a public page, really served. Meta's
    crawler reading robots.txt and previews of sign-in pages are not. Each event also has "kind":
    "own" (the owner's phone), "relay" (Private Relay hides whose), "app" (the app's servers) or "phone"."""
    use = []
    for r in rows:
        p = clean(r["path"])
        if (not agent(box, r["ua"])[1] or r["status"] not in SERVED or MACHINE_FILES.match(p) or box.monitor(r["ip"])
                or any(x and x.search(p) for x in (box.private, box.signin, box.app))):
            continue
        app = vc.preview_app(r["ua"])
        kind = ("own" if r["ip"] in known or box.mine(r["ip"]) else "app" if app in SERVER_APPS
                else "relay" if box.relay(r["ip"]) else "phone")
        use.append({**r, "ip": {"own": "own", "app": "servers", "relay": RELAY_SOURCE}.get(kind, r["ip"])})
    kinds = {"own": "own", "servers": "app", RELAY_SOURCE: "relay"}
    return [{**e, "kind": kinds.get(e["ip"], "phone")} for e in vc.share_events(use)]


def shares(box, rows, earlier=(), known=()):
    """(possible shares, refreshed previews) among one site's rows; `earlier` = its previews in the days before.
    FFC's rule: the first preview from a phone or household may be a share, later ones are the phone refreshing
    it. Private Relay gives a phone a new address every time, so there only the first per site can count, and
    none once the owner's own phone has fetched one: that phone also refreshes through the relay."""
    seen, first, again = set(), [], []
    for e in preview_events(box, earlier, known):
        seen.add((e["app"], e["source"]))
    for e in preview_events(box, rows, known):
        key = (e["app"], e["source"])
        if e["kind"] == "app":
            first.append(e)
        elif e["kind"] != "own":
            old = key in seen or (e["kind"] == "relay" and (e["app"], "own") in seen)
            (again if old else first).append(e)
        seen.add(key)
    return first, again


def counted(v):
    return v is not None and not v["known"] and v["tier"] in (vc.PERSON, vc.PROBABLY)


def left_out(res, site=None):
    """[(words, addresses, requests)] for everything that used a browser name but is not a visitor."""
    ips, req = defaultdict(set), Counter()
    for (s, ip), v in res.verdicts.items():
        if (site is None or s == site) and v["key"] in REASONS and not v["known"]:
            ips[v["key"]].add(ip)
            req[v["key"]] += v["n"]
    return [(REASONS[k], len(ips[k]), req[k]) for k in REASONS if ips[k]]


def unclear(res, site):
    return [ip for (s, ip), v in res.verdicts.items() if s == site and v["tier"] == vc.UNCLEAR and not v["known"]]


def apply_daily(res, site, rows):
    """Mark the daily email's own rows with the verdicts: anyone not counted becomes a bot row, and the
    owner's signed-in addresses become "You". Returns the parts of the "Not counted as visitors" box."""
    for r in rows:
        v = res.verdicts.get((site, r["ip"]))
        if r["bot"]:
            continue
        if v is None:
            continue                    # not in the sorted window (a second either side): keep the old view
        if v["known"]:
            r["known"] = r.get("known") or v["known"]
        elif not counted(v):
            r["bot"] = True
            if v["key"] != "nopage":    # it did get a page: before ROP-463 it was counted as a visitor
                r["sorted"] = v["key"] or "unclear"
    return {"reasons": left_out(res, site), "unclear": len(unclear(res, site))}
