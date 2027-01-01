"""The monthly visitor email: one per server, all its sites together (ROP-463, 1 Jan 2027).

Layout follows FFC's monthly report (FFC-58) with one addition, the "By site" table. Who counts is decided
in visitor_rules.py, the same as in the daily emails. `rep` is the box's own site-visitor-report, which
supplies the colours, links, places and distances, so the two emails cannot drift apart.
"""
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import visitor_classify as vc
import visitor_rules as vr

UK = ZoneInfo("Europe/London")
GREEN = "#15803d"
SANS = "-apple-system,Segoe UI,Arial,sans-serif"
LIST_ROWS, SHARE_ROWS, UNCLEAR_ROWS = 25, 15, 10


def month_window(ym=None, now=None):
    """(first moment, first moment of the next month) in UK time: the month before, or YYYY-MM."""
    now = now or datetime.now(UK)
    if ym:
        y, m = (int(x) for x in ym.split("-"))
    else:
        prev = now.replace(day=1) - timedelta(days=1)
        y, m = prev.year, prev.month
    return datetime(y, m, 1, tzinfo=UK), datetime(y + (m == 12), m % 12 + 1, 1, tzinfo=UK)


def plural(n, one, many=None):
    return f"{n:,} {one if n == 1 else many or one + 's'}"


def gather(box, res, rep, geo, pcc, home, bans, show):
    """Everything the email prints, worked out once for the HTML and the plain text."""
    d = {"people": [], "unclear": [], "sites": []}
    known = {ip for (s, ip), v in res.verdicts.items() if v["known"]}

    def place(ip):
        g = geo.get(ip)
        m = re.match(r"^([A-Z]{1,2}\d{1,2}[A-Z]?)", (g["zip"] or "").upper())
        oc = m.group(1) if m and g["countryCode"] == "GB" else ""
        dist = rep.km(home["lat"], home["lon"], g["lat"], g["lon"]) if home else None
        o = rep.outcode(oc, pcc) if oc and home else None
        if o:
            dist = rep.km(home["lat"], home["lon"], o["lat"], o["lon"])
        return g, oc, dist

    by_ip, rows_of = {}, defaultdict(list)
    for site in box.sites:
        for r in res.rows.get(site, ()):
            if (site, r["ip"]) in res.verdicts:
                rows_of[(site, r["ip"])].append(r)
    days_site = defaultdict(set)
    for (site, ip), v in res.verdicts.items():
        kind = "people" if vr.counted(v) else "unclear" if v["tier"] == vc.UNCLEAR and not v["known"] else None
        if not kind:
            continue
        pages = [r for r in rows_of[(site, ip)] if vr.is_page(box, r) and not vr.agent(box, r["ua"])[0]]
        e = by_ip.setdefault((kind, ip), {"ip": ip, "hits": 0, "last": None, "paths": [], "days": set(), "sites": [],
                                          "search_from": "", "tier": v["tier"], "why": v["why"], "net": v["net"]})
        e["hits"] += len(pages)
        e["sites"].append(site)
        e["paths"] += [p for p in dict.fromkeys(show(r["path"]) for r in pages)]
        e["days"] |= {r["dt"].astimezone(UK).date() for r in pages}
        last = max(r["dt"] for r in rows_of[(site, ip)])
        e["last"] = last if e["last"] is None or last > e["last"] else e["last"]
        e["search_from"] = e["search_from"] or v["search_from"]
        if v["tier"] == vc.PERSON:
            e.update(tier=vc.PERSON, why=v["why"])
    people_ips = {ip for k, ip in by_ip if k == "people"}
    for (kind, ip), e in by_ip.items():
        if kind == "unclear" and ip in people_ips:
            continue                    # a person on another of the sites: listed once, as a person
        g, oc, dist = place(ip)
        e.update(city=g["city"], country=g["country"], isp=g["isp"], outcode=oc, dist=dist, banned=ip in bans)
        d[kind].append(e)
    top, missing, refs = Counter(), Counter(), Counter()
    d["shares"], d["refreshed"] = [], 0
    for site in box.sites:
        rows = res.rows.get(site, [])
        ips = {ip for (s, ip), v in res.verdicts.items() if s == site and vr.counted(v)}
        views = 0
        for r in rows:
            if r["ip"] in known:
                continue
            p = vr.clean(r["path"])
            if r["ip"] in ips and vr.is_page(box, r) and not vr.agent(box, r["ua"])[0]:
                views += 1
                top[site + show(p)] += 1
                # a real address from another site, not one of this box's own and not a search engine
                if r["ref"].startswith("http") and not vc.search_source(r["ref"]):
                    host = re.sub(r"^https?://(www\.)?", "", r["ref"]).split("/")[0].split(":")[0].lower()
                    if host and host not in box.sites:
                        refs[host] += 1
            elif r["ip"] in ips and r["status"] in ("404", "410"):
                missing[site + show(p)] += 1
        first, again = vr.shares(box, rows, res.earlier.get(site, ()), known)
        for s in first:
            where, dist = {"relay": "Private Relay, town hidden", "app": "the app's servers, town unknown"}.get(s["kind"]), None
            if not where:
                g, oc, dist = place(s["ip"])
                where = g["city"] or g["country"] or "unknown"
            d["shares"].append({**s, "site": site, "dist": dist, "paths": [show(p) for p in s["paths"]], "place": where})
        d["refreshed"] += len(again)
        d["sites"].append({"site": site, "visitors": len(ips), "views": views, "shares": len(first),
                           "search": sum(1 for ip in ips if res.verdicts[(site, ip)]["search_from"]),
                           "out": len({ip for (s, ip), v in res.verdicts.items()
                                       if s == site and v["key"] in vr.REASONS and not v["known"]}),
                           "unclear": len(vr.unclear(res, site))})
    d["shares"].sort(key=lambda s: s["first"])
    d["sites"].sort(key=lambda s: (-s["visitors"], s["site"]))
    d.update(top=top.most_common(12), missing=missing.most_common(8), refs=refs.most_common(8),
             out=vr.left_out(res), mine=len(known))
    allrows = [r for s in box.sites for r in res.rows.get(s, ())]
    d["crawl"], d["fakes"] = vc.crawl_summary(allrows, res.lists, lambda r: vr.is_page(box, r), UK)
    bots = defaultdict(int)
    for r in allrows:
        if vr.agent(box, r["ua"])[0] and not r["refused"] and not res.lists.engine_of(r["ip"]) \
                and not vc.claimed_engine(r["ua"]) and not vc.LINK_PREVIEW.search(r["ua"]) and not box.monitor(r["ip"]):
            bots[r["ip"]] += 1
    d["bots"] = (len(bots), sum(bots.values()))
    return d


