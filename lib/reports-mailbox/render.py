#!/usr/bin/python3 -I
"""reports-mailbox dashboard: writes a static page from reports.db.

Runs in the same sandbox as the parser (no network, unprivileged). The page is plain HTML with
one stylesheet and no scripts; every value that came from a message is HTML-escaped and shown
as text only. Apache serves it behind an address restriction and a login.
"""
import html, ipaddress, json, os, sqlite3, sys, time, zlib
sys.path.insert(0, "/usr/local/lib/reports-mailbox")     # -I leaves the script folder off the path
import senders
from datetime import datetime
from zoneinfo import ZoneInfo

BASE = "/var/lib/reports-mailbox"
CONF = "/etc/reports-mailbox/config.json"
AUTH = "/etc/reports-mailbox/authorised.json"      # written daily by spf-snapshot.py
GEO = "/var/lib/site-visitor-report/geo"           # local GeoLite2 files, no lookups leave the box
DB = BASE + "/reports.db"
OUT = "/var/www/reports.robertpowell.co/public_html"
UK = ZoneInfo("Europe/London")

CSS = """
:root{--bg:#0f1419;--card:#1e252d;--line:#30363d;--fg:#fff;--muted:#8b949e;--accent:#58a6ff;
--good:#3fb950;--warn:#d29922;--bad:#f85149}
*{box-sizing:border-box}
body{background:var(--bg);color:var(--fg);font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;margin:0;padding:20px;font-size:14px;line-height:1.45}
.container{max-width:1100px;margin:0 auto}
.header{padding:10px 0 22px;border-bottom:1px solid var(--line);margin-bottom:26px}
.header h1{margin:0 0 4px;font-size:26px;font-weight:600}
.header p{color:var(--muted);margin:0}
.signout{color:var(--muted);text-decoration:none;border:1px solid var(--line);border-radius:8px;padding:6px 12px;font-size:13px;margin-top:4px}
.signout:hover{color:var(--fg);border-color:var(--muted)}
.section-title{color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:1px;margin:34px 0 12px;padding-bottom:8px;border-bottom:1px solid var(--line)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:14px}
.tile{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:16px 18px}
.tile .label{color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.6px}
.tile .value{font-size:30px;font-weight:600;margin:6px 0 2px;font-variant-numeric:tabular-nums}
.tile .sub{color:var(--muted);font-size:13px}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;overflow-x:auto}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:9px 14px;border-bottom:1px solid var(--line);vertical-align:top;white-space:nowrap}
th{color:var(--muted);font-size:12px;font-weight:600;text-transform:uppercase;letter-spacing:.5px;white-space:nowrap}
tr:last-child td{border-bottom:0}
td.num,th.num{text-align:right}
td.wrap{white-space:normal;word-break:break-word;min-width:200px;max-width:340px}
.muted{color:var(--muted)}
.days-low{color:var(--bad);font-weight:700}
.pill{display:inline-block;border:1px solid var(--line);border-radius:999px;padding:1px 9px;font-size:12px;white-space:nowrap}
.pill::before{font-weight:700;margin-right:5px}
.pill.good{border-color:var(--good)}.pill.good::before{content:"\\2713";color:var(--good)}
a.todo{display:inline-block;margin-top:4px;color:var(--bad);font-weight:600;text-decoration:underline}
a.seen{display:inline-block;margin-top:4px;color:var(--warn);text-decoration:underline}
.section-title{scroll-margin-top:12px}
.pill.warn{border-color:var(--warn)}.pill.warn::before{content:"!";color:var(--warn)}
.pill.bad{border-color:var(--bad)}.pill.bad::before{content:"\\2715";color:var(--bad)}
.pill.info::before{content:"\\2022";color:var(--muted)}
.empty{padding:16px 18px;color:var(--muted)}
.nav{float:right;margin-top:4px}
.nav a{color:var(--muted);text-decoration:none;border:1px solid var(--line);border-radius:8px;padding:6px 12px;font-size:13px;margin-left:8px;display:inline-block}
.nav a:hover{color:var(--fg);border-color:var(--muted)}
.nav a.here{color:var(--fg);border-color:var(--accent)}
.chart{padding:16px 12px 8px}
.chart svg{display:block;width:100%;height:auto;min-width:560px}
.chart .bar{fill:var(--accent)}
.chart .bar.zero{fill:var(--line)}
.chart text{fill:var(--muted);font-size:12px;font-family:inherit}
.chart text.val{fill:var(--fg);font-size:12px}
.chart line{stroke:var(--line);stroke-width:1}
.chart line.grid{stroke-dasharray:3 4}
.chart .bar.now{opacity:.45}
.note a{color:var(--accent)}
.note{color:var(--muted);font-size:13px;margin:8px 2px 0}
footer{color:var(--muted);font-size:12px;margin:36px 0 10px;padding-top:14px;border-top:1px solid var(--line)}
@media (max-width:640px){body{padding:12px}th,td{padding:8px 9px}.tile .value{font-size:26px}}
"""

e = lambda v: html.escape("" if v is None else str(v), quote=True)


def when(ts):
    if not ts:
        return "never"
    return datetime.fromtimestamp(ts, UK).strftime("%-d %b %H:%M")