PHONE_CSS = """<style>@media only screen and (max-width:600px){
 .pc{display:none !important}
 .sec>tbody>tr>td.nb{word-break:normal !important;overflow-wrap:normal !important}
}</style>"""


def render(rep, name, title, cover, d, n_days, first_day, notes):
    A, INK, MUT, FNT, RULE, BG, SURF, INDIGO = (rep.A, rep.INK, rep.MUT, rep.FNT, rep.RULE, rep.BG, rep.SURF, rep.INDIGO)
    esc, link, HOME = rep.esc, rep.link, rep.HOME_OUTCODE
    when = lambda t: t.astimezone(UK).strftime("%-d %b %H:%M")
    th = (f"padding:8px 12px;font:600 9px ui-monospace,monospace;letter-spacing:.09em;text-transform:uppercase;"
          f"color:{FNT};border-bottom:1px solid {RULE}")
    td = f"padding:8px 12px;border-bottom:1px solid {RULE};vertical-align:top;"
    num = td + "text-align:right;white-space:nowrap;font:600 13px ui-monospace,monospace;"
    small = f"font:10px/1.5 ui-monospace,monospace;color:{FNT};margin-top:6px"
    head = lambda t, c=FNT: (f'<div style="font:600 11px/1 ui-monospace,monospace;letter-spacing:.09em;'
                             f'text-transform:uppercase;color:{c};padding-bottom:8px">{t}</div>')
    table = lambda inner, edge="", cls="sec": (
        f'<table class="{cls}" width="100%" cellpadding="0" cellspacing="0" style="background:{SURF};border:1px solid '
        f'{RULE};{f"border-left:3px solid {edge};" if edge else ""}border-collapse:collapse">{inner}</table>')
    section = lambda t, body, c=FNT, note="": (f'<tr><td style="padding-top:22px">{head(t, c)}{body}'
                                               + (f'<div style="{small}">{note}</div>' if note else "") + "</td></tr>")
    chip = lambda t, c: (f'<span style="display:inline-block;font:600 9px/1.5 ui-monospace,monospace;color:#fff;'
                         f'background:{c};padding:1px 6px;border-radius:2px;margin-left:4px">{esc(t)}</span>')

    people, shares = d["people"], d["shares"]
    searched = [v for v in people if v["search_from"]]
    back = [v for v in people if len(v["days"]) > 1]
    views = sum(v["hits"] for v in people)
    gdays = len(set().union(*[s.get("days", set()) for (e, p), s in d["crawl"].items()
                              if (e, p) == ("Google", "search crawler")] or [set()]))
    stat = lambda n, l, c=INK: (
        f'<td class="tile" style="padding:13px 14px;background:{SURF};border:1px solid {RULE};text-align:center">'
        f'<div class="tn" style="font:700 25px/1 {SANS};color:{c}">{n}</div><div class="tl" style="font:500 9px/1.4 '
        f'ui-monospace,monospace;letter-spacing:.09em;text-transform:uppercase;color:{FNT};margin-top:5px">{l}</div></td>')
    tiles = ('<table class="tiles" width="100%" cellpadding="0" cellspacing="0"><tr>'
             + '<td class="gap" width="6" style="width:6px;font-size:0;line-height:0">&nbsp;</td>'.join([
                 stat(len(people), "Visitors", A), stat(len(searched), "From search", GREEN if searched else FNT),
                 stat(len(shares), "Possible shares", INDIGO if shares else FNT), stat(f"{views:,}", "Page views"),
                 stat(len(back), "Came back", INDIGO if back else FNT),
                 stat(f"{gdays}/{n_days}", "Days Google crawled", GREEN if gdays else FNT)]) + "</tr></table>")

    # By site
    cell = lambda n, c, k: f'<td{wide(k)} style="{num}color:{c if n else FNT}">{n:,}</td>'
    wide = lambda k: ' class="pc"' if k in ("views", "unclear", "out") else ""
    cols = (("visitors", A), ("search", GREEN), ("shares", INDIGO), ("views", INK), ("unclear", MUT), ("out", FNT))
    body = "".join(f'<tr><td class="nb" style="{td}white-space:nowrap;font:600 13px {SANS};color:{INK}">{link(s["site"], s["site"] + "/", INK)}</td>'
                   + "".join(cell(s[k], c, k) for k, c in cols) + "</tr>" for s in d["sites"])
    heads = "".join(f'<th{wide(k)} align="right" style="{th}">{h}</th>' for k, h in
                    (("", "Visitors"), ("", "Search"), ("", "Shares"), ("views", "Pages"), ("unclear", "Unclear"), ("out", "Left out")))
    total = sum(s["visitors"] for s in d["sites"])
    sites = section("By site", table(f'<tr style="background:{BG}"><th align="left" style="{th}">Site</th>{heads}</tr>{body}'),
                    note=(f'The column adds up to {total:,}: someone who read more than one site counts once on each, and once '
                          f'in the {len(people):,} at the top. ' if total != len(people) else "")
                    + "Left out = used a browser name but behaved like a machine; the reasons are at the end.")

    # Per day, the part that came from a search in green
    per = []
    for i in range(n_days):
        day = first_day + timedelta(days=i)
        on = [v for v in people if day in v["days"]]
        per.append((day, len(on), sum(1 for v in on if v["search_from"])))
    peak = max([n for _, n, _ in per] + [1])
    bars = "".join(
        f'<tr><td style="padding:3px 10px;font:11px ui-monospace,monospace;color:{MUT};white-space:nowrap;width:70px">'
        f'{day:%a %-d}</td><td style="padding:3px 6px"><table cellpadding="0" cellspacing="0" style="width:'
        f'{max(1, round(n / peak * 100)) if n else 0}%;height:9px"><tr>'
        + (f'<td style="background:{GREEN};width:{round(sr / n * 100)}%;height:9px;font-size:0">&nbsp;</td>' if sr else "")
        + (f'<td style="background:{A};height:9px;font-size:0">&nbsp;</td>' if n - sr else "")
        + f'</tr></table></td><td align="right" style="padding:3px 10px;font:600 11px ui-monospace,monospace;color:{INK};'
        f'width:40px">{n}</td></tr>' for day, n, sr in per)
    days = section("Visitors per day", f'<table width="100%" cellpadding="0" cellspacing="0" style="background:{SURF};'
                   f'border:1px solid {RULE};padding:6px 0">{bars}</table>',
                   note=f'<span style="color:{GREEN}">&#9632;</span> arrived from a search &nbsp; '
                        f'<span style="color:{A}">&#9632;</span> other visitors')

    def box(t, items, href=None, color=A):
        if not items:
            return ""
        li = "".join(f'<tr><td style="padding:7px 12px;border-bottom:1px solid {RULE};font:13px {SANS};color:{INK}">'
                     f'{link(str(k)[:64], href(k), INK) if href else esc(str(k)[:64])}</td><td align="right" style="padding:7px 12px;'
                     f'border-bottom:1px solid {RULE};white-space:nowrap;font:600 13px ui-monospace,monospace;color:{color}">'
                     f'{n:,}</td></tr>' for k, n in items)
        return section(t, table(li))

    def visitor_rows(vis, tail):
        out = []
        for v in vis:
            lbl, col, _ = rep.band(v["dist"])
            km = "&mdash;" if v["dist"] is None else f'{v["dist"]:.0f} km' if v["dist"] >= 1 else "&lt;1 km"
            tags = ((chip(v["outcode"], INDIGO if v["outcode"].startswith("GU") else "#9a948c") if v["outcode"] else "")
                    + (chip("BANNED", "#b3261e") if v["banned"] else "")
                    + (chip("Private Relay", INDIGO) if v["net"] == "relay" else chip("VPN / data centre", "#b3541f")
                       if v["net"] == "hosting" else "")
                    + (chip("from " + v["search_from"], GREEN) if v["search_from"] else "")
                    + (chip(f'came back · {plural(len(v["days"]) - 1, "other day")}', "#4a5878") if len(v["days"]) > 1 else ""))
            maybe = (f'<div style="font:10px ui-monospace,monospace;color:#b3541f;margin-top:3px">probably a person &middot; '
                     f'{esc(v["why"])}</div>' if v["tier"] == vc.PROBABLY else "")
            paths = "<br>".join(f'<span style="color:{MUT}">{esc(p[:44])}</span>' for p in list(dict.fromkeys(v["paths"]))[:4])
            out.append(
                f'<tr><td class="c-when" style="{td}font:600 12px ui-monospace,monospace;color:{INK};white-space:nowrap">'
                f'{when(v["last"])}<div style="font-weight:400;font-size:10px;color:{FNT};white-space:normal;word-break:break-all">'
                f'{esc(v["ip"])}</div></td><td class="c-who" style="{td}font:13px {SANS};color:{INK}">{esc(v["city"]) or "&mdash;"}{tags}'
                f'<div style="color:{FNT};font-size:11px">{esc(v["country"])}</div>{maybe}</td>'
                f'<td class="c-dist" style="{td}font:600 12px ui-monospace,monospace;color:{col};white-space:nowrap">{km}</td>'
                f'<td class="c-net" style="{td}font:11px {SANS};color:{MUT}"><b style="color:{INK}">{esc(", ".join(v["sites"][:3]))}'
                f'{" +" + str(len(v["sites"]) - 3) if len(v["sites"]) > 3 else ""}</b><br>{esc(v["isp"][:30]) or "&mdash;"}'
                f'<div class="brk" style="font:10px ui-monospace,monospace;margin-top:3px">{paths}</div></td>'
                f'<td class="c-hits" style="{num}color:{A}">{v["hits"]}</td></tr>')
        hd = (f'<tr class="hd" style="background:{BG}"><th align="left" style="{th}">Last</th><th align="left" style="{th}">Who / where'
              f'</th><th align="left" style="{th}">From {HOME}</th><th align="left" style="{th}">Site, network &amp; pages</th>'
              f'<th align="right" style="{th}">Pages</th></tr>')
        empty = f'<tr><td colspan="5" style="{td}font:13px {SANS};color:{FNT};text-align:center">{tail}</td></tr>'
        return hd + ("".join(out) or empty)

    listed = sorted(people, key=lambda v: (v["tier"] == vc.PROBABLY, -v["hits"]))[:LIST_ROWS]
    more = len(people) - len(listed)
    vlist = section("Visitors &middot; most pages first", table(visitor_rows(listed, "No visitors this month."), cls="sec cards"),
                    note=f"{more:,} more not listed." if more else "")
    un = sorted(d["unclear"], key=lambda v: (-v["hits"], -v["last"].timestamp()))
    unbox = section(f"Unclear &middot; {len(un):,}", table(visitor_rows(un[:UNCLEAR_ROWS], ""), FNT, "sec cards"),
                    note=(f"{len(un) - UNCLEAR_ROWS:,} more not listed. " if len(un) > UNCLEAR_ROWS else "")
                    + "Pages from a home or mobile network without the page&rsquo;s own files and not from a search: simple bots, "
                      "prefetching, some privacy tools, or a person we cannot tell. Not counted as visitors.") if un else ""

    share = ""
    if shares or d["refreshed"]:
        apps = " &middot; ".join(f"{esc(k)} {n}" for k, n in Counter(x["app"] for x in shares).most_common())
        trs = "".join(
            f'<tr><td style="{td}font:11px ui-monospace,monospace;color:{MUT};white-space:nowrap">{when(x["first"])}</td>'
            f'<td class="nb" style="{td}font:600 12px {SANS};color:{INDIGO}">{esc(x["app"])}</td><td style="{td}font:12px {SANS};color:{INK}">'
            f'{esc(x["place"])}' + (f' <span style="color:{FNT};font:11px ui-monospace,monospace">{x["dist"]:.0f} km</span>'
                                    if x["dist"] is not None else "")
            + f'</td><td style="{td}font:11px ui-monospace,monospace;color:{MUT}">'
            f'{esc(" ".join(x["site"] + p for p in x["paths"][:2]) or x["site"] + ", pictures only")}</td></tr>'
            for x in shares[-SHARE_ROWS:][::-1])
        tbl = table(f'<tr style="background:{BG}"><th align="left" style="{th}">When</th><th align="left" style="{th}">App</th>'
                    f'<th align="left" style="{th}">Fetched from</th><th align="left" style="{th}">Page</th></tr>{trs}', INDIGO) if shares else ""
        over = len(shares) - SHARE_ROWS
        share = section(f"Possible shares &middot; {len(shares)}", tbl + f'<div style="font:600 12px {SANS};color:{MUT};margin-top:8px">'
                        f'Previews refreshed: {d["refreshed"]}</div>', INDIGO,
                        (f"{over} more not listed. " if over > 0 else "") + (f"{apps}. " if apps else "")
                        + f"When someone sends a link, their phone fetches a preview of the page. The first preview from a phone or "
                          f"household in {vr.LOOKBACK_DAYS} days may be a share; it can also be a visitor&rsquo;s own phone. iPhones fetch the "
                          f"same preview again about every 4 days, so later ones are only counted as refreshed. Private Relay hides which phone asked, so there only the first "
                          f"on each site counts, and none if your own phone had already fetched one. Your own addresses, "
                          f"sign-in pages and NDA links are left out.")

    bands = Counter(rep.band(v["dist"])[0] for v in people)
    close = box(f"How close to {HOME}", [(k, bands[k]) for k in
                ("on the doorstep", "local", "nearby", "a fair way", "distant", "far away", "unknown") if bands[k]])

    trs = ""
    for engine in ("Google", "Bing", "Apple"):
        for (e, purpose), s in sorted(d["crawl"].items()) or ():
            if e == engine:
                extra = [f"{w} &times;{s[k]}" for k, w in (("robots", "robots.txt"), ("sitemap", "sitemap"), ("redirects", "redirects")) if s[k]]
                extra.append(f'{len(s.get("days", ()))} of {n_days} days')
                trs += (f'<tr><td style="{td}font:13px {SANS};color:{INK}"><b>{engine}</b> <span style="color:{FNT};font-size:11px">'
                        f'{esc(purpose)}</span></td><td style="{num}color:{GREEN}">{s["pages"]:,}</td><td style="{num}color:'
                        f'{"#b3261e" if s["errors"] else INK}">{s["errors"]:,}</td><td style="{td}font:11px ui-monospace,monospace;'
                        f'color:{INK};white-space:nowrap">{when(s["last"])}</td><td style="{td}font:10px ui-monospace,monospace;color:{FNT}">'
                        f'{" &middot; ".join(extra)}</td></tr>')
        if not any(e == engine for e, _ in d["crawl"]):
            trs += (f'<tr><td style="{td}font:13px {SANS};color:{INK}"><b>{engine}</b></td><td colspan="4" style="{td}font:12px {SANS};'
                    f'color:{FNT}">not seen</td></tr>')
    search = section("Search engines &middot; crawled the sites", table(
        f'<tr style="background:{BG}"><th align="left" style="{th}">Engine</th><th align="right" style="{th}">Pages</th>'
        f'<th align="right" style="{th}">Errors</th><th align="left" style="{th}">Last</th><th align="left" style="{th}">Also</th></tr>{trs}',
        GREEN), GREEN, "Counted only when the address is in the engine&rsquo;s own published list.")

    machines = [x for x in d["out"]] + ([("Other bots that say so", *d["bots"])] if d["bots"][0] else [])
    li = "".join(f'<tr><td style="{td}font:13px {SANS};color:{INK}">{esc(t)}</td><td style="{num}font-weight:400;font-size:12px;'
                 f'color:{MUT}">{plural(a, "address", "addresses")}</td><td style="{num}font-size:12px;color:{FNT}">{n:,} req</td></tr>'
                 for t, a, n in machines)
    notp = section("Not people &middot; not counted", table(li)) if li else ""
    warn = ("" if not notes else f'<tr><td style="padding-bottom:14px"><div style="background:#fff7e6;border:1px solid #e8c48a;'
            f'padding:10px 14px;font:12px/1.5 {SANS};color:{INK}"><b>This report is partial:</b><ul style="margin:6px 0 0 18px;'
            f'padding:0">{"".join(f"<li>{esc(n)}</li>" for n in notes)}</ul></div></td></tr>')
    return f"""<!doctype html><html><head>{rep.MOBILE_CSS}{PHONE_CSS}</head><body style="margin:0;padding:0;background:{BG}">
<table class="wrap" width="100%" cellpadding="0" cellspacing="0" style="background:{BG};padding:24px 12px">
<tr><td align="center"><table width="650" cellpadding="0" cellspacing="0" style="max-width:650px;width:100%">
<tr><td style="padding-bottom:18px"><div style="font:700 20px/1.15 {SANS};color:{INK};letter-spacing:-.02em">All sites on {esc(name)}
 &middot; {esc(title)}</div><div style="font:13px {SANS};color:{MUT};margin-top:2px">{esc(cover)}</div></td></tr>
{warn}<tr><td>{tiles}</td></tr>
{sites}{days}
{box("Arrived from a search", Counter(v["search_from"] for v in searched).most_common(), color=GREEN)}
{share}{close}{search}{vlist}
{box("Most read", d["top"], lambda k: k)}{box("Not found by visitors (404 / 410)", d["missing"])}{box("Came from (other sites)", d["refs"], lambda k: k + "/")}
{unbox}{notp}
<tr><td style="padding-top:24px;border-top:1px solid {RULE}"><div style="font:11px/1.65 ui-monospace,monospace;color:{FNT}">
 From the web server&rsquo;s own logs: no cookies, no tracking pixel, no JavaScript. A visitor is one address over the month, so one
 person on two networks counts twice and a household sharing one counts once. {WHO}</div></td></tr>
</table></td></tr></table></body></html>"""


WHO = ("<br><br><b>Who counts</b> (the same rules as the daily emails): an address that fetched a page and the page&rsquo;s own files, "
       "as a browser does, or arrived from a search. Not counted: three or more pages of a site in 10 seconds, three or more of your sites in "
       "a minute, five or more addresses working from one small network, and data centres or VPNs with no sign of a person. "
       "<i>Probably a person</i> = counted, with a doubt that is shown. Your own addresses and signed-in dashboard visits are left out. "
       "The daily numbers do not add up to this one: a daily email sees one day, and someone who comes back counts once here.")


def text_of(name, title, cover, d, n_days, notes):
    when = lambda t: t.astimezone(UK).strftime("%-d %b %H:%M")
    p = d["people"]
    out = [f"All sites on {name} - {title}", cover, ""] + [f"NOTE, this report is partial: {n}" for n in notes]
    out += [f'{plural(len(p), "visitor")}, {sum(1 for v in p if v["search_from"])} from a search, '
            f'{sum(1 for v in p if len(v["days"]) > 1)} came back on another day, {plural(len(d["shares"]), "possible share")}.', "",
            f'{"Site":<26}{"Visitors":>9}{"Search":>8}{"Shares":>8}{"Pages":>8}{"Unclear":>9}{"Left out":>10}']
    out += [f'{s["site"]:<26}{s["visitors"]:>9}{s["search"]:>8}{s["shares"]:>8}{s["views"]:>8}{s["unclear"]:>9}{s["out"]:>10}' for s in d["sites"]]
    out += ["", "Possible shares:"] + [f'  {when(x["first"])}  {x["app"]:<10} {x["place"]}  {x["site"]}{(x["paths"] or [""])[0]}' for x in d["shares"]]
    out += [f'Previews refreshed: {d["refreshed"]}', "", "Search engines (verified by address):"]
    out += [f'  {e} {q}: {s["pages"]} pages on {len(s.get("days", ()))} of {n_days} days, {s["errors"]} errors' for (e, q), s in sorted(d["crawl"].items())]
    out += ["", "Not people, not counted:"] + [f"  {t}: {a} addresses, {n} requests" for t, a, n in d["out"]]
    return "\n".join(out) + "\n"