def ago(sec):
    sec = max(0, int(sec))
    if sec < 5400:
        return "%d min" % (sec // 60)
    if sec < 172800:
        return "%d h" % round(sec / 3600)
    return "%d days" % round(sec / 86400)


LATEST = 20        # rows in "Latest mail"; every other table is grouped and capped at 30-40 rows


class Safe(str):
    """HTML this script built itself. Everything else is escaped when it is written out, so text taken
    from mail (a subject, a sender) can never be written as markup, whatever it starts with."""


def pill(kind, label):
    return Safe('<span class="pill %s">%s</span>' % (kind, e(label)))


def table(head, rows, empty):
    if not rows:
        return '<div class="card"><div class="empty">%s</div></div>' % e(empty)
    out = ['<div class="card"><table><thead><tr>']
    for h in head:
        num = h.endswith("#")
        out.append('<th%s>%s</th>' % (' class="num"' if num else "", e(h.rstrip("#"))))
    out.append("</tr></thead><tbody>")
    for r in rows:
        out.append("<tr>")
        for h, c in zip(head, r):
            cls = "num" if h.endswith("#") else ("wrap" if isinstance(c, str) and len(c) > 40 and not isinstance(c, Safe) else "")
            cell = c if isinstance(c, Safe) else e("{:,}".format(c) if isinstance(c, int) and h.endswith("#") else c)
            out.append('<td%s>%s</td>' % (' class="%s"' % cls if cls else "", cell))
        out.append("</tr>")
    out.append("</tbody></table></div>")
    return "".join(out)


def tile(label, value, sub):
    return '<div class="tile"><div class="label">%s</div><div class="value">%s</div><div class="sub">%s</div></div>' % (
        e(label), e(value), sub)


def load_authorised():
    """domain -> list of networks its SPF record allows. Empty if the snapshot is missing."""
    try:
        with open(AUTH) as f:
            doms = json.load(f)["domains"]
    except (OSError, ValueError, KeyError):
        return None
    out = {}
    for d, nets in doms.items():
        out[d] = []
        for n in nets:
            try:
                out[d].append(ipaddress.ip_network(n, strict=False))
            except ValueError:
                pass
    return out


def is_ours(auth, domain, ip):
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(a.version == n.version and a in n for n in auth.get(domain, ()))


class Geo:
    """Who runs the network an address is on, and where, from the box's local GeoLite2 files."""
    def __init__(self):
        self.asn = self.city = None
        try:
            import maxminddb
            self.asn = maxminddb.open_database(GEO + "/GeoLite2-ASN.mmdb")
            self.city = maxminddb.open_database(GEO + "/GeoLite2-City.mmdb")
        except Exception:
            pass

    def where(self, ip):
        org = country = ""
        try:
            if self.asn:
                org = (self.asn.get(ip) or {}).get("autonomous_system_organization", "")
            if self.city:
                country = ((self.city.get(ip) or {}).get("country") or {}).get("names", {}).get("en", "")
        except Exception:
            pass
        return ", ".join(x for x in (org, country) if x) or "unknown"


def did(counts):
    """{'reject': 3, 'none': 1} -> 'rejected 3, delivered 1'"""
    names = {"reject": "rejected", "quarantine": "sent to spam", "none": "delivered"}
    return ", ".join("%s %d" % (names.get(k, k), v) for k, v in sorted(counts.items(), key=lambda x: -x[1]))


def nav(here):
    link = lambda key, href, label: '<a%s href="%s">%s</a>' % (' class="here"' if key == here else "", href, label)
    return ('<div class="nav">' + link("now", "/", "Last 30 days") + link("history", "/history.html", "History")
            + link("certs", "/certificates.html", "Certificates")
            + '<a class="signout" href="/auth/logout">Sign out</a></div>')


def day(ts):
    return datetime.fromtimestamp(ts, UK).strftime("%-d %b %Y") if ts else ""


def bar_chart(points):
    """points: [(label, value)]. One series, drawn as inline SVG (no scripts, no inline styles)."""
    W, H, top, base = 720, 230, 26, 190
    top_v = max([v for _, v in points] + [1])
    step = (W - 20) / len(points)
    bw = min(40, step * 0.62)
    out = ['<svg viewBox="0 0 %d %d" role="img" aria-label="Forged messages by month">' % (W, H),
           '<line x1="10" y1="%d" x2="%d" y2="%d"/>' % (base, W - 10, base)]
    for i, (label, v) in enumerate(points):
        cx = 10 + step * (i + 0.5)
        h = 0 if not v else max(3, (base - top) * v / top_v)
        out.append('<rect class="bar%s" x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="3"><title>%s: %s messages</title></rect>'
                   % ("" if v else " zero", cx - bw / 2, base - (h or 2), bw, h or 2, e(label), "{:,}".format(v)))
        out.append('<text class="val" x="%.1f" y="%.1f" text-anchor="middle">%s</text>' % (cx, base - (h or 2) - 6, "{:,}".format(v)))
        out.append('<text x="%.1f" y="%d" text-anchor="middle">%s</text>' % (cx, base + 18, e(label.split()[0])))
        if i in (0, len(points) - 1) or label.split()[0] == "Jan":
            out.append('<text x="%.1f" y="%d" text-anchor="middle">%s</text>' % (cx, base + 34, e(label.split()[1])))
    out.append("</svg>")
    return Safe('<div class="card chart">' + "".join(out) + "</div>")


def trend(q, sorter, now):
    """Forged messages over time for the main page: a bar a week for 52 weeks, and each recent
    period set against the one before it. Same sorting as everywhere else (senders.py)."""
    from datetime import timedelta
    today = datetime.fromtimestamp(now, UK).date()
    this_week = today - timedelta(days=today.weekday())
    weeks = [this_week - timedelta(weeks=i) for i in range(51, -1, -1)]
    per_week = {w: 0 for w in weeks}
    spans = [("Last 7 days", 7), ("Last 30 days", 30), ("Last 90 days", 90)]
    cur = {n: [0, set()] for _, n in spans}
    prev = {n: [0, set()] for _, n in spans}
    first = None
    for dom_, ip, n, dk, t0, t1 in q(
            "SELECT r.domain, w.source_ip, coalesce(w.count,0), coalesce(w.dkim,''), r.date_begin, r.date_end "
            "FROM dmarc_rows w JOIN dmarc_reports r ON r.id=w.report"):
        first = t0 if first is None else min(first, t0)
        if sorter.kind(dom_, ip, dk == "pass", t0)[0] != "forger":
            continue
        d = datetime.fromtimestamp(t0, UK).date()
        w = d - timedelta(days=d.weekday())
        if w in per_week:
            per_week[w] += n
        for _, days in spans:
            box = cur if t1 > now - days * 86400 else prev if t1 > now - 2 * days * 86400 else None
            if box is not None:
                box[days][0] += n
                box[days][1].add(ip)
    rows = []
    for name, days in spans:
        a, b = cur[days][0], prev[days][0]
        if first is None or first > now - 2 * days * 86400:
            change = pill("info", "No earlier records to compare")
        elif a == b:
            change = pill("good", "None in either") if not a else pill("info", "No change")
        elif a < b:
            change = pill("good", "Down %d%%" % round(100 * (b - a) / b))
        else:
            change = pill("warn", "Up %d%%" % round(100 * (a - b) / b) if b else "Up from none")
        rows.append((name, a, len(cur[days][1]), "the %d days before" % days, b, len(prev[days][1]), change))
    total = sum(per_week.values())
    peak = max(weeks, key=lambda w: per_week[w])
    quiet = 0                        # whole weeks in a row with nothing forged, counting back from last week
    for w in reversed(weeks[:-1]):
        if per_week[w]:
            break
        quiet += 1

    # ---- the chart: inline SVG, no scripts, no inline styles
    W, H, left, top, base = 720, 240, 50, 22, 190
    top_v = max(per_week.values()) or 1
    mag = 10 ** (len(str(top_v)) - 1)
    ceil_v = next(m * mag for m in (1, 2, 3, 4, 5, 6, 8, 10) if m * mag >= top_v)
    step = (W - left - 10) / len(weeks)
    bw = step * 0.7
    out = ['<svg viewBox="0 0 %d %d" role="img" aria-label="Forged messages by week, last 52 weeks">' % (W, H)]
    for frac in (0.5, 1):
        y = base - (base - top) * frac
        out.append('<line class="grid" x1="%d" y1="%.1f" x2="%d" y2="%.1f"/>' % (left, y, W - 10, y))
        out.append('<text x="%d" y="%.1f" text-anchor="end">%s</text>' % (left - 6, y + 4, "{:,}".format(int(ceil_v * frac))))
    out.append('<text x="%d" y="%d" text-anchor="end">0</text>' % (left - 6, base + 4))
    out.append('<line x1="%d" y1="%d" x2="%d" y2="%d"/>' % (left, base, W - 10, base))
    labelled = sorted(weeks, key=lambda w: -per_week[w])[:3]
    for i, w in enumerate(weeks):
        v = per_week[w]
        cx = left + step * (i + 0.5)
        h = 2 if not v else max(4, (base - top) * v / ceil_v)
        cls = "bar" + ("" if v else " zero") + (" now" if w == this_week else "")
        out.append('<rect class="%s" x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="2"><title>Week of %s: %s messages%s</title></rect>'
                   % (cls, cx - bw / 2, base - h, bw, h, w.strftime("%-d %b %Y"), "{:,}".format(v),
                      " (week not finished)" if w == this_week else ""))
        if v and w in labelled and v >= ceil_v * 0.04:
            out.append('<text class="val" x="%.1f" y="%.1f" text-anchor="middle">%s</text>' % (cx, base - h - 5, "{:,}".format(v)))
        if w.day <= 7:               # the first week that starts in a month carries the month's name
            out.append('<text x="%.1f" y="%d" text-anchor="middle">%s</text>' % (cx, base + 18, w.strftime("%b")))
            if w.month == 1 or w == next(x for x in weeks if x.day <= 7):
                out.append('<text x="%.1f" y="%d" text-anchor="middle">%s</text>' % (cx, base + 34, w.strftime("%Y")))
    out.append("</svg>")
    chart = '<div class="card chart">' + "".join(out) + "</div>"
    if not total:
        summary = "No forged mail has been reported in the last 52 weeks."
    else:
        summary = "%s forged messages reported in the last 52 weeks; the worst week began %s (%s). " % (
            "{:,}".format(total), peak.strftime("%-d %b %Y"), "{:,}".format(per_week[peak]))
        summary += ("Nothing forged in the last %d full weeks." % quiet if quiet > 1 else
                    "Nothing forged last week." if quiet == 1 else
                    "Last week: %s." % "{:,}".format(per_week[weeks[-2]]))
        summary += " This week so far: %s." % "{:,}".format(per_week[this_week])
    return "".join([
        '<div class="section-title" id="trend">Forged messages: the trend, week by week for a year</div>', chart,
        '<p class="note">%s</p>' % e(summary),
        table(["Period", "Forged messages#", "Forging servers#", "Compared with", "Forged messages then#", "Forging servers then#", "Change"], rows, ""),
        '<p class="note">One bar is one week, Monday to Sunday, counted by the day the mail was sent; the faint last bar is '
        'the week still in progress. A week with nothing forged shows as a grey dash; a very small week next to a very large '
        'one is drawn just tall enough to see, so hold the pointer over a bar for its exact figure. Receivers report a day '
        'behind, so the newest day or two can still rise. "Forged" means the same as in the table below. Month by month, '
        'with networks and countries, is on the <a href="/history.html">History</a> page.</p>'])


def history(q, sorter, geo, conf, now):
    """The long view: who sent as our domains over the last 13 months. Fixed size, like the main page."""
    t = datetime.fromtimestamp(now, UK)
    y, m = t.year, t.month
    months = []
    for _ in range(13):
        months.append((y, m))
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    months.reverse()
    since = int(datetime(months[0][0], months[0][1], 1, tzinfo=UK).timestamp())
    blank = lambda: {"all": 0, "ours": 0, "fwd": 0, "own": 0, "bad": 0, "ips": set(), "did": {}, "first": None, "last": None, "doms": set()}
    by_month = {k: blank() for k in months}
    by_dom, by_net, by_ip, by_country = {}, {}, {}, {}
    first_report = None
    for dom_, ip, n, dk, disp, t0 in q(
            "SELECT r.domain, w.source_ip, coalesce(w.count,0), coalesce(w.dkim,''), coalesce(w.disposition,'?'), r.date_begin "
            "FROM dmarc_rows w JOIN dmarc_reports r ON r.id=w.report WHERE r.date_begin>=?", since):
        first_report = t0 if first_report is None else min(first_report, t0)
        d = datetime.fromtimestamp(t0, UK)
        mo = by_month.get((d.year, d.month))
        do = by_dom.setdefault(dom_, blank())
        kind = sorter.kind(dom_, ip, dk == "pass", t0)[0]
        kind = {"ours": "ours", "forwarded": "fwd", "forger": "bad"}.get(kind, "own")
        targets = [x for x in (mo, do) if x is not None]
        if kind == "bad":
            where = geo.where(ip)
            org, _, country = where.rpartition(", ") if ", " in where else (where, "", "")
            targets += [by_net.setdefault(org or "unknown", blank()), by_ip.setdefault((dom_, ip, where), blank()),
                        by_country.setdefault(country or "unknown", blank())]
        for x in targets:
            x["all"] += n
            x[kind] += n
            if kind == "bad":
                x["ips"].add(ip)
                x["doms"].add(dom_)
                x["did"][disp] = x["did"].get(disp, 0) + n
                x["first"] = t0 if x["first"] is None else min(x["first"], t0)
                x["last"] = t0 if x["last"] is None else max(x["last"], t0)
    label = lambda k: datetime(k[0], k[1], 1).strftime("%b %Y")
    month_rows = [(label(k), v["all"], v["ours"], v["fwd"], v["own"], v["bad"], len(v["ips"]), did(v["did"]) or "-")
                  for k, v in reversed(list(by_month.items()))]
    dom_rows = [(d, v["all"], v["ours"], v["fwd"], v["own"], v["bad"], len(v["ips"]), did(v["did"]) or "-", day(v["last"]) or "never")
                for d, v in sorted(by_dom.items(), key=lambda x: (-x[1]["bad"], -x[1]["all"]))]
    net_rows = [(k, len(v["ips"]), v["bad"], ", ".join(sorted(v["doms"]))[:70], did(v["did"]), day(v["first"]), day(v["last"]))
                for k, v in sorted(by_net.items(), key=lambda x: -x[1]["bad"])[:30]]
    ip_rows = [(k[0], k[1], k[2], v["bad"], did(v["did"]), day(v["first"]), day(v["last"]))
               for k, v in sorted(by_ip.items(), key=lambda x: -x[1]["bad"])[:30]]
    country_rows = [(k, len(v["ips"]), v["bad"]) for k, v in sorted(by_country.items(), key=lambda x: -x[1]["bad"])[:15]]
    total_bad = sum(v["bad"] for v in by_dom.values())
    total_ips = len(set().union(*[v["ips"] for v in by_dom.values()])) if by_dom else 0
    total_all = sum(v["all"] for v in by_dom.values())
    rejected = sum(v["did"].get("reject", 0) for v in by_dom.values())
    tiles = [
        tile("Messages reported", "{:,}".format(total_all), "across %d domains since %s" % (len(by_dom), e(day(first_report) or "no reports yet"))),
        tile("Forging servers", "{:,}".format(total_ips), "sent %s messages forging our domains" % "{:,}".format(total_bad)),
        tile("Rejected by receivers", "{:,}".format(rejected),
             ("%d%% of the forged mail" % round(100 * rejected / total_bad)) if total_bad else "nothing to reject"),
        tile("Networks involved", "{:,}".format(len(by_net)), "hosting and broadband providers"),
    ]
    page = ['<!doctype html><html lang="en-GB"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<meta name="robots" content="noindex, nofollow"><meta http-equiv="refresh" content="3600">'
            '<link rel="icon" type="image/svg+xml" href="/auth/favicon.svg?v=1"><link rel="stylesheet" href="/dashboard.css?v=%d"><title>History - Reports mailbox</title></head><body>'
            '<div class="container"><div class="header">%s<h1>History</h1>'
            '<p>Who sent mail as our domains, last 13 months &middot; updated %s</p></div>' % (
                zlib.crc32(CSS.encode()), nav("history"), e(when(now))),
            '<div class="tiles">', "".join(tiles), "</div>",
            '<div class="section-title">Forged messages by month</div>',
            bar_chart([(label(k), v["bad"]) for k, v in by_month.items()]),
            '<div class="section-title">Month by month</div>',
            table(["Month", "Messages#", "Our servers#", "Forwarded genuine#", "Ours, failed checks#", "Forged#", "Forging servers#", "Receivers did with forged"], month_rows, ""),
            '<div class="section-title">By domain, last 13 months</div>',
            table(["Domain", "Messages#", "Our servers#", "Forwarded genuine#", "Ours, failed checks#", "Forged#", "Forging servers#", "Receivers did with forged", "Last forged"],
                  dom_rows, "No DMARC reports on record."),
            '<div class="section-title">Networks the forged mail came from, top 30</div>',
            table(["Network", "Servers#", "Messages#", "Domains used", "Receivers did", "First seen", "Last seen"], net_rows,
                  "No server outside our own sent mail as one of our domains."),
            '<p class="note">A network is the hosting or broadband company the sending address belongs to. '
            'This is who an abuse report goes to. %d networks in all.</p>' % len(by_net),
            '<div class="section-title">Busiest forging servers, top 30</div>',
            table(["Domain used", "Sending address", "Network", "Messages#", "Receivers did", "First seen", "Last seen"], ip_rows, "None."),
            '<div class="section-title">By country, top 15</div>',
            table(["Country", "Servers#", "Messages#"], country_rows, "None."),
            '<p class="note">How to read this page: a server counts as ours if it is on the domain\'s list of allowed servers '
            '<em>as that list stands today</em>. "Ours, failed checks" is our own mail from a past server, an unsigned '
            'forward or a recipient\'s mail filter. "Forged" is everything else that used our domain. '
            '"Forwarded genuine" is our own signed mail passed on by someone else\'s server. Figures come from the DMARC reports '
            'receivers send us, so they cover only mail sent to receivers that report. Times are UK time.</p>',
            '</div></body></html>']
    return "".join(page)


def days_left(nb, na, now, current):
    """'Days left' cell (ROP-417, RoPo 20 Dec 2026): red when under a quarter of the certificate's
    validity period remains. Only the newest certificate for a set of names is the one in use; an
    older one has been replaced, so its clock running down is not a problem and it stays grey."""
    if not na:
        return ""
    left = na - now
    if left <= 0:
        return Safe('<span class="muted">expired</span>')
    if left < 2 * 86400:
        words = "%d h" % (left // 3600)
    elif left < 10 * 86400:
        words = "%.1f days" % (left / 86400)
    else:
        words = "%d days" % (left // 86400)
    if not current:
        return Safe('<span class="muted">%s, replaced</span>' % e(words))
    if nb and left < (na - nb) / 4:
        return Safe('<span class="days-low">%s</span>' % e(words))
    return words


CERT_PILLS = {"ok": "good", "problem": "bad", "pending": "warn", "old": "info"}
CERT_WORDS = {"ok": "Ours", "problem": "NOT OURS", "pending": "Being checked", "old": "Old notice"}


def certificates(q, conf, now):
    """The Certificates page. -> (html, counts) where counts feeds the tile on the front page."""
    verdicts = senders.load_json("/etc/reports-mailbox/cert-notes.json", {}).get("verdicts", {})
    d30 = now - 30 * 86400
    count = {"ok": 0, "problem": 0, "pending": 0, "old": 0}
    rows, problems, zones = [], [], {}
    certs = q("SELECT c.id, c.zone, c.log_date, c.issuer, c.not_before, c.not_after, c.names, m.received FROM cert_alerts c "
              "JOIN messages m ON m.id=c.message_id WHERE m.received>? ORDER BY c.log_date DESC, c.id DESC", d30)
    newest = {}                       # set of names -> not_before of the newest certificate for them
    for c in certs:
        key = tuple(sorted(json.loads(c[6])))
        newest[key] = max(newest.get(key, 0), c[4] or 0)
    for cid, zone, logged, issuer, nb, na, names, received in certs:
        v = verdicts.get(str(cid), {"v": "pending", "how": "waiting for the check"})
        count[v["v"]] = count.get(v["v"], 0) + 1
        org = (issuer or "").split("O=")[-1].split(",")[0][:40]
        row = (when(logged), zone or "?", ", ".join(json.loads(names))[:110], org, when(nb), day(na),
               days_left(nb, na, now, (nb or 0) == newest[tuple(sorted(json.loads(names)))]),
               pill(CERT_PILLS.get(v["v"], "info"), CERT_WORDS.get(v["v"], v["v"])), v["how"][:160])
        if v["v"] == "problem":
            problems.append(row)
        if len(rows) < 150:
            rows.append(row)
        z = zones.setdefault(zone or "?", {"n": 0, "bad": 0, "last": logged, "until": 0, "names": set()})
        z["n"] += 1
        z["bad"] += v["v"] == "problem"
        z["until"] = max(z["until"], na or 0)
        z["names"].update(json.loads(names))
    total = sum(count.values())
    for d in conf["own_domains"]:
        zones.setdefault(d, None)
    zone_rows = []
    for name, z in sorted(zones.items(), key=lambda kv: (kv[1] is None, kv[0])):
        if z is None:
            zone_rows.append((name, 0, 0, "", "", pill("info", "No notice yet")))
        else:
            zone_rows.append((name, z["n"], len(z["names"]), when(z["last"]), day(z["until"]),
                              pill("bad", "%d not ours" % z["bad"]) if z["bad"] else pill("good", "All ours")))
    exp = [(x["name"], x["every_hours"]) for x in conf.get("expected", []) if x.get("kind") == "certs"]
    last_notice = (q("SELECT max(received) FROM messages WHERE kind='certs' AND disposition='accepted'") or [(None,)])[0][0]
    tiles = [
        tile("Certificates, last 30 days", "{:,}".format(total), "across %d zones" % sum(1 for z in zones.values() if z)),
        tile("Not ours", "%d" % count["problem"],
             pill("bad", "Look at these now") if count["problem"] else pill("good", "Every certificate was ours")),
        tile("Being checked", "%d" % count["pending"],
             pill("warn", "Not confirmed yet") if count["pending"] else pill("good", "Nothing waiting")),
        tile("Last notice received", e(when(last_notice)) if last_notice else "never",
             "expected at least every %d hours" % exp[0][1] if exp else ""),
    ]
    page = ['<!doctype html><html lang="en-GB"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<meta name="robots" content="noindex, nofollow"><meta http-equiv="refresh" content="3600">'
            '<link rel="icon" type="image/svg+xml" href="/auth/favicon.svg?v=1"><link rel="stylesheet" href="/dashboard.css?v=%d"><title>Certificates - Reports mailbox</title></head><body>'
            '<div class="container"><div class="header">%s<h1>Certificates</h1>'
            '<p>Every certificate issued for our domains, as seen in the public certificate logs &middot; updated %s</p></div>' % (
                zlib.crc32(CSS.encode()), nav("certs"), e(when(now))),
            '<div class="tiles">', "".join(tiles), "</div>",
            '<div class="section-title">Certificates that are not ours</div>',
            table(["Logged", "Zone", "Names", "Issued by", "Valid from", "Valid until", "Days left", "Check", "Why"], problems,
                  "None. Every certificate in the last 30 days was one of ours."),
            '<p class="note">If one appears here, someone other than our three boxes obtained a certificate for one of our '
            'domains. Check the names, then the zone\'s DNS records and the Cloudflare account\'s recent activity.</p>',
            '<div class="section-title">Certificates issued, last 30 days</div>',
            table(["Logged", "Zone", "Names", "Issued by", "Valid from", "Valid until", "Days left", "Check", "How it was checked"], rows,
                  "No certificate notices have arrived."),
            '<p class="note">Most recent first, %d shown of %d. <strong>Days left</strong> turns red when less than a '
            'quarter of the certificate\'s life remains. Only the newest certificate for each set of names is the one in '
            'use; older ones show as replaced or expired.</p>' % (len(rows), total),
            '<div class="section-title">By zone, last 30 days</div>',
            table(["Zone", "Certificates#", "Names#", "Last logged", "Latest valid until", "Result"], zone_rows, ""),
            '<div class="section-title">How this works</div>',
            '<p class="note">Cloudflare watches the public certificate logs and sends a notice whenever a certificate is '
            'issued for one of our zones. Each notice is checked as it arrives. A certificate is <strong>ours</strong> when '
            'Let\'s Encrypt issued it and either this box holds it or one of its names is serving exactly that certificate. '
            'Our certificates last six days, so every name renews about twice a week.</p>'
            '<p class="note"><strong>You get a push alert when:</strong> a certificate comes from any issuer other than '
            'Let\'s Encrypt (at once); a certificate cannot be matched to one of our boxes within three hours; or no notice '
            'at all has arrived for three days, which would mean the notices have stopped reaching this box. '
            'Ordinary renewals raise nothing. Whether a certificate is renewing on time is a separate check, run every '
            'six hours on the ropo box.</p>',
            '<footer>Times are UK time. A notice that was already more than two days old when it arrived is recorded but '
            'not checked.</footer></div></body></html>']
    return "".join(page), {"total": total, "bad": count["problem"], "pending": count["pending"]}


def main():
    now = int(time.time())
    with open(CONF) as f:
        conf = json.load(f)
    db = sqlite3.connect("file:%s?mode=ro" % DB, uri=True, timeout=30)
    q = lambda sql, *a: db.execute(sql, a).fetchall()
    d1, d7, d30 = now - 86400, now - 7 * 86400, now - 30 * 86400

    # ---- expected arrivals
    exp_rows, overdue = [], 0
    for x in conf.get("expected", []):
        if x["kind"] == "dmarc":
            last = q("SELECT max(m.received) FROM dmarc_reports r JOIN messages m ON m.id=r.message_id WHERE r.domain=?",
                     x["domain"])[0][0]
        elif x["kind"] == "tlsrpt":
            last = q("SELECT max(m.received) FROM tls_policies p JOIN tls_reports r ON r.id=p.report "
                     "JOIN messages m ON m.id=r.message_id WHERE p.policy_domain=?", x["domain"])[0][0]
        else:
            last = q("SELECT max(received) FROM messages WHERE kind=? AND disposition='accepted' AND sender_name=?"
                     " AND subject LIKE ?", x["kind"], x.get("sender", ""), x.get("subject_like", "%"))[0][0]
        since = max(last or 0, x.get("since", 0))
        late = now - since > x["every_hours"] * 3600
        overdue += late
        if late:
            st = pill("bad", "Overdue by " + ago(now - since - x["every_hours"] * 3600))
        elif not last:
            st = pill("info", "Waiting for the first one")
        else:
            st = pill("good", "On time")
        exp_rows.append((x["name"], "every %d h" % x["every_hours"], when(last), st))

    # ---- headline numbers
    acc24 = q("SELECT count(*) FROM messages WHERE received>? AND disposition='accepted'", d1)[0][0]
    drop24 = q("SELECT count(*) FROM messages WHERE received>? AND disposition LIKE 'dropped%'", d1)[0][0]
    quar7 = q("SELECT count(*) FROM messages WHERE received>? AND disposition LIKE 'quarantined%'", d7)[0][0]
    FAIL = "(coalesce(w.dkim,'')<>'pass' AND coalesce(w.spf,'')<>'pass')"
    dm = q("SELECT coalesce(sum(w.count),0), coalesce(sum(CASE WHEN %s THEN w.count ELSE 0 END),0) "
           "FROM dmarc_rows w JOIN dmarc_reports r ON r.id=w.report WHERE r.date_end>?" % FAIL, d7)[0]
    tl = q("SELECT coalesce(sum(p.ok),0), coalesce(sum(p.failed),0) FROM tls_policies p JOIN tls_reports r "
           "ON r.id=p.report WHERE r.date_end>?", d7)[0]
    # ---- DMARC
    dmarc_dom_raw = q(
        "SELECT r.domain, count(DISTINCT r.id), sum(w.count), sum(CASE WHEN %s THEN w.count ELSE 0 END), "
        "group_concat(DISTINCT r.org), max(CASE WHEN %s THEN r.date_begin END) FROM dmarc_reports r "
        "LEFT JOIN dmarc_rows w ON w.report=r.id "
        "WHERE r.date_end>? GROUP BY r.domain ORDER BY r.domain" % (FAIL, FAIL), d30)
    dmarc_fail = q(
        "SELECT r.domain, w.source_ip, coalesce(w.header_from,''), sum(w.count), coalesce(w.dkim,'?'), coalesce(w.spf,'?'), "
        "coalesce(w.disposition,'?'), group_concat(DISTINCT r.org), max(r.date_end) FROM dmarc_rows w JOIN dmarc_reports r "
        "ON r.id=w.report WHERE r.date_end>? AND %s GROUP BY r.domain, w.source_ip, w.header_from "
        "ORDER BY sum(w.count) DESC LIMIT 40" % FAIL, d30)
    dmarc_fail = [(a, b, c, n, "DKIM %s, SPF %s" % (dk, sp), disp, orgs, when(t)) for a, b, c, n, dk, sp, disp, orgs, t in dmarc_fail]

    # ---- who sent as our domains: every reported sending address, compared with what each domain allows
    sorter, geo = senders.Sorter(conf), Geo()
    auth = sorter.auth
    groups = {}
    open_dom, open7 = {}, 0     # failed-both messages nobody has explained or looked at: these stay red (RP 23 Dec 2026)
    half = {}        # our own servers' mail that passed on one check only: delivered, so easy to miss (ROP-427)
    for dom_, ip, n, dk, disp, org, t0, t1, sp in q(
            "SELECT r.domain, w.source_ip, w.count, coalesce(w.dkim,''), coalesce(w.disposition,'?'), r.org, "
            "r.date_begin, r.date_end, coalesce(w.spf,'') FROM dmarc_rows w JOIN dmarc_reports r ON r.id=w.report "
            "WHERE r.date_end>?", d30):
        kind, what = sorter.kind(dom_, ip, dk == "pass", t0)
        seen = sorter.looked_at(dom_, ip, t0)
        if dk != "pass" and sp != "pass" and not seen and kind in ("ours", "forger", "former_late") and auth is not None:
            open_dom[dom_] = open_dom.get(dom_, 0) + (n or 0)
            if t1 > d7:
                open7 += n or 0
        if kind == "ours":
            failed = senders.half_failed(dk, sp)
            if failed and auth is not None:
                h = half.setdefault((dom_, ip, failed), {"n": 0, "days": set(), "orgs": set(), "first": t0, "last": t1, "open": False, "fixed": set()})
                h["open"] = h["open"] or not seen
                h["fixed"].add(sorter.fixed_on(dom_, ip, t0))
                h["n"] += n or 0
                h["days"].add(t0 // 86400)
                h["orgs"].add(org or "?")
                h["first"], h["last"] = min(h["first"], t0), max(h["last"], t1)
            continue
        kind = "own" if kind in senders.OWN_FAILED else kind
        g = groups.setdefault((dom_, ip, kind, what), {"n": 0, "did": {}, "orgs": set(), "first": t0, "last": t1, "open": False})
        g["open"] = g["open"] or not seen
        g["n"] += n or 0
        g["did"][disp] = g["did"].get(disp, 0) + (n or 0)
        g["orgs"].add(org or "?")
        g["first"], g["last"] = min(g["first"], t0), max(g["last"], t1)
    def rows_for(kind):
        sel = sorted(((k, g) for k, g in groups.items() if k[2] == kind), key=lambda x: (-x[1]["last"], -x[1]["n"]))
        return len(sel), sum(g["n"] for _, g in sel), [
            (k[0], k[1], k[3] if kind == "own" else (sorter.name(k[1]) or "no name"), geo.where(k[1]), g["n"], did(g["did"]),
             ", ".join(sorted(g["orgs"]))[:60], day(g["first"]), day(g["last"] - 1)) + (
                 (pill("bad", "New") if g["open"] else pill("warn", "Looked at"),) if kind == "forger" else ())
            for k, g in sel[:40]]   # a day's report ends at the next midnight
    not_ours_n, not_ours_msgs, not_ours = rows_for("forger")
    not_ours_open = sum(1 for k, g in groups.items() if k[2] == "forger" and g["open"])
    not_ours_seen = not_ours_n - not_ours_open
    dmarc_dom = [(d, n, tot or 0, (tot or 0) - (bad or 0),
                  pill("bad", "%d failed" % bad) if open_dom.get(d) else pill("warn", "%d failed, explained" % bad) if bad
                  else pill("good", "none failed"), day(lastbad) if lastbad else "", orgs)
                 for d, n, tot, bad, orgs, lastbad in dmarc_dom_raw]
    half_sel = sorted(half.items(), key=lambda x: (-x[1]["last"], -x[1]["n"]))
    def half_fixed(h):              # every failure in the row is covered by a review marked fixed
        return not h["open"] and None not in h["fixed"]
    half_rows = [(k[0], k[1], sorter.name(k[1]) or "no name",
                  pill("bad", k[2] + " failed") if h["open"] else
                  pill("good", "%s failed, fixed %s" % (k[2], datetime.fromtimestamp(max(h["fixed"]), ZoneInfo("UTC")).strftime("%-d %b"))) if half_fixed(h)
                  else pill("warn", k[2] + " failed, looked at"), h["n"], len(h["days"]),
                  ", ".join(sorted(h["orgs"]))[:60], day(h["first"]), day(h["last"] - 1)) for k, h in half_sel[:40]]
    half_recent = sum(1 for _, h in half_sel if h["last"] > d7 and h["open"])      # still happening: counts toward Needs attention
    half_seen = sum(1 for _, h in half_sel if h["last"] > d7 and not h["open"] and not half_fixed(h))
    half_done = sum(1 for _, h in half_sel if h["last"] > d7 and half_fixed(h))
    own_n, own_msgs, own_failed = rows_for("own")
    relayed_n, relayed_msgs, relayed = rows_for("forwarded")
    retired_sending = sum(1 for k in groups if "after it was retired" in k[3])
    draft_names = {"waiting": pill("bad", "Waiting for your approval"), "sent": pill("good", "Sent"), "sample": pill("info", "Sample only"),
                   "no address": pill("info", "No abuse address found")}
    drafts = [(day(x.get("created")), x.get("to", ""), x.get("subject", "")[:110], x.get("evidence_lines", 0),
               draft_names.get(x.get("status"), x.get("status", "")), "/root/abuse-drafts/" + x.get("folder", ""))
              for x in sorter.notes.get("drafts", [])[:20]]
    certs_page, certs = certificates(q, conf, now)
    cert_bad = certs["bad"]
    drafts_waiting = sum(1 for x in sorter.notes.get("drafts", []) if x.get("status") == "waiting")

    odd24 = q("SELECT count(*) FROM messages WHERE received>? AND disposition NOT LIKE 'quarantined%' AND " + senders.UNEXPECTED, d1)[0][0]
    odd7 = q("SELECT count(*) FROM messages WHERE received>? AND " + senders.UNEXPECTED, d7)[0][0]
    # ---- when did a report last arrive, per domain (mail that reached the box; the import does not count)
    direct = "m.client != 'import'"
    last = {}
    def slot(d):
        return last.setdefault(d, {"dmarc": None, "by": "", "covers": None, "tls": None, "cert": None})
    for d_, t, org in q("SELECT r.domain, m.received, r.org FROM dmarc_reports r JOIN messages m ON m.id=r.message_id "
                        "WHERE %s ORDER BY m.received" % direct):
        x = slot(d_)
        x["dmarc"], x["by"] = t, org or ""
    for d_, t in q("SELECT domain, max(date_end) FROM dmarc_reports GROUP BY domain"):
        slot(d_)["covers"] = t
    for d_, t in q("SELECT p.policy_domain, max(m.received) FROM tls_policies p JOIN tls_reports r ON r.id=p.report "
                   "JOIN messages m ON m.id=r.message_id WHERE %s GROUP BY 1" % direct):
        if d_:
            slot(d_.lower())["tls"] = t
    for d_, t in q("SELECT c.zone, max(m.received) FROM cert_alerts c JOIN messages m ON m.id=c.message_id GROUP BY 1"):
        if d_:
            slot(d_)["cert"] = t
    for d_ in conf["own_domains"]:
        slot(d_)
    never = Safe('<span class="muted">never</span>')
    last_rows = [(d_, when(x["dmarc"]) if x["dmarc"] else never, x["by"][:30], day(x["covers"] - 1) if x["covers"] else "",
                  when(x["tls"]) if x["tls"] else never, when(x["cert"]) if x["cert"] else never)
                 for d_, x in sorted(last.items()) if d_ in conf["own_domains"] or x["dmarc"] or x["tls"] or x["cert"]]
    bad_sig = q("SELECT received, sender_name, from_domain, client, subject FROM messages WHERE received>? AND disposition='accepted' "
                "AND detail LIKE 'signature bad,%' ORDER BY id DESC LIMIT 40", d30)      # accepted on the server check (process.py)
    bad_sig7 = sum(1 for x in bad_sig if x[0] > d7)
    attention = half_recent + overdue + quar7 + (1 if not_ours_open else 0) + (1 if tl[1] else 0) + drafts_waiting + retired_sending + cert_bad + odd24
    tiles = [
        tile("Certificates, last 30 days", "{:,}".format(certs["total"]),
             (pill("bad", "%d NOT OURS" % certs["bad"]) if certs["bad"] else
              pill("warn", "%d being checked" % certs["pending"]) if certs["pending"] else
              pill("good", "All ours") if certs["total"] else pill("info", "No notices yet"))
             + ' <a href="/certificates.html">details</a>'),
        tile("Forging servers, last 30 days", "%d" % not_ours_n,
             (pill("bad", "%d message%s forging our domains" % (not_ours_msgs, "" if not_ours_msgs == 1 else "s")) if not_ours_open
              else pill("warn", "%d looked at, nothing new" % not_ours_seen) if not_ours_n
              else pill("good", "Nobody forged our domains")) if auth is not None
             else pill("bad", "List of our servers is missing")),
        tile("Needs attention", attention, "<br>".join(
            ([pill("good", "Nothing outstanding")] if not attention else []) +
            ['<a class="todo" href="%s">%s</a>' % (href, e(label)) for n, href, label in (
                (cert_bad, "/certificates.html", "%d certificate%s not ours" % (cert_bad, "" if cert_bad == 1 else "s")),
                (not_ours_open, "#forging", "%d forging server%s" % (not_ours_open, "" if not_ours_open == 1 else "s")),
                (retired_sending, "#own-failed", "Retired server is sending again"),
                (half_recent, "#half", "%d of our servers failing one check" % half_recent if half_recent != 1
                 else "1 of our servers failing one check"),
                (drafts_waiting, "#abuse", "%d abuse report%s to approve" % (drafts_waiting, "" if drafts_waiting == 1 else "s")),
                (overdue, "#expected", "%d expected arrival%s overdue" % (overdue, "" if overdue == 1 else "s")),
                (tl[1], "#tls-failures", "%d failed TLS deliver%s" % (tl[1], "y" if tl[1] == 1 else "ies")),
                (odd24, "#unexpected", "%d unexpected message%s today" % (odd24, "" if odd24 == 1 else "s")),
                (quar7, "#quarantined", "%d message%s in quarantine" % (quar7, "" if quar7 == 1 else "s")),
            ) if n] +
            ['<a class="seen" href="%s">%s</a>' % (href, e(label)) for n, href, label in (
                (not_ours_seen, "#forging", "%d forging server%s looked at" % (not_ours_seen, "" if not_ours_seen == 1 else "s")),
                (half_seen, "#half", "%d own-server failure%s looked at" % (half_seen, "" if half_seen == 1 else "s")),
                (bad_sig7, "#bad-signature", "%d badly signed report%s accepted" % (bad_sig7, "" if bad_sig7 == 1 else "s")),
                (half_done, "#half", "%d own-server failure%s fixed" % (half_done, "" if half_done == 1 else "s")),
            ) if n])),
        tile("Mail, last 24 hours", acc24 + drop24, "%d accepted, %d recorded and dropped" % (acc24, drop24)),
        tile("DMARC, last 7 days", "%d" % dm[0] if dm[0] else "0",
             ("messages reported; " + (pill("bad", "%d failed both checks" % dm[1]) if open7 else
                                      pill("warn", "%d failed, all explained" % dm[1]) if dm[1] else pill("good", "all passed")))
             if dm[0] else "no reports received yet"),
        tile("TLS delivery, last 7 days", "%d" % (tl[0] + tl[1]),
             ("sessions reported; " + (pill("bad", "%d failed" % tl[1]) if tl[1] else pill("good", "none failed")))
             if tl[0] + tl[1] else "no reports received yet"),
    ]

    # ---- TLS
    tls_dom = [(d, n, ok or 0, pill("bad", "%d failed" % bad) if bad else pill("good", "none failed"), orgs)
               for d, n, ok, bad, orgs in q(
        "SELECT p.policy_domain, count(DISTINCT r.id), sum(p.ok), sum(p.failed), group_concat(DISTINCT r.org) "
        "FROM tls_policies p JOIN tls_reports r ON r.id=p.report WHERE r.date_end>? GROUP BY p.policy_domain "
        "ORDER BY p.policy_domain", d30)]
    tls_fail = q(
        "SELECT p.policy_domain, coalesce(f.result_type,'?'), coalesce(f.receiving_mx,''), coalesce(f.sending_ip,''), "
        "sum(coalesce(f.count,0)), r.org FROM tls_failures f JOIN tls_policies p ON p.id=f.policy JOIN tls_reports r "
        "ON r.id=p.report WHERE r.date_end>? GROUP BY 1,2,3,4,6 ORDER BY 5 DESC LIMIT 40", d30)

    # ---- mail
    def disp_pill(d, det=""):
        if d == "accepted" and (det or "").startswith("signature bad,"):
            return pill("warn", "Accepted, signature bad")
        if d == "accepted":
            return pill("good", "Accepted")
        if d.startswith("quarantined"):
            return pill("bad", "Quarantined")
        return pill("info", d[0].upper() + d[1:])
    recent = [(when(t), k if k else "(not defined)", fd or "(none)", sn or "", dk or "",
               disp_pill(dp, det), (det or sj or "")[:120])
              for t, rc, k, fd, sn, dk, dp, det, sj in q(
        "SELECT received, rcpt, kind, from_domain, sender_name, dkim, disposition, detail, subject FROM messages "
        "ORDER BY id DESC LIMIT %d" % LATEST)]
    total_msgs, day_msgs = q("SELECT count(*), sum(received>?) FROM messages", now - 86400)[0]
    box_ips = ("178.62.75.145", "", "local", "127.0.0.1", "::1")
    dropped = [(when(t), (rc or "").split("@")[0][:26], fa or fd or "(none)", "this box" if cl in box_ips else cl, dk or "",
                (why if why.startswith(("dropped", "quarantined")) else "accepted, but " + (det or "").split("; ")[-1].replace("stored, ", "")
                 ).replace("dropped: ", "refused: "), (subj or "")[:60])
               for t, rc, fa, fd, cl, dk, why, det, subj in q(
        "SELECT received, rcpt, from_addr, from_domain, client, dkim, disposition, detail, subject FROM messages "
        "WHERE received>? AND " + senders.UNEXPECTED + " ORDER BY id DESC LIMIT 40", d7)]
    quarantined = [(when(t), fd or "", sn or "", det or "", st or "") for t, fd, sn, det, st in q(
        "SELECT received, from_domain, sender_name, detail, stored FROM messages WHERE disposition LIKE 'quarantined%' "
        "ORDER BY id DESC LIMIT 30")]
    last_msg = q("SELECT max(received) FROM messages")[0][0]
    history_page = history(q, sorter, geo, conf, now)
    trend_block = trend(q, sorter, now)
    db.close()

    page = ['<!doctype html><html lang="en-GB"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<meta name="robots" content="noindex, nofollow"><meta http-equiv="refresh" content="900">'
            '<link rel="icon" type="image/svg+xml" href="/auth/favicon.svg?v=1"><link rel="stylesheet" href="/dashboard.css?v=%d"><title>Reports mailbox</title></head><body>'
            '<div class="container"><div class="header">%s<h1>Reports mailbox</h1>'
            '<p>%s &middot; updated %s &middot; last mail %s</p></div>' % (
                zlib.crc32(CSS.encode()), nav("now"), e(conf["domain"]), e(when(now)), e(when(last_msg))),
            '<div class="tiles">', "".join(tiles), "</div>",
            '<div class="section-title" id="expected">Expected arrivals</div>',
            table(["What", "How often", "Last arrived", "Status"], exp_rows, "No expected arrivals are defined yet."),
            '<div class="section-title" id="last-report">Last report received, by domain</div>',
            table(["Domain", "DMARC report arrived", "Sent by", "Mail covered up to", "TLS report arrived", "Certificate notice arrived"],
                  last_rows, ""),
            '<p class="note">When each kind of report last reached this box for each domain. "Arrived" counts mail sent to the '
            'box, including anything you forwarded, but not the year of reports imported on 15 December; "Mail covered up to" '
            'is the latest day any DMARC report on record covers, imports included. A domain that sends little mail may go '
            'days without a DMARC report, and TLS reports only come from the few large receivers that send them.</p>',
            '<div class="section-title">DMARC reports by domain, last 30 days</div>',
            table(["Domain", "Reports#", "Messages#", "Passed#", "Result", "Last failure", "Reported by"], dmarc_dom,
                  "No DMARC reports have been received yet. The first are due within a day of a domain's report address being pointed here."),
            trend_block,
            '<div class="section-title" id="forging">Forging servers: sent as one of our domains, last 30 days</div>',
            table(["Domain used", "Sending address", "Server name", "Network", "Messages#", "Receiver did", "Reported by", "First sent", "Last sent", "Status"],
                  not_ours, "No server forged any of our domains."),
            '<p class="note">Each address here sent mail claiming to be from the domain, is not one of its allowed servers, '
            'carried no valid signature from it, and is not a known forwarder, mail filter or past server of ours. '
            'A new one raises a push alert, and an abuse report is drafted once it passes the threshold. '
            'Dates in these three tables are the days the mail was sent and handled by the receiver, not the day the '
            'report reached us; receivers report by the day, so there is no time of day. '
            'Red is new. Amber means it has been looked into and nothing has come from that address since; '
            'it turns red again if the address sends after the day it was looked at. '
            'Most recent first, %d shown of %d.</p>' % (len(not_ours), not_ours_n),
            '<div class="section-title" id="abuse">Abuse reports</div>',
            table(["Drafted", "To", "Subject", "Evidence lines#", "Status", "Folder on the box"], drafts, "No abuse reports have been drafted."),
            '<p class="note">Drafts are written automatically and never sent automatically. Each folder holds the email, '
            'an evidence file and the original reports.</p>',
            '<div class="section-title" id="half">Our own servers: mail that passed on one check only, last 30 days</div>',
            table(["Domain", "Our server", "Server name", "What failed", "Messages#", "Days#", "Reported by", "First sent", "Last sent"],
                  half_rows, "Every message from our own servers passed both the signature and SPF."),
            '<p class="note">Mail sent by one of the domain\'s own allowed servers that failed either the signature or SPF. '
            'It still passes DMARC on the other check, so it is delivered and the table above says "none failed", '
            'but it means something we send is wrong: a failed signature usually means the message was altered after signing '
            '(for example over-long lines re-wrapped by the mail server). A new case raises a push alert, and one seen in '
            'the last 7 days counts toward Needs attention, until it has been looked at (amber) or its cause fixed (green). %d shown of %d.</p>' % (len(half_rows), len(half_sel)),
            '<div class="section-title" id="own-failed">Our own mail that failed the checks, last 30 days</div>',
            table(["Domain", "Sending address", "What it is", "Network", "Messages#", "Receiver did", "Reported by", "First sent", "Last sent"],
                  own_failed, "None of our own mail failed the checks."),
            '<p class="note">Not forgery: our own test mail, mail of ours that went through a forwarding service unsigned, was re-sent by a '
            'recipient\'s mail filter that broke the signature, or came from a server we used to send from. '
            'Worth a look when it is delivered mail that matters. %d shown of %d.</p>' % (len(own_failed), own_n),
            '<div class="section-title">Genuine mail passed on by other servers, last 30 days</div>',
            table(["Domain", "Forwarding address", "Server name", "Network", "Messages#", "Receiver did", "Reported by", "First sent", "Last sent"],
                  relayed, "No forwarded mail was reported."),
            '<p class="note">These servers are not ours either, but the mail still carried our valid signature, so it was '
            'our own mail being forwarded (a mailing list or someone\'s forwarding rule). Normal. %d shown of %d.</p>'
            % (len(relayed), relayed_n),
            '<div class="section-title">TLS delivery reports by domain, last 30 days</div>',
            table(["Domain", "Reports#", "Sessions OK#", "Result", "Reported by"], tls_dom, "No TLS reports have been received yet."),
            ]
    if tls_fail:
        page += ['<div class="section-title" id="tls-failures">TLS failures, last 30 days</div>',
                 table(["Domain", "Failure", "Receiving server", "Sending address", "Sessions#", "Reported by"], tls_fail, "")]
    if bad_sig:
        page += ['<div class="section-title" id="bad-signature">Reports accepted with a bad signature, last 30 days</div>',
                 table(["Arrived", "Sender", "From domain", "Sent from", "Result", "Subject"],
                       [(when(t), sn or "", fd or "", cl or "", pill("warn", "Signature bad, server confirmed"), (sj or "")[:90])
                        for t, sn, fd, cl, sj in bad_sig], ""),
                 '<p class="note">These reports arrived with a broken signature, but came from a server the sender publishes as '
                 'its own, so they were accepted and their figures are counted on this page. The fault is usually at the '
                 'sender\'s end. A badly signed report from any other server is refused and listed under Unexpected mail.</p>']
    page += ['<div class="section-title" id="unexpected">Unexpected mail, last 7 days</div>',
             table(["Arrived", "Sent to", "Claimed to be from", "Sent from", "Signature", "What happened", "Subject"], dropped,
                   "Nothing unexpected has arrived."),
             '<p class="note">Everything that reached this mailbox and was not one of the reports it exists for: mail to an '
             'address that does not exist, from a sender that could not be proved, unreadable, or accepted at a real address '
             'but not a report. Each new one raises a push alert (one alert per batch, at most one an hour). Only the headers '
             'of refused mail are kept. This says nothing about your own outgoing mail; failures of that are in the sections '
             'above. %d shown of %d.</p>' % (len(dropped), odd7),
             '<div class="section-title" id="quarantined">Quarantined</div>',
             table(["When", "From domain", "Sender", "Why", "Kept as"], quarantined, "Nothing is in quarantine."),
             '<div class="section-title">Latest mail</div>',
             table(["When", "To", "From domain", "Sender", "Signature", "Outcome", "Detail"], recent, "No mail yet."),
             '<p class="note">The %d most recent of %d messages on record (%d in the last 24 hours). Every table on this '
             'page has a fixed maximum length, so the page stays the same size however much mail arrives; older mail '
             'stays in the records and counts in the totals above.</p>' % (len(recent), total_msgs or 0, day_msgs or 0),
             '<footer>Times are UK time. Mail is parsed by code with no network access; nothing on this page is acted on '
             'automatically. Proposed fixes and abuse reports are not built yet.</footer></div></body></html>']

    os.makedirs(OUT, exist_ok=True)
    for name, body in (("dashboard.css", CSS), ("index.html", "".join(page)), ("history.html", history_page), ("certificates.html", certs_page), ("robots.txt", "User-agent: *\nDisallow: /\n")):
        tmp = os.path.join(OUT, "." + name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(body)
        os.chmod(tmp, 0o640)
        os.replace(tmp, os.path.join(OUT, name))
    return 0


if __name__ == "__main__":
    sys.exit(main())