def run(rep, box, name, geo, pcc, home, bans, show, notes=(), ym=None, tag=""):
    """(subject, html, text, one log line) for the month."""
    start_l, end_l = month_window(ym)
    start, end = start_l.astimezone(timezone.utc), min(end_l.astimezone(timezone.utc), datetime.now(timezone.utc))
    res = vr.sort_visitors(box, start, end, keep_rows=True)
    firsts = [r["dt"] for rows in res.rows.values() for r in rows]
    if not firsts:
        raise RuntimeError("the logs hold no visits at all for the month")
    notes = list(notes) + res.missing
    first_day, last_day = start_l.date(), (end - timedelta(seconds=1)).astimezone(UK).date()
    if min(firsts) - start > timedelta(days=1):         # every box gets requests every day, so this is a gap in the logs
        first_day = min(firsts).astimezone(UK).date()
        notes.append(f"the logs only start on {first_day:%-d %B %Y}, so the days before are missing")
    title, n_days = start_l.strftime("%B %Y"), (last_day - first_day).days + 1
    cover = f"{first_day:%-d %B} to {last_day:%-d %B %Y}"
    d = gather(box, res, rep, geo, pcc, home, bans, show)
    n, ns, sh = len(d["people"]), sum(1 for v in d["people"] if v["search_from"]), len(d["shares"])
    subject = (f"{tag}All sites on {name} — {title}: {plural(n, 'visitor')}" + (f" ({ns} from search)" if ns else "")
               + (f", {plural(sh, 'possible share')}" if sh else ""))
    return (subject, render(rep, name, title, cover, d, n_days, first_day, notes), text_of(name, title, cover, d, n_days, notes),
            f"monthly {title}: {n} visitors, {ns} from search, {sh} possible shares, {sum(a for _, a, _ in d['out'])} addresses left out")


def daily_box(rep, left):
    """The daily emails' "Not counted as visitors" box: who used a browser name but was left out, and why."""
    if not left or not (left["reasons"] or left["unclear"]):
        return ""
    td = f"padding:7px 12px;border-bottom:1px solid {rep.RULE};"
    items = left["reasons"] + ([("Unclear: one look from a home or mobile network, without the page's own files",
                                 left["unclear"], None)] if left["unclear"] else [])
    li = "".join(f'<tr><td style="{td}font:13px {SANS};color:{rep.INK}">{rep.esc(t)}</td><td align="right" style="{td}'
                 f'white-space:nowrap;font:600 12px ui-monospace,monospace;color:{rep.MUT}">{plural(a, "address", "addresses")}</td></tr>'
                 for t, a, _ in items)
    return (f'<tr><td style="padding-top:20px"><div style="font:600 11px/1 ui-monospace,monospace;letter-spacing:.09em;'
            f'text-transform:uppercase;color:{rep.FNT};padding-bottom:8px">Not counted as visitors</div>'
            f'<table class="sec" width="100%" cellpadding="0" cellspacing="0" style="background:{rep.SURF};border:1px solid '
            f'{rep.RULE};border-collapse:collapse">{li}</table></td></tr>')


def daily_text(left):
    if not left:
        return ""
    parts = [f"{a} {t[0].lower() + t[1:]}" for t, a, _ in left["reasons"]] + ([f'{left["unclear"]} unclear'] if left["unclear"] else [])
    return "Not counted as visitors: " + "; ".join(parts) + "\n" if parts else ""
