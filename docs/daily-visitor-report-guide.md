# Daily Visitor Report

**Updated 1 January 2027** (ROP-462): after the site emails, one extra summary email goes out with a single table: every site with its visitors, pages, banned and bots, and a total. The site emails are unchanged. If the summary fails, the site emails have already gone and the log ends with "summary EMAIL FAILED". A `REPORT_SITE` run has no summary.

**Updated 28 November 2026**: the email now has a phone layout (it fills a portrait iPhone screen instead of rendering as a shrunken 650 px page), visitors are listed busiest first and limited to those worth reading, "Most read" counts only pages that were actually served, and a new "Not found" table summarises the 404/410 addresses people asked for. Versioned assets (`style.css?v=3`) are no longer counted as page views, so view counts fell slightly from this date. The source below is the live script.

Earlier, 3 November 2026: visitor locations come from MaxMind GeoLite2 and Apple Private Relay files held on the box, refreshed weekly, exactly as ropo.uk does it; ip-api.com is no longer used anywhere on the server.

A per-site daily email built from Apache access logs. No cookies, no tracking pixel, no JavaScript on the sites: one Python script reads the logs at 08:00, geolocates visitors, measures how far each is from home, marks the ones fail2ban has banned, counts contact-form messages, checks that last night's backup ran, that MySQL and fail2ban are up and that the box's code is in sync with GitHub, summarises the last 24 h of fail2ban activity, and emails one HTML report per site from that site's own domain. Running on robertpowell.net's server since 3 September 2026, now for seven sites; this document is enough to deploy it elsewhere.

**Since 28 October 2026 (ROP-320, ROP-321) this is the only daily email the box sends.** The legacy robertpowell.net `visitor-report.php` at 09:00 (an orange table of the last 20 `visits.events` rows), the dead `blog-visitor-report.py` and the separate 08:00 `fail2ban-report.sh` email were all deleted; what they showed now lives inside the standard email (a "Tracked visits" box, a Fail2Ban status row and a "Fail2Ban · last 24 h" box), so every site's email has the same layout.

## 1. What the email shows

Top to bottom, per site:

- **Stat boxes**: Visitors, Page views, Countries, Banned, Contacts sent, Bot hits. Six equal tiles on one row at every width; on a phone the numbers and labels shrink so the row still fits.
- **Backup, Code, MySQL and Fail2Ban strip**: four rows with a coloured edge. *Backup* shows the last restic run: green "OK 03:31 today" with the latest snapshot id, repository size and snapshot count; amber if a run is still going; red if it failed or the last completed run is more than 26 hours old. *Code* shows whether the live files match the git checkout, whether the checkout has uncommitted or unpushed work, and whether GitHub is ahead: green "In sync at &lt;sha&gt;", amber "Out of sync" with the reasons spelled out. *MySQL* (since 24 October) shows whether the service answers and how many `visits.events` rows track.php wrote in the last 24 h, amber if none or if track.php logged connection failures. *Fail2Ban* (since 28 October) shows green "Active, 10 jails, N banned now" with bans and failed attempts in 24 h, amber if fewer jails than `F2B_EXPECTED_JAILS` are loaded or the DB is unreadable, red if the service is down. The same lines open the plain-text part. The strip is identical in every site's email because it describes the box, not the site.
- **How close to home**: a headline chosen by priority — visitors from the watched postcode district or its neighbours, else visitors within 25 km of home, else the nearest visitor — plus a chip per GU-postcode visitor with distance.
- **Visitors · busiest first**: one row per human IP not currently banned, sorted by **most hits first** (ties by nearest to home). To keep the list short it shows only visitors with `MIN_HITS` (5) or more hits, plus anyone within `NEAR_KM` of home and the owner's own addresses; the busiest `MIN_ROWS` (10) are always listed so a quiet site never shows an empty table. A line under the table says how many quieter visitors were left out. Columns: time and IP; town with postcode-district chip, or "You" for known addresses; distance with a log-scale bar and band label (on the doorstep / local / nearby / a fair way / distant / far away); network with proxy/hosting tags and the last five paths; hits. A path that returned 404 or 410 carries a small red `404` / `410` tag, so a visitor probing for pages that do not exist is obvious at a glance. On a phone each row becomes a compact card: time, place and hits on the first line, distance bar, then network and paths.
- **Banned by fail2ban**: same columns for addresses that are in any fail2ban jail right now, with a BANNED pill. Banned rows are excluded from the visitor count, the subject line and the closeness summary.
- **Fail2Ban · last 24 h**: two tables. *Jails*: every jail with banned-now / bans in 24 h / failed attempts and a totals row; jails that protect one site (`JAIL_SITE`) say which. *Top offenders*: up to 15 IPs with city/country, ban count and jails triggered; an IP that also appears in this site's access log today gets a "hit this site" chip. Fail2ban is one service for the box, so the block is otherwise identical in every email.
- **Tracked visits** (only for sites listed in `TRACKED`, i.e. sites whose pages include track.php): the newest 20 of the last 24 h of `visits.events` rows — time, IP with city/country, page, browser / OS / device. Crawler rows and the updown.io monitor are excluded. The box is simply absent for sites without tracking, so the layout stays identical across sites.
- **Most read**: pages that were actually served (status 200, 206 or 304) only. Redirects such as `/wp-login.php` → `/admin/login` and missing pages no longer appear here.
- **Not found**: a table of the addresses that returned 404 or 410, with a count each, busiest first, up to `NOT_FOUND_ROWS` (12); the heading carries the total. Draft or unpublished blog posts show up here when someone asks for them, which is the proof they are not public.
- **Came from**, **Countries** lists. Every URL is an explicit https link (site name, paths, referrers) because Gmail auto-links bare domains and http text as http.
- Footer explaining the method and its limits.

**Phone layout.** The desktop email is unchanged: a fixed 650 px table. A `<meta name="viewport">` and one `<style>` block (`MOBILE_CSS`) with `@media only screen and (max-width:600px)` rules make the outer table fill the screen, turn the visitor and banned tables into cards, let long paths and network names wrap, and reveal a few phone-only labels (the IP under the network, the word "hits"). Everything else is still inline styles, so a mail client that drops the `<style>` block simply shows the desktop layout. Checked at 390 px and 320 px wide: no sideways scrolling.

The plain-text alternative carries the same rows, the status lines and a "Contacts sent" line first, a banned block, the tracked-visit rows where they apply, and the fail2ban jail table and offender list at the end.

## 2. How it decides things

- **Human vs bot**: user-agent keyword list (`BOT` regex) plus empty UA. Bots are counted, not listed. Add scanner names to the regex as they show up (crusader-worker was added after it appeared as a "visitor").
- **Page vs asset**: `ASSET` regex on the path with any query string removed first, so `site.css?v=3` is an asset and not a page; hits counts pages, falling back to all hits.
- **Which visitors are listed**: sort by hits descending, then keep a row if it is in the first `MIN_ROWS`, has at least `MIN_HITS` hits, is a known address, or is within `NEAR_KM` of home. The Visitors tile and the subject line still count everyone.
- **Served vs not found**: `SERVED = ("200", "206", "304")` feeds "Most read"; `GONE = ("404", "410")` feeds the "Not found" table and the red tags in visitor rows. Everything else (redirects, 403, 5xx) is in neither list.
- **Location**: looked up on the box itself from MaxMind GeoLite2 City + ASN and Apple's Private Relay egress ranges (`/var/lib/site-visitor-report/geo`, refreshed weekly by `site-report-geodata`; the same method as ropo.uk). No visitor address is sent to any third party. Co-ordinates are used only when GeoLite2 names a city to within 100 km; otherwise its point is just the country centre. For GB addresses with a postcode, the outward code is resolved to an ONS centroid via postcodes.io (cached) and distance is postcode-to-postcode; otherwise it's the IP's town centroid. Haversine, from the home outcode. Badges: <i>proxy</i> = Apple Private Relay; <i>hosting</i> = datacentre network, judged from the ASN name; there is no mobile badge.
- **Watch ring**: postcodes.io "outcodes near" lookup around the watched district, cached, so "from GU5 or next to it" works.
- **Known IPs**: a static map plus a learned file written by another process; entries older than 120 days are ignored. Known rows get distance 0 and the home outcode.
- **Banned**: `fail2ban-client banned` once per run, all jails, as a set.
- **Contacts sent**: count of lines in the site's contact-form `submissions.jsonl` whose `ts` is within the last 24 h.
- **Tracked visits**: one `mysql -N -B` query per tracked site (`SELECT ... FROM visits.events WHERE timestamp >= NOW() - INTERVAL 24 HOUR AND iscrawler = 0 AND useragent NOT LIKE '%updown.io%' ORDER BY id DESC`). There is no `site` column yet, so the query is unfiltered and `TRACKED` holds only robertpowell.net; when tracking is extended to the other sites (ROP-291) add a site filter and list them. No ip-api org lookup per row — the "Every visitor" table already shows the network.
- **Backup**: parses `/var/log/restic-backup.log` (lines are `YYYY-MM-DD HH:MM:SS start|done|FAILED: ...`, UTC) for the last start/done/FAILED, then asks restic itself (`restic snapshots --json --latest 1`, `restic stats --json --mode raw-data`) for the latest snapshot id, repository size and snapshot count, using the credentials in `/root/.restic.env` and `/root/.restic-password`. Anything restic can't answer degrades to the log alone. Rules: FAILED after the last done = red; done within 26 h = green; a start with no done = amber "running since"; older = red.
- **Code**: on the checkout at `/srv/rp-server` it runs `git fetch`, then counts `git status --porcelain` lines (uncommitted), `origin/main..main` (unpushed) and `main..origin/main` (behind), and runs the checkout's `deploy.sh` dry run to count live files that differ from the checkout. Any non-zero count makes the row amber with each reason listed; all zero is green with the short HEAD sha. Computed once per run and shared by every site's email.
- **MySQL**: `systemctl is-active mysql`, `mysqladmin ping`, the 24 h row count in `visits.events`, and a count of "Database connection failed" lines in the Apache error log.
- **Fail2Ban**: `systemctl is-active fail2ban`, `fail2ban-client status` for the jail list and `fail2ban-client status <jail>` for banned-now, then a read-only `sqlite3` connection to `/var/lib/fail2ban/fail2ban.sqlite3`: `COUNT(*)` and `SUM(json_extract(data,'$.failures'))` per jail from `bans` where `timeofban` is within 24 h, and the top 15 IPs by ban count with `GROUP_CONCAT(DISTINCT jail)`. Offender IPs go through the same local location lookup as the visitors. Computed once per run.
- **Empty sites**: if a site had no guests and no page views, no email is sent (`SKIP_EMPTY`).
- **Sender**: `<site> <server@<site>>` for every site, never a shared or fallback address — the mail client picks the sender icon from the From domain, and a display name over a different domain looks like a spoof. The envelope sender is passed to sendmail with `-f` so SPF/DKIM/DMARC align. The `Date` header is set explicitly so Gmail's "Show original" does not fold it.

## 3. Prerequisites

- Ubuntu with Apache logging each vhost to its own file in `combined` or `vhost_combined` format (the parser accepts both).
- Python 3.10+; the script runs under a venv shebang (`/opt/ropo-blog/venv/bin/python`) but uses only the standard library — any Python 3 works. Change the shebang if there is no venv.
- Outbound HTTPS to `api.postcodes.io` only (UK outcode centroids). Location lookups are local; the weekly `site-report-geodata` run fetches from download.maxmind.com and mask-api.icloud.com.
- fail2ban installed (`fail2ban-client banned`); without it the report logs a warning and shows no pills.
- For the Backup row: restic with a nightly job that writes `start` / `done` / `FAILED: reason` lines to `RESTIC_LOG` (the origin box's `/usr/local/sbin/restic-backup.sh` does), and `/root/.restic.env` + `/root/.restic-password` readable by the report. Without them the row is red "No backup log", which is the honest answer.
- For the Code row: a git checkout at `REPO` with an `origin` remote and a `deploy.sh` that lists drifted files on stdout when run without arguments (the `robertpowell_server` repository layout). Without it the row is red "No checkout".
- For the Fail2Ban row and box: fail2ban with its SQLite database at the default path, readable by the report user. Without fail2ban the row is red and the box says so.
- For the MySQL row and the Tracked visits box: a root `mysql` client login (`~/.my.cnf` or socket auth) that can read `visits.events`. Leave `TRACKED` empty and the box never renders; the MySQL row then only reports the service.
- A local MTA: `/usr/sbin/sendmail -t -oi -f <sender>` must accept mail from root, with DKIM signing and SPF for each sending domain. Postfix send-only + OpenDKIM on the origin box.
- Run as root (or a user that can read the Apache logs, the contact-form data dirs (mode 700), the restic secrets, and talk to fail2ban, MySQL and git).

## 4. Deploy steps

1. Copy `site-visitor-report.py` to `/usr/local/bin/`, `chmod 755`. Fix the shebang if needed.

2. Edit the constants at the top:

   - `LOGDIR`, `SITES` (label, log file, on/off), `MACHINE_LOG`.
   - `TO` (where reports go), `FROM_USER` (`server`), and the `CONTACT_DATA` map if contact forms exist.
   - `TRACKED`: the set of site labels whose pages write to `visits.events`.
   - `F2B_EXPECTED_JAILS` (how many jails should be loaded; the row goes amber below it) and `JAIL_SITE` (jail → the one site it protects).
   - `MIN_HITS`, `MIN_ROWS`, `NOT_FOUND_ROWS` (how much the visitor list and the Not found table show), `SERVED` and `GONE` (which status codes count as read and as missing).
   - `HOME_OUTCODE`, `WATCH_OUTCODE`, `NEAR_KM`, `KNOWN_IPS`, `LEARNED` file path (or point it at a non-existent file).
   - `GEO_DIR` (the GeoLite2 files written by `site-report-geodata`, which needs `MAXMIND_LICENSE_KEY` in `/etc/geoip-update.env`, root 600) and the `PC_CACHE` path. Debian package `python3-maxminddb`; the script runs on the system Python with `-I`.
   - `RESTIC_LOG` and `REPO` for the status strip. To drop the strip entirely, make `status_html` and `status_text` return `""`.

3. Make sure each sending domain (`server@<site label>`) is DKIM-signed and SPF-authorised on the MTA, and that the recipient's provider does not block the domain (Fastmail once returned `451 4.7.1 ... is blacklisted - RLR633` for one domain until a support request cleared it).

4. Cron, `/etc/cron.d/site-visitor-report` (full file in the appendix):

   ```
   SHELL=/bin/bash
   PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
   0 8 * * * root /usr/local/bin/site-visitor-report.py >> /var/log/visitor-report-all.log 2>&1
   ```

   Pick a time after the nightly backup so the Backup row reports last night's run. Do not keep any other per-site daily report alongside it; one layout, one email per site. The geodata refresh is its own cron entry (`/etc/cron.d/site-report-geodata`, Wednesdays 03:47 UTC); a failing refresh shows in the GeoIP status row once a file is over 21 days old.

5. Optional queue watchdog (`mailq-check.sh` + hourly cron, in the appendix) that emails if anything sits in the Postfix queue over an hour.

6. Test with a dry run (section 6), then `REPORT_TEST=1 REPORT_SITE=<label> ./site-visitor-report.py` for one real send with a `[TEST]` subject.

## 5. Environment switches

- `REPORT_SITE=<label>` — only that site.
- `REPORT_TEST=1` — prefixes the subject with `[TEST]`.

## 6. Testing without sending

The status helpers can be called on their own:

```
python3 - <<'PY'
import importlib.util
spec = importlib.util.spec_from_file_location("r", "/usr/local/bin/site-visitor-report.py")
r = importlib.util.module_from_spec(spec); spec.loader.exec_module(r)
print(r.backup_status()); print(r.git_status()); print(r.mysql_status())
f = r.fail2ban_data(); print(r.fail2ban_status(f)); print(r.fail2ban_text(f))
print(len(r.tracked_visits("robertpowell.net") or []), "tracked rows")
PY
```

Each status helper returns `(colour, headline, detail)`. For a whole report, import the script as a module and stub `send()` and the cache writer:

```
python3 - <<'PY'
import importlib.util, os
spec = importlib.util.spec_from_file_location("r", "/usr/local/bin/site-visitor-report.py")
r = importlib.util.module_from_spec(spec); spec.loader.exec_module(r)
def fake_send(subject, html_body, text_body, sender):
    print("SUBJECT:", subject, "FROM:", sender); print(text_body[:800])
    open("dry-run.html", "w").write(html_body)
r.send = fake_send; r.jsave = lambda p, o: None
os.environ["REPORT_SITE"] = "<label>"; r.main()
PY
```

Then open `dry-run.html` in a browser. Checks worth making: visitor rows descend by hits; nothing with a 404 tag appears under "Most read"; the "Not found" counts stay on one line; pills only in the banned section; `grep -o 'href="[^"]*"' dry-run.html` shows only https; no `http://` in the body except the SVG namespace; the status rows say what you expect (edit a live file and the Code row should turn amber until you pull-live, commit and push); "Tracked visits" appears only for sites in `TRACKED`.

For the phone layout, open `dry-run.html` in a browser's device mode at 390 px and 320 px (or a headless browser) and confirm `document.documentElement.scrollWidth` equals the viewport width, the six tiles sit on one row, and each visitor is a short card. The real test is the `[TEST]` send read on the phone, because each mail app treats `<style>` differently.

For a real send, verify in `/var/log/mail.log`: `from=<server@site>`, the OpenDKIM `d=site` line, `status=sent`.

## 7. Gotchas from the origin deployment

- Postfix `maillog_file` needs a `postlog` service in master.cf on Ubuntu; leave logging to rsyslog.
- Postfix adds its own `Date` if the message has none, in a format Gmail displays folded; always set `Date` in the script.
- Gmail files the first messages from a new sending IP in Spam; marking one "Not spam" fixes it.
- Location files missing or stale: the report still sends; rows lose their place and the GeoIP status row names the file to fix (run `site-report-geodata`).
- A scanner that fires 19 requests in one second appears in the log before fail2ban can act; it is banned a second later and the report shows it as banned, which is correct.
- Don't send forged or misaligned test mail from the box; test with real sender domains only.
- Graphics for Fastmail: the coloured edge on the status rows is a `<td bgcolor>` holding `&nbsp;`, not an empty div; Fastmail strips empty elements and `opacity`.
- Phone layout: `overflow-wrap:anywhere` belongs on `td` only; on `th` it breaks short headings mid-word ("BA / NS"). Numeric cells need `white-space:nowrap` or a two-digit count wraps onto two lines in a narrow column. Phone-only text is a `<span class="m" style="display:none">` that the media query switches on, so clients without `<style>` support never see it.
- Tiles are separated by 6 px spacer cells, not `border-spacing`, because spacing is not reliably overridable on a phone.
- A 301 is not a read. `/wp-login.php` stayed in "Most read" after 404s were removed until the list was restricted to served statuses.
- A hits threshold alone empties the table on a quiet site; keep the `MIN_ROWS` floor.
- The Code row will always be amber right after you edit the report script itself, until that edit is pulled into the checkout and pushed. That is the row doing its job.
- `mysql -N` prints NULL as the word `NULL`; the tracked-visits query wraps every column in `IFNULL()` so blanks stay blank.
- Two scripts sending "the daily email" for one site is how the layouts drifted apart in the first place (the PHP one predated the Python one by a year). Retire the old one rather than restyling it. The same went for the Fail2Ban email: its three SQL queries were lifted into the report unchanged so the numbers stayed comparable day to day.
- `fail2ban-client status <jail>` takes about 50 ms each; ten calls once per run is fine, do not call it per site.

## 8. Appendix: full sources

### /usr/local/bin/site-visitor-report.py

```python
#!/usr/bin/python3 -I
"""Daily visitor report across every vhost on this server.

One email, a section per site. No cookies, no tracking pixel, no JavaScript -
this reads Apache access logs and nothing else. Visitor addresses are placed with the
MaxMind GeoLite2 City + ASN databases and Apple's Private Relay ranges held on this box
(/var/lib/site-visitor-report/geo, refreshed weekly by site-report-geodata, ROP-341); no
address is ever sent to a third party.
"""
import email.utils
import html, ipaddress, json, os, re, subprocess, sys, urllib.parse, urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from math import asin, cos, log10, radians, sin, sqrt

import maxminddb

LOGDIR = "/var/log/apache2"
TO = "mail@robertpowell.com"
FROM_USER = "server"           # every report is sent from server@<the site it is about>
# No per-site fallback: a report must only ever come from its own domain.
SENDER_OVERRIDE = {}
GEO_DIR = "/var/lib/site-visitor-report/geo"
PC_CACHE = "/opt/ropo-blog/reports/postcode-cache.json"
LEARNED = "/opt/ropo-blog/data/known-ips.json"
HOURS, NEAR_KM, LEARNED_MAX_AGE_DAYS = 24, 25, 120
HOME_OUTCODE, WATCH_OUTCODE = "GU9", "GU5"
KNOWN_IPS = {"81.103.25.79": "You"}

# A dormant site would otherwise mail you an empty report every morning.
# Set False if you would rather have one per domain regardless.
SKIP_EMPTY = True

# label, log file, include in the report?
SITES = [
    ("robertpowell.com",        "robertpowell.com-access.log",          True),
    ("robertpowell.net",        "robertpowell.net-access.log",          True),
    ("rpowell.co.uk",           "rpowell.co.uk-access.log",             True),
    ("ultrasecret.net",         "ultrasecret.net-access.log",           True),
    ("highlyconfidential.co.uk","highlyconfidential.co.uk-access.log",  True),
    ("robertpowell.org",        "robertpowell.org-access.log",          True),
    ("ittybit.co.uk",           "ittybit.co.uk-access.log",             True),
]
# Outbound links a site routes through a local redirect so clicks show up in its access log:
# label -> (path prefix, tile label, {suffix: language}). None here since ropo.co moved to the ropo.uk box (2026-11-05),
# whose report now carries its "Ropo.com clicks" tile.
OUTBOUND = {}
# Machine-only traffic, counted but not detailed: mail servers fetching an
# MTA-STS policy are not visitors, and the catch-all is pure scanner noise.
MACHINE_LOG = "other_vhosts_access.log"
# Where each site's contact form logs accepted messages (submissions.jsonl, one JSON object per line).
CONTACT_DATA = {
    "robertpowell.com":         "/var/www/shared/contact/data/robertpowell.com",
    "robertpowell.net":         "/var/www/shared/contact/data/robertpowell.net",
    "rpowell.co.uk":            "/var/www/shared/contact/data/rpowell.co.uk",
    "ultrasecret.net":          "/var/www/shared/contact/data/ultrasecret.net",
    "highlyconfidential.co.uk": "/var/www/highlyconfidential.co.uk/data",
    "robertpowell.org":         "/var/www/robertpowell.org/data",
    "ittybit.co.uk":            "/var/www/ittybit.co.uk/data",
}

# Sites whose pages include track.php (-> MySQL visits.events). Only robertpowell.net until ROP-291
# extends tracking to the other four. Replaces the legacy 09:00 visitor-report.php email (ROP-320).
TRACKED = {"robertpowell.net"}


def tracked_visits(label):
    """Last 24 h of track.php rows for this site, newest first (None = site has no tracking).
    Crawler rows and the updown.io monitor are excluded, like the old PHP report did."""
    if label not in TRACKED:
        return None
    rc, out = _run(["mysql", "-N", "-B", "-e",
                    "SELECT DATE_FORMAT(timestamp,'%H:%i'), ipaddress, IFNULL(city,''), IFNULL(country,''), "
                    "IFNULL(pagevisited,'/'), IFNULL(browser,''), IFNULL(os,''), IFNULL(device,'') "
                    "FROM visits.events WHERE timestamp >= NOW() - INTERVAL 24 HOUR "
                    "AND IFNULL(iscrawler,0) = 0 AND (useragent IS NULL OR useragent NOT LIKE '%updown.io%') "
                    "ORDER BY id DESC"], 20)
    if rc != 0:
        return []
    rows = []
    for ln in out.splitlines():
        f = ln.split("\t")
        if len(f) >= 8:
            rows.append(dict(when=f[0], ip=f[1], city=f[2], country=f[3], page=f[4] or "/",
                             browser=f[5], os=f[6], device=f[7]))
    return rows


# matches both "combined" and "vhost_combined" (leading %v:%p)
LINE = re.compile(
    r'^(?:(?P<vhost>[\w.\-]+):\d+\s+)?(?P<ip>\S+) \S+ \S+ \[(?P<ts>[^\]]+)\] '
    r'"(?P<method>[A-Z]+) (?P<path>\S*) [^"]*" (?P<status>\d{3}) (?P<size>\S+) '
    r'"(?P<ref>[^"]*)" "(?P<ua>[^"]*)"')
BOT = re.compile(r'bot|crawler|spider|slurp|facebookexternalhit|updown\.io|pingdom|'
                 r'uptimerobot|semrush|ahrefs|mj12|dotbot|petalbot|censys|zgrab|masscan|'
                 r'python-requests|curl/|wget|go-http-client|scrapy|headlesschrome|'
                 r'phantomjs|monitoring|statuscake|site24x7|health|crusader-worker', re.I)
ASSET = re.compile(r'\.(css|js|svg|ico|png|jpe?g|gif|webp|woff2?|map|txt|xml)$', re.I)

A, INK, MUT, FNT = "#a3571a", "#1b1a18", "#5d5a55", "#8d8880"
RULE, BG, SURF, INDIGO = "#e4e0d9", "#fbfaf8", "#ffffff", "#26304d"


def jload(p, d=None):
    try:
        return json.load(open(p))
    except Exception:
        return {} if d is None else d


def jsave(p, o):
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        json.dump(o, open(p, "w"), indent=1, sort_keys=True)
    except Exception:
        pass


def learned():
    out, cut = {}, datetime.now(timezone.utc) - timedelta(days=LEARNED_MAX_AGE_DAYS)
    for ip, e in (jload(LEARNED) or {}).items():
        try:
            seen = datetime.strptime(e.get("last_seen", ""), "%Y-%m-%d %H:%M:%S") \
                       .replace(tzinfo=timezone.utc)
        except Exception:
            seen = None
        if seen is None or seen >= cut:
            out[ip] = e.get("label") or "You"
    return out


def banned():
    """Every IP fail2ban currently has banned, across all jails, as a set."""
    try:
        import ast
        out = subprocess.run(["/usr/bin/fail2ban-client", "banned"], capture_output=True,
                             text=True, timeout=20).stdout
        return {ip for jail in ast.literal_eval(out.strip()) for v in jail.values() for ip in v}
    except Exception as e:
        print(f"fail2ban list failed: {e}", file=sys.stderr)
        return set()


# Network names that are datacentres, not people: the "hosting" badge. Matched on the
# GeoLite2-ASN organisation, so it is a best guess (same list as ropo.uk's report).
HOSTING = re.compile(
    r'amazon|aws|google|microsoft|azure|digitalocean|ovh|hetzner|linode|akamai|vultr|choopa|'
    r'constant company|contabo|scaleway|online s\.?a\.?s|alibaba|tencent|huawei cloud|oracle|'
    r'm247|leaseweb|hostinger|ionos|datacamp|cdn77|cloudflare|fastly|g-core|gcore|colocrossing|'
    r'quadranet|servers\.com|selectel|timeweb|aeza|pfcloud|stark industries|hostkey|worldstream|'
    r'netcup|ipxo|zenlayer|interserver|frantech|buyvm|dedipath|serverion|nforce|i3d|limestone|'
    r'webnx|kamatera|upcloud|hivelocity|psychz|tzulo|hostroyale|ucloud|bytedance|byteplus|'
    r'cyber ?assets|internet utilities|global connectivity solutions|techoff|unmanaged ltd|'
    r'flyservers|hosting|datacenter|data center|cloud|vps|server', re.I)


class Geo(dict):
    """ip -> {city zip country countryCode lat lon isp proxy hosting}, looked up on first use from
    the local databases (same shape the old ip-api.com cache had, so the rest of the report is
    unchanged). .problems lists anything missing or stale for the status strip."""

    def __init__(self):
        super().__init__()
        now = datetime.now(timezone.utc)
        self.problems, self.ages = [], {}
        self.city = self._open("GeoLite2-City.mmdb", now)
        self.asn = self._open("GeoLite2-ASN.mmdb", now)
        self.relay = defaultdict(set)   # (version, prefixlen) -> {network int}
        p = os.path.join(GEO_DIR, "apple-private-relay.csv")
        try:
            for ln in open(p):
                try:
                    n = ipaddress.ip_network(ln.split(",", 1)[0].strip(), strict=False)
                except ValueError:
                    continue
                self.relay[(n.version, n.prefixlen)].add(int(n.network_address))
            self.ages["relay"] = (now - datetime.fromtimestamp(os.path.getmtime(p), timezone.utc)).days
        except OSError:
            self.problems.append("Apple Private Relay ranges missing, so no proxy badges")

    def _open(self, name, now):
        p = os.path.join(GEO_DIR, name)
        try:
            age = (now - datetime.fromtimestamp(os.path.getmtime(p), timezone.utc)).days
            self.ages[name] = age
            if age > 21:
                self.problems.append(f"{name} is {age} days old; the weekly site-report-geodata run is failing")
            return maxminddb.open_database(p)
        except Exception:
            self.problems.append(f"{name} missing; run site-report-geodata")
            return None

    def _is_relay(self, ip):
        try:
            a = ipaddress.ip_address(ip)
        except ValueError:
            return False
        bits = 32 if a.version == 4 else 128
        n = int(a)
        for (ver, plen), nets in self.relay.items():
            if ver == a.version and (n >> (bits - plen) << (bits - plen)) in nets:
                return True
        return False

    def get(self, ip, default=None):
        if ip in self:
            return self[ip]
        g = {"city": "", "zip": "", "country": "", "countryCode": "", "lat": None, "lon": None,
             "isp": "", "proxy": False, "hosting": False}
        try:
            c = self.city.get(ip) if self.city else None
        except ValueError:
            c = None
        if c:
            g["city"] = (c.get("city") or {}).get("names", {}).get("en", "")
            g["zip"] = (c.get("postal") or {}).get("code", "")
            g["country"] = (c.get("country") or {}).get("names", {}).get("en", "")
            g["countryCode"] = (c.get("country") or {}).get("iso_code", "")
            loc = c.get("location") or {}
            # Without a city, GeoLite2's point is the country's centre (the UK's is in London,
            # 56 km from GU9), and accuracy_radius says so (200-1000 km). Don't call that a distance.
            if g["city"] and (loc.get("accuracy_radius") or 9999) <= 100:
                g["lat"], g["lon"] = loc.get("latitude"), loc.get("longitude")
        try:
            a = self.asn.get(ip) if self.asn else None
        except ValueError:
            a = None
        if a:
            g["isp"] = a.get("autonomous_system_organization", "") or ""
        g["proxy"] = self._is_relay(ip)
        g["hosting"] = bool(g["isp"]) and not g["proxy"] and bool(HOSTING.search(g["isp"]))
        self[ip] = g
        return g


def geo(ips, cache):
    """Kept for the call sites: every lookup is local now, so this only warms the cache."""
    for ip in ips:
        cache.get(ip)
    return cache


def outcode(oc, cache):
    oc = (oc or "").upper().strip()
    if not oc:
        return None
    if oc in cache:
        return cache[oc]
    try:
        with urllib.request.urlopen(
                f"https://api.postcodes.io/outcodes/{urllib.parse.quote(oc)}", timeout=15) as r:
            res = (json.load(r) or {}).get("result") or {}
        cache[oc] = ({"lat": res["latitude"], "lon": res["longitude"],
                      "district": (res.get("admin_district") or [""])[0]}
                     if res.get("latitude") is not None else None)
    except Exception:
        cache[oc] = None
    return cache[oc]


def km(a, b, c, d):
    if None in (a, b, c, d):
        return None
    p1, p2 = radians(a), radians(c)
    h = sin(radians(c - a) / 2) ** 2 + cos(p1) * cos(p2) * sin(radians(d - b) / 2) ** 2
    return 2 * 6371.0 * asin(sqrt(h))


def band(d):
    if d is None:
        return ("unknown", FNT, 0)
    w = max(3, min(100, int(log10(d + 1) / log10(20000) * 100)))
    if d <= 5:    return ("on the doorstep", A, w)
    if d <= 25:   return ("local", "#c07434", w)
    if d <= 100:  return ("nearby", INDIGO, w)
    if d <= 500:  return ("a fair way", "#4a5878", w)
    if d <= 2000: return ("distant", "#6b7590", w)
    return ("far away", FNT, w)


def read(path, want_vhost=None):
    cut = datetime.now(timezone.utc) - timedelta(hours=HOURS)
    rows = []
    for p in (path + ".1", path):
        if not os.path.exists(p):
            continue
        for line in open(p, errors="replace"):
            m = LINE.match(line)
            if not m:
                continue
            try:
                ts = datetime.strptime(m.group("ts"), "%d/%b/%Y:%H:%M:%S %z")
            except ValueError:
                continue
            if ts < cut:
                continue
            d = m.groupdict()
            if want_vhost and d.get("vhost") and want_vhost not in d["vhost"]:
                continue
            d["dt"] = ts
            d["bot"] = bool(BOT.search(d["ua"])) or d["ua"] in ("-", "")
            # test the address without its query string: /static/style.css?v=123 is a file, not a page
            d["asset"] = bool(ASSET.search(d["path"].split("?", 1)[0]))
            rows.append(d)
    return rows


def esc(s):
    return html.escape(str(s or ""))


def outbound_clicks(label, rows):
    """(total, {language: n}) of non-bot clicks on the site's outbound redirect in the last HOURS hours,
    or None when the site has no such link."""
    if label not in OUTBOUND:
        return None
    prefix, _, langs = OUTBOUND[label]
    per = {name: 0 for name in langs.values()}
    total = 0
    for r in rows:
        if r["bot"] or not r["path"].startswith(prefix):
            continue
        total += 1
        suffix = r["path"][len(prefix):].strip("/").split("?")[0]
        if suffix in langs:
            per[langs[suffix]] += 1
    return total, per


def contacts_sent(label):
    """Messages accepted by the site's contact form in the last HOURS hours."""
    path = os.path.join(CONTACT_DATA.get(label, ""), "submissions.jsonl")
    cut = datetime.now(timezone.utc) - timedelta(hours=HOURS)
    n = 0
    try:
        for line in open(path, errors="replace"):
            try:
                ts = datetime.fromisoformat(json.loads(line).get("ts", ""))
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                if ts >= cut:
                    n += 1
            except Exception:
                continue
    except OSError:
        pass
    return n


def https(u):
    """Force https on any URL or bare host we put in the email. Gmail turns bare
    domains and http:// text into http links; an explicit https anchor stops that."""
    u = str(u or "").strip()
    u = re.sub(r"^https?://", "", u, flags=re.I)
    return "https://" + u


def link(text, url, color=None):
    style = f'color:{color};text-decoration:none' if color else 'color:inherit;text-decoration:none'
    return f'<a href="{esc(https(url))}" style="{style}">{esc(text)}</a>'


def visitors_for(rows, gcache, pcc, home, known, bans=frozenset()):
    people = [r for r in rows if not r["bot"] and not r["ip"].startswith("127.")]
    pages = [r for r in people if not r["asset"]]
    ips = sorted({r["ip"] for r in people})
    geo(ips, gcache)
    out = []
    for ip in ips:
        hits = [r for r in people if r["ip"] == ip]
        pg = [r for r in hits if not r["asset"]]
        g = gcache.get(ip, {})
        v = {"ip": ip, "hits": len(pg) or len(hits),
             "last": max(r["dt"] for r in hits),
             "paths": [(r["path"], r.get("status") if r.get("status") in GONE else "") for r in pg][:5],
             "city": g.get("city", ""), "zip": g.get("zip", ""),
             "country": g.get("country", ""), "cc": g.get("countryCode", ""),
             "isp": g.get("isp", ""), "lat": g.get("lat"), "lon": g.get("lon"),
             "flags": [k for k in ("proxy", "hosting") if g.get(k)],
             "known": known.get(ip, ""), "banned": ip in bans}
        oc = ""
        m = re.match(r"^([A-Z]{1,2}\d{1,2}[A-Z]?)", (v["zip"] or "").upper())
        if m and v["cc"] == "GB":
            oc = m.group(1)
        v["outcode"] = oc
        v["is_gu"] = oc.startswith("GU")
        v["dist"] = km(home["lat"], home["lon"], v["lat"], v["lon"]) if home else None
        if oc and home:
            o = outcode(oc, pcc)
            if o:
                v["dist"] = km(home["lat"], home["lon"], o["lat"], o["lon"])
        if v["known"]:
            v.update(dist=0.0, outcode=HOME_OUTCODE, is_gu=True)
        out.append(v)
    # Closest first: guests by distance from home, unplaceable ones after them,
    # your own addresses at the bottom. Ties break by most recent hit.
    def _order(v):
        d = v.get("dist")
        return (1 if v.get("known") else 0, d is None, d if d is not None else 0.0, -v["last"].timestamp())
    out.sort(key=_order)
    return out, pages, [r for r in rows if r["bot"]]


# Phone layout (added 2026-11-28). The page was a fixed 650 px desktop table: seven summary tiles in one
# row and five-column visitor tables could not shrink below 500-650 px, so on a portrait iPhone the mail
# app scaled or clipped the sections. Below 600 px: tiles wrap into full-width rows, visitor tables become
# one stacked card per visitor, other tables get tighter padding and may break long words.
# Desktop is untouched: every rule lives inside the media query; a client that drops <style> shows the
# desktop layout exactly as before.
MOBILE_CSS = """<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body{-webkit-text-size-adjust:100%;text-size-adjust:100%}
@media only screen and (max-width:600px){
 .wrap{padding:14px 8px !important}
 .tiles{table-layout:fixed !important}
 .tiles td.gap{width:3px !important}
 .tiles td.tile{padding:10px 1px 8px 1px !important;vertical-align:top !important}
 .tiles .tn{font-size:19px !important}
 .tiles .tl{font-size:8px !important;letter-spacing:0 !important;word-break:break-word !important}
 .sec>tbody>tr>td,.sec>tbody>tr>th{padding-left:8px !important;padding-right:8px !important}
 .sec>tbody>tr>td{word-break:break-word !important;overflow-wrap:anywhere !important}
 .cards,.cards>tbody{display:block !important;width:auto !important}
 .cards>tbody>tr.hd{display:none !important}
 .cards>tbody>tr{display:block !important;display:flex !important;flex-wrap:wrap !important;align-items:baseline !important;
  box-sizing:border-box !important;padding:8px 10px 4px 10px !important;border-bottom:1px solid #e4e0d9 !important}
 .cards>tbody>tr>td{display:block !important;width:auto !important;box-sizing:border-box !important;
  padding:0 0 3px 0 !important;border:0 !important;text-align:left !important;white-space:normal !important;
  word-break:break-word !important;overflow-wrap:anywhere !important}
 .cards td.c-when{order:1 !important;margin-right:8px !important}
 .cards td.c-when div{display:none !important}
 .cards td.c-who{order:2 !important;flex:1 1 calc(100% - 140px) !important;min-width:0 !important}
 .cards td.c-who div{display:inline !important;margin-left:5px !important}
 .cards td.c-hits{order:3 !important;margin-left:8px !important;font-size:13px !important;white-space:nowrap !important}
 .cards td.c-dist{order:4 !important;flex:0 0 auto !important;margin-right:10px !important;white-space:nowrap !important}
 .cards td.c-dist div{display:inline !important;margin:0 4px 0 0 !important}
 .cards .bar{display:none !important}
 .cards td.c-net{order:5 !important;flex:1 1 0 !important;min-width:0 !important}
 .cards td.c-net .brk br{display:none !important}
 .cards td.c-net .brk span{margin-right:8px !important}
 .m{display:inline !important}
 .brk,.brk span,.brk a{word-break:break-all !important}
}
</style>"""


# Visitor list (RP, 28 Nov 2026): busiest first, and only visitors with at least this many page views.
# Your own addresses and anyone within NEAR_KM are always listed, however few pages they read; the
# rest are counted in the tiles and summed in a line under the table.
MIN_HITS = 5
MIN_ROWS = 10         # the busiest ten are always listed, so a quiet site's list is never empty
NOT_FOUND_ROWS = 12   # rows in the "Not found" table
SERVED = ("200", "206", "304")   # counts towards "Most read"
GONE = ("404", "410")            # tagged in visitor rows and listed under "Not found"


def rows_html(vis, empty="No human visitors in the last 24 hours."):
    out = []
    for v in vis:
        lbl, col, w = band(v.get("dist"))
        d = v.get("dist")
        dtxt = ("0 km" if v.get("known") else
                (f"{d:.0f} km" if d is not None and d >= 1 else ("<1 km" if d is not None else "—")))
        bar = (f'<table class="bar" width="100%" cellpadding="0" cellspacing="0" style="margin-top:4px;'
               f'background:{RULE};height:5px;border-radius:3px"><tr>'
               f'<td width="{w}%" style="background:{col};height:5px;border-radius:3px;'
               f'font-size:0;line-height:0">&nbsp;</td><td style="font-size:0;line-height:0">'
               f'&nbsp;</td></tr></table>') if d is not None else ""
        if v.get("known"):
            who = (f'<b style="color:{A}">{esc(v["known"])}</b>'
                   f'<div style="color:{FNT};font-size:11px">IP says {esc(v["city"])} {esc(v["zip"])}</div>')
        else:
            chip = ""
            if v["outcode"]:
                bgc = INDIGO if v["is_gu"] else "#9a948c"
                chip = (f'<span style="display:inline-block;font:600 10px/1.6 ui-monospace,monospace;'
                        f'color:#fff;background:{bgc};padding:1px 6px;border-radius:2px;'
                        f'margin-left:5px">{esc(v["outcode"])}</span>')
            who = ((esc(v["city"]) or "—") + chip +
                   f'<div style="color:{FNT};font-size:11px">{esc(v["country"])}</div>')
        flg = (f'<span style="display:inline-block;font:600 9px/1.5 ui-monospace,monospace;'
               f'color:#fff;background:#b3261e;padding:1px 6px;border-radius:2px;margin-left:4px;'
               f'letter-spacing:.06em">BANNED</span>') if v.get("banned") else ""
        flg += "".join(f'<span style="display:inline-block;font:500 9px/1.5 ui-monospace,monospace;'
                      f'color:#fff;background:{"#b3541f" if f=="hosting" else INDIGO};'
                      f'padding:1px 5px;border-radius:2px;margin-left:4px">{f}</span>'
                      for f in v["flags"])
        # an address that does not exist (the server answered 404) carries a small red tag
        nf = lambda code: f'&nbsp;<b style="font:600 9px ui-monospace,monospace;color:#b3261e">{code}</b>' if code else ""
        paths = "<br>".join(f'<span style="color:{MUT}">{esc(p[:44])}{nf(code)}</span>'
                            for p, code in v["paths"]) or "—"
        out.append(
          f'<tr><td class="c-when" style="padding:11px 12px;border-bottom:1px solid {RULE};font:600 12px '
          f'ui-monospace,monospace;color:{INK};white-space:nowrap;vertical-align:top">'
          f'{v["last"]:%H:%M}<div style="font-weight:400;font-size:10px;color:{FNT}">{esc(v["ip"])}</div></td>'
          f'<td class="c-who" style="padding:11px 12px;border-bottom:1px solid {RULE};font:13px -apple-system,'
          f'Segoe UI,Arial,sans-serif;color:{INK};vertical-align:top">{who}{flg}</td>'
          f'<td class="c-dist" style="padding:11px 12px;border-bottom:1px solid {RULE};vertical-align:top;width:112px">'
          f'<div style="font:600 12px ui-monospace,monospace;color:{col}">{dtxt}</div>{bar}'
          f'<div style="font:9px ui-monospace,monospace;color:{FNT};margin-top:3px">{lbl}</div></td>'
          f'<td class="c-net" style="padding:11px 12px;border-bottom:1px solid {RULE};font:11px -apple-system,'
          f'Segoe UI,Arial,sans-serif;color:{MUT};vertical-align:top">{esc(v["isp"][:28]) or "—"}'
          f'<span class="m" style="display:none;font:10px ui-monospace,monospace;color:{FNT}"> &middot; {esc(v["ip"])}</span>'
          f'<div class="brk" style="font:10px ui-monospace,monospace;color:{FNT};margin-top:3px">{paths}</div></td>'
          f'<td class="c-hits" style="padding:11px 12px;border-bottom:1px solid {RULE};font:600 14px ui-monospace,'
          f'monospace;color:{A};text-align:right;vertical-align:top">{v["hits"]}'
          f'<span class="m" style="display:none"> hit{"" if v["hits"] == 1 else "s"}</span></td></tr>')
    if not out:
        out = [f'<tr><td colspan="5" style="padding:24px;text-align:center;color:{FNT};'
               f'font:13px -apple-system,Segoe UI,Arial,sans-serif">{empty}</td></tr>']
    return "".join(out)


def banned_section(rows, th):
    if not rows:
        return ""
    return (f'<tr><td style="padding-top:22px">'
            f'<div style="font:600 11px/1 ui-monospace,monospace;letter-spacing:.09em;'
            f'text-transform:uppercase;color:#b3261e;padding-bottom:8px">Banned by fail2ban '
            f'&middot; {len(rows)}</div>'
            f'<table class="sec cards" width="100%" cellpadding="0" cellspacing="0" style="background:{SURF};'
            f'border:1px solid {RULE};border-left:3px solid #b3261e;border-collapse:collapse">'
            f'<tr class="hd" style="background:{BG}"><th align="left" style="{th}">When</th>'
            f'<th align="left" style="{th}">Who / where</th><th align="left" style="{th}">From {HOME_OUTCODE}</th>'
            f'<th align="left" style="{th}">Network &amp; pages</th><th align="right" style="{th}">Hits</th></tr>'
            f'{rows_html(rows)}</table>'
            f'<div style="font:10px/1.5 ui-monospace,monospace;color:{FNT};margin-top:6px">'
            f'Addresses currently in a fail2ban jail. They are left out of the visitor count and the '
            f'closeness summary above.</div></td></tr>')


def render_site(label, vis, pages, bots, day, home, watch_ring, contacts=0, status="", tracked=None,
                f2b=None, site_ips=frozenset(), gcache=None, clicks=None):
    banned_rows = [v for v in vis if v.get("banned")]
    vis = [v for v in vis if not v.get("banned")]
    guests = [v for v in vis if not v.get("known")]
    others = guests
    by_hits = sorted(vis, key=lambda v: (-v["hits"], v["dist"] if v.get("dist") is not None else 1e9))
    shown = [v for i, v in enumerate(by_hits)
             if i < MIN_ROWS or v["hits"] >= MIN_HITS or v.get("known")
             or (v.get("dist") is not None and v["dist"] <= NEAR_KM)]
    quiet = len(vis) - len(shown)
    quiet_note = (f'<div style="font:11px/1.6 ui-monospace,monospace;color:{FNT};margin-top:6px">'
                  f'{quiet} more visitor{"" if quiet == 1 else "s"} with fewer than {MIN_HITS} page views '
                  f'{"is" if quiet == 1 else "are"} not listed (counted in the tiles above). '
                  f'Anyone within {NEAR_KM} km is always listed.</div>') if quiet else ""
    local = sorted([v for v in others if v.get("dist") is not None and v["dist"] <= NEAR_KM],
                   key=lambda v: v["dist"])
    gu = [v for v in others if v.get("is_gu")]
    hits = [v for v in others if v.get("outcode") in watch_ring]
    nearest = min((v for v in others if v.get("dist") is not None),
                  key=lambda v: v["dist"], default=None)
    if hits:
        headline = (f'<span style="color:{A};font-weight:700">{len(hits)} from {WATCH_OUTCODE} '
                    f'or next to it</span>')
    elif local:
        headline = (f'<span style="color:{A};font-weight:700">{len(local)} within {NEAR_KM} km '
                    f'of {HOME_OUTCODE}</span>')
    elif nearest:
        headline = (f'Nearest was <b>{esc(nearest["city"] or nearest["country"])}</b>, '
                    f'{nearest["dist"]:.0f} km away')
    else:
        headline = "Nobody close enough to place"
    chips = "".join(
        f'<span style="display:inline-block;font:600 11px/1.7 ui-monospace,monospace;color:#fff;'
        f'background:{A if v.get("outcode") in watch_ring else INDIGO};padding:2px 7px;'
        f'border-radius:2px;margin:0 5px 5px 0">{esc(v.get("outcode") or v["city"] or "?")}'
        f' &middot; {v["dist"]:.0f}km</span>' for v in gu) or \
        f'<span style="color:{FNT};font:12px -apple-system,Segoe UI,Arial,sans-serif">none today</span>'

    # Most read = pages actually served. Requests answered 404 or 410 (old WordPress addresses,
    # probes) get their own table instead; redirects and refusals are in neither (RP, 28 Nov 2026).
    top = Counter(r["path"] for r in pages if r.get("status") in SERVED).most_common(7)
    missing = Counter(r["path"] for r in pages if r.get("status") in GONE)
    miss_title = (f'Not found (404 / 410) &middot; {sum(missing.values())} request{"" if sum(missing.values()) == 1 else "s"} '
                  f'for {len(missing)} address{"" if len(missing) == 1 else "es"}'
                  + (f' &middot; top {NOT_FOUND_ROWS}' if len(missing) > NOT_FOUND_ROWS else ''))
    refs = Counter(r["ref"] for r in pages
                   if r["ref"] not in ("-", "") and label not in r["ref"]).most_common(5)
    ctry = Counter(v["country"] for v in others if v["country"]).most_common(5)

    def stat(n, l, c=INK):
        return (f'<td class="tile" style="padding:13px 14px;background:{SURF};border:1px solid {RULE};'
                f'text-align:center"><div class="tn" style="font:700 25px/1 -apple-system,Segoe UI,Arial,'
                f'sans-serif;color:{c}">{n}</div><div class="tl" style="font:500 9px/1.4 ui-monospace,monospace;'
                f'letter-spacing:.09em;text-transform:uppercase;color:{FNT};margin-top:5px">{l}</div></td>')

    # Tiles separated by 6 px spacer cells (not border-spacing, which also inset the row by 6 px at
    # each end so it never lined up with the boxes below). On a phone they stay on ONE row, equal
    # widths, smaller type (RP, 28 Nov 2026).
    tl = [stat(len(guests), "Visitors", A), stat(len(pages), "Page views"),
          stat(len({v["country"] for v in others if v["country"]}), "Countries"),
          stat(len(banned_rows), "Banned", "#b3261e"),
          stat(contacts, "Contacts sent", "#15803d" if contacts else FNT)]
    if clicks is not None:
        tl.append(stat(clicks[0], OUTBOUND[label][1], "#1d4ed8" if clicks[0] else FNT))
    tl.append(stat(len(bots), "Bot hits", FNT))
    tiles = (f'<table class="tiles" width="100%" cellpadding="0" cellspacing="0"><tr>'
             + '<td class="gap" width="6" style="width:6px;font-size:0;line-height:0">&nbsp;</td>'.join(tl)
             + '</tr></table>')

    def box(title, items, href=None):
        if not items:
            return ""
        li = "".join(
            f'<tr><td style="padding:7px 12px;border-bottom:1px solid {RULE};font:13px -apple-system,'
            f'Segoe UI,Arial,sans-serif;color:{INK}">'
            f'{link(str(k)[:56], href(k), INK) if href else esc(str(k)[:56])}</td>'
            f'<td align="right" style="padding:7px 12px;border-bottom:1px solid {RULE};white-space:nowrap;'
            f'font:600 13px ui-monospace,monospace;color:{A}">{n}</td></tr>' for k, n in items)
        return (f'<tr><td style="padding-top:20px"><div style="font:600 11px/1 ui-monospace,monospace;'
                f'letter-spacing:.09em;text-transform:uppercase;color:{FNT};padding-bottom:8px">{title}</div>'
                f'<table class="sec" width="100%" cellpadding="0" cellspacing="0" style="background:{SURF};'
                f'border:1px solid {RULE};border-collapse:collapse">{li}</table></td></tr>')

    th = (f'padding:8px 12px;font:600 9px ui-monospace,monospace;letter-spacing:.09em;'
          f'text-transform:uppercase;color:{FNT};border-bottom:1px solid {RULE}')

    def tracked_box(rows):
        # Same box as the other sections; only rendered for a site that feeds visits.events.
        if rows is None:
            return ""
        tdc = (f'padding:7px 12px;border-bottom:1px solid {RULE};font:13px -apple-system,Segoe UI,Arial,'
               f'sans-serif;color:{INK};vertical-align:top')
        sub = f'font:11px ui-monospace,monospace;color:{FNT}'
        if not rows:
            body = (f'<tr><td colspan="4" style="padding:12px;font:13px -apple-system,Segoe UI,Arial,sans-serif;'
                    f'color:{FNT}">No tracked visits in the last 24 hours.</td></tr>')
        else:
            body = "".join(
                f'<tr><td style="{tdc}">{esc(r["when"])}</td>'
                f'<td style="{tdc}">{esc(r["ip"])}<div style="{sub}">'
                f'{esc(", ".join(x for x in (r["city"], r["country"]) if x) or "unplaced")}</div></td>'
                f'<td style="{tdc}">{link(r["page"][:40], label + r["page"], INK)}</td>'
                f'<td style="{tdc}">{esc(" / ".join(x for x in (r["browser"], r["os"], r["device"]) if x and x != "UNK") or "unknown")}</td></tr>'
                for r in rows[:20])
        n = len(rows)
        title = f'Tracked visits &middot; {n} in 24 h' + (', newest 20 shown' if n > 20 else '')
        return (f'<tr><td style="padding-top:22px"><div style="font:600 11px/1 ui-monospace,monospace;'
                f'letter-spacing:.09em;text-transform:uppercase;color:{FNT};padding-bottom:8px">{title}</div>'
                f'<table class="sec cards" width="100%" cellpadding="0" cellspacing="0" style="background:{SURF};border:1px solid {RULE};'
                f'border-collapse:collapse"><tr class="hd" style="background:{BG}">'
                f'<th align="left" style="{th}">When</th><th align="left" style="{th}">Who / where</th>'
                f'<th align="left" style="{th}">Page</th><th align="left" style="{th}">Browser / OS / device</th></tr>'
                f'{body}</table>'
                f'<div style="font:11px/1.6 ui-monospace,monospace;color:{FNT};margin-top:6px">'
                f'From track.php rows in MySQL (visits.events), not the access log; crawlers and the uptime monitor excluded.</div>'
                f'</td></tr>')

    return f'''<!doctype html><html><head>{MOBILE_CSS}</head><body style="margin:0;padding:0;background:{BG}">
<table class="wrap" width="100%" cellpadding="0" cellspacing="0" style="background:{BG};padding:24px 12px">
<tr><td align="center"><table width="650" cellpadding="0" cellspacing="0" style="max-width:650px;width:100%">

<tr><td style="padding-bottom:18px"><table cellpadding="0" cellspacing="0"><tr>
 <td style="padding-right:11px"><svg width="32" height="32" viewBox="0 0 100 100"
  xmlns="http://www.w3.org/2000/svg"><rect x="2" y="2" width="96" height="96" rx="20" fill="{INDIGO}"/>
  <g fill="none" stroke-width="8" stroke-linecap="round" stroke-linejoin="round">
  <path d="M20 16 V46 M20 16 H33 A9 9 0 0 1 33 32 H20 M31 32 L41 46" stroke="#eef1f7"/>
  <path d="M20 54 V84 M20 54 H33 A9 9 0 0 1 33 70 H20" stroke="#eef1f7"/>
  <circle cx="70" cy="35" r="11" stroke="#f0a55e"/><circle cx="70" cy="73" r="11" stroke="#f0a55e"/>
  </g></svg></td>
 <td><div style="font:700 20px/1.15 -apple-system,Segoe UI,Arial,sans-serif;color:{INK};
  letter-spacing:-.02em">{link(label, label + "/", INK)}</div>
  <div style="font:13px -apple-system,Segoe UI,Arial,sans-serif;color:{MUT};margin-top:2px">{day}</div>
 </td></tr></table></td></tr>

<tr><td>{tiles}</td></tr>
{status}

<tr><td style="padding-top:22px">
 <div style="font:600 11px/1 ui-monospace,monospace;letter-spacing:.09em;text-transform:uppercase;
  color:{FNT};padding-bottom:8px">How close to home</div>
 <table width="100%" cellpadding="0" cellspacing="0" style="background:{SURF};border:1px solid {RULE};
  border-left:3px solid {A}"><tr><td style="padding:13px 15px">
  <div style="font:15px/1.45 -apple-system,Segoe UI,Arial,sans-serif;color:{INK}">{headline}</div>
  <div style="font:11px ui-monospace,monospace;color:{FNT};margin-top:4px">from {HOME_OUTCODE}
   &nbsp;|&nbsp; watching {WATCH_OUTCODE} and its neighbours</div>
  <div style="margin-top:10px">{chips}</div></td></tr></table></td></tr>

<tr><td style="padding-top:22px">
 <div style="font:600 11px/1 ui-monospace,monospace;letter-spacing:.09em;text-transform:uppercase;
  color:{FNT};padding-bottom:8px">Visitors &middot; busiest first</div>
 <table class="sec cards" width="100%" cellpadding="0" cellspacing="0" style="background:{SURF};border:1px solid {RULE};
  border-collapse:collapse"><tr class="hd" style="background:{BG}">
  <th align="left" style="{th}">When</th><th align="left" style="{th}">Who / where</th>
  <th align="left" style="{th}">From {HOME_OUTCODE}</th>
  <th align="left" style="{th}">Network &amp; pages</th><th align="right" style="{th}">Hits</th></tr>
  {rows_html(shown, "No visitor read " + str(MIN_HITS) + " or more pages in the last 24 hours." if vis else "No human visitors in the last 24 hours.")}</table>{quiet_note}</td></tr>

{banned_section(banned_rows, th)}

{fail2ban_box(f2b, label, site_ips, gcache or {}, th) if f2b else ""}
{countries_box(ban_countries(f2b, lambda ip: (gcache or {}).get(ip, {}).get("country", "")), th) if f2b else ""}

{tracked_box(tracked)}

{box("Most read", top, lambda k: label + k)}{box(miss_title, missing.most_common(NOT_FOUND_ROWS))}{box("Came from", refs, https)}{box("Countries", ctry)}

<tr><td style="padding-top:24px;border-top:1px solid {RULE}">
 <div style="font:11px/1.65 ui-monospace,monospace;color:{FNT}">
 Apache access log for <b>{link(label, label + "/", INK)}</b> &mdash; <b>no cookies, no tracking pixel, no JavaScript</b>.
 Distance is from <b>{HOME_OUTCODE}</b>, using ONS postcode centroids where the visitor resolves to a
 UK postcode. It is approximate: the postcode is an outward district at best and the co-ordinates are
 a town centroid, not a person. Rows tagged <i>hosting</i> or <i>proxy</i> are machines.
 </div></td></tr>
</table></td></tr></table></body></html>'''


# ---------- fail2ban: one service for the whole box, summarised in every email (ROP-321) ----------
F2B_DB = "/var/lib/fail2ban/fail2ban.sqlite3"
F2B_EXPECTED_JAILS = 10  # 2026-10-31: shellprobe+connect+php-url-fopen merged into apache-probe; apache-modsecurity added
# Jails that protect one site; everything else watches all five vhosts (or ssh / the box).
JAIL_SITE = {"blog-login": "robertpowell.com", "app404": "robertpowell.com",
             "hc-contact": "highlyconfidential.co.uk"}


def fail2ban_data():
    """Jail table + top offenders for the last 24 h. Same three queries the old
    fail2ban-report.sh ran, so the numbers are comparable with its emails."""
    import sqlite3
    d = {"active": False, "jails": [], "top": [], "ban_ips": [], "tot": (0, 0, 0), "error": ""}
    _, act = _run(["systemctl", "is-active", "fail2ban"])
    d["active"] = act == "active"
    rc, out = _run(["/usr/bin/fail2ban-client", "status"], 20)
    names = []
    for ln in out.splitlines():
        if "Jail list:" in ln:
            names = [j.strip() for j in ln.split("Jail list:")[1].split(",") if j.strip()]
    since = int(datetime.now(timezone.utc).timestamp()) - HOURS * 3600
    try:
        con = sqlite3.connect(f"file:{F2B_DB}?mode=ro", uri=True, timeout=10)
        cur = con.cursor()
        for j in names:
            _, st = _run(["/usr/bin/fail2ban-client", "status", j], 20)
            now_banned = 0
            for ln in st.splitlines():
                if "Currently banned:" in ln:
                    try:
                        now_banned = int(ln.split(":")[-1])
                    except ValueError:
                        pass
            cur.execute("SELECT COUNT(*), COALESCE(SUM(json_extract(data,'$.failures')),0) "
                        "FROM bans WHERE jail=? AND timeofban >= ?", (j, since))
            bans, fails = cur.fetchone()
            d["jails"].append((j, now_banned, int(bans or 0), int(fails or 0)))
        cur.execute("SELECT ip, COUNT(*) AS n, GROUP_CONCAT(DISTINCT jail) FROM bans "
                    "WHERE timeofban >= ? GROUP BY ip ORDER BY n DESC, ip LIMIT 15", (since,))
        d["top"] = [(ip, int(n), (jl or "").split(",")) for ip, n, jl in cur.fetchall()]
        cur.execute("SELECT ip, COUNT(*) FROM bans WHERE timeofban >= ? GROUP BY ip", (since,))
        d["ban_ips"] = [(ip, int(n)) for ip, n in cur.fetchall()]
        con.close()
    except Exception as e:
        d["error"] = str(e)[:120]
    d["tot"] = (sum(x[1] for x in d["jails"]), sum(x[2] for x in d["jails"]), sum(x[3] for x in d["jails"]))
    return d


def fail2ban_status(f2b):
    """(colour, headline, detail) row for the status strip."""
    if not f2b["active"]:
        return BAD, "Fail2Ban not running", "systemctl status fail2ban; nothing is being banned"
    n = len(f2b["jails"])
    now_b, b24, f24 = f2b["tot"]
    detail = f"{n} jails; {b24} bans and {f24} failed attempts in the last 24 h"
    if f2b["error"]:
        return WARN, f"Active, {n} jails, DB unreadable", f2b["error"]
    if n < F2B_EXPECTED_JAILS:
        return WARN, f"Active but only {n} of {F2B_EXPECTED_JAILS} jails", detail + "; check jail.local"
    return GOOD, f"Active, {n} jails, {now_b} banned now", detail


COUNTRY_ROWS = 10


def ban_countries(f2b, country_of):
    """[(country, bans, distinct IPs)] for every ban in the last 24 h, most bans first.
    Same rows as the jail table (fail2ban's own database). Unplaceable IPs are "Unknown"."""
    bans, ips = Counter(), Counter()
    for ip, n in f2b["ban_ips"]:
        c = country_of(ip) or "Unknown"
        bans[c] += n
        ips[c] += 1
    return [(c, b, ips[c]) for c, b in sorted(bans.items(), key=lambda x: (-x[1], x[0]))]


def countries_text(rows):
    if not rows:
        return ""
    out = [f"Top countries of bans, last 24 h (country  bans  IPs), {len(rows)} countries:"]
    out += [f"  {c[:24]:<24} {b:>5} {n:>5}" for c, b, n in rows[:COUNTRY_ROWS]]
    rest = rows[COUNTRY_ROWS:]
    if rest:
        out.append(f"  {'%d other countries' % len(rest):<24} {sum(r[1] for r in rest):>5} {sum(r[2] for r in rest):>5}")
    return "\n".join(out) + "\n"


def countries_box(rows, th):
    if not rows:
        return ""
    tdc = (f'padding:7px 12px;border-bottom:1px solid {RULE};font:13px -apple-system,Segoe UI,Arial,'
           f'sans-serif;color:{INK};vertical-align:middle')
    num = f'{tdc};font:600 13px ui-monospace,monospace;text-align:right;white-space:nowrap'
    top_n = rows[0][1] or 1

    def bar(b):
        w = max(2, int(b * 100 / top_n))
        return (f'<table width="100%" cellpadding="0" cellspacing="0" style="background:{RULE};height:5px;'
                f'border-radius:3px"><tr><td width="{w}%" style="background:#b3261e;height:5px;border-radius:3px;'
                f'font-size:0;line-height:0">&nbsp;</td><td style="font-size:0;line-height:0">&nbsp;</td></tr></table>')
    body = "".join(
        f'<tr><td style="{tdc}">{esc(c)}</td><td style="{tdc};width:38%">{bar(b)}</td>'
        f'<td style="{num};color:{A}">{b}</td><td style="{num};color:{MUT}">{n}</td></tr>'
        for c, b, n in rows[:COUNTRY_ROWS])
    rest = rows[COUNTRY_ROWS:]
    if rest:
        body += (f'<tr style="background:{BG}"><td style="{tdc};color:{MUT}">{len(rest)} other countries</td>'
                 f'<td style="{tdc}"></td><td style="{num};color:{MUT}">{sum(r[1] for r in rest)}</td>'
                 f'<td style="{num};color:{MUT}">{sum(r[2] for r in rest)}</td></tr>')
    return (f'<tr><td style="padding-top:16px"><div style="font:600 11px/1 ui-monospace,monospace;letter-spacing:.09em;'
            f'text-transform:uppercase;color:{FNT};padding-bottom:8px">Top countries of bans &middot; '
            f'{len(rows)} countr{"y" if len(rows) == 1 else "ies"} &middot; last 24 h</div>'
            f'<table class="sec" width="100%" cellpadding="0" cellspacing="0" style="background:{SURF};border:1px solid {RULE};'
            f'border-collapse:collapse"><tr style="background:{BG}"><th align="left" style="{th}">Country</th>'
            f'<th style="{th}"></th><th align="right" style="{th}">Bans</th><th align="right" style="{th}">IPs</th></tr>'
            f'{body}</table></td></tr>')


def fail2ban_text(f2b):
    lines = ["Fail2Ban, last 24 h (jail  banned-now  bans  failed):"]
    lines += [f"  {j:<16} {c:>5} {b:>5} {f:>6}" for j, c, b, f in f2b["jails"]]
    now_b, b24, f24 = f2b["tot"]
    lines.append(f"  {'total':<16} {now_b:>5} {b24:>5} {f24:>6}")
    if f2b["top"]:
        lines.append("Top offenders:")
        lines += [f"  {ip:<40} {n:>3}  {', '.join(jl)}" for ip, n, jl in f2b["top"]]
    return "\n".join(lines) + "\n"


def fail2ban_box(f2b, label, site_ips, gcache, th):
    """Jails + top offenders, identical in every email except the 'hit this site' chips."""
    tdc = (f'padding:7px 12px;border-bottom:1px solid {RULE};font:13px -apple-system,Segoe UI,Arial,'
           f'sans-serif;color:{INK};vertical-align:top')
    num = f'{tdc};font:600 13px ui-monospace,monospace;text-align:right;white-space:nowrap'
    sub = f'font:11px ui-monospace,monospace;color:{FNT}'
    chip = (f'<span style="display:inline-block;font:600 9px/1.5 ui-monospace,monospace;color:#fff;'
            f'background:{A};padding:1px 6px;border-radius:2px;margin-left:5px">hit this site</span>')
    site_tag = lambda j: (f'<div style="{sub}">{esc(JAIL_SITE[j])} only</div>' if j in JAIL_SITE else "")
    jail_rows = "".join(
        f'<tr><td style="{tdc}"><span style="font:600 12px ui-monospace,monospace">{esc(j)}</span>{site_tag(j)}</td>'
        f'<td style="{num};color:{"#b3261e" if c else FNT}">{c}</td>'
        f'<td style="{num};color:{A if b else FNT}">{b}</td><td style="{num};color:{MUT}">{f}</td></tr>'
        for j, c, b, f in f2b["jails"])
    now_b, b24, f24 = f2b["tot"]
    jail_rows += (f'<tr style="background:{BG}"><td style="{tdc};font-weight:700">Total</td>'
                  f'<td style="{num};color:#b3261e">{now_b}</td><td style="{num};color:{A}">{b24}</td>'
                  f'<td style="{num};color:{MUT}">{f24}</td></tr>')
    if f2b["top"]:
        off_rows = ""
        for ip, n, jl in f2b["top"]:
            g = gcache.get(ip, {})
            where = ", ".join(x for x in (g.get("city", ""), g.get("country", "")) if x) or "unplaced"
            off_rows += (f'<tr><td style="{tdc}"><span style="font:600 12px ui-monospace,monospace">{esc(ip)}</span>'
                         f'{chip if ip in site_ips else ""}<div style="{sub}">{esc(where)}</div></td>'
                         f'<td style="{num};color:{A}">{n}</td>'
                         f'<td style="{tdc};font:11px ui-monospace,monospace;color:{MUT}">{esc(", ".join(jl))}</td></tr>')
    else:
        off_rows = (f'<tr><td colspan="3" style="padding:12px;font:13px -apple-system,Segoe UI,Arial,sans-serif;'
                    f'color:{FNT}">No bans recorded in the last 24 hours.</td></tr>')
    hits = sum(1 for ip, _, _ in f2b["top"] if ip in site_ips)
    head = (f'<div style="font:600 11px/1 ui-monospace,monospace;letter-spacing:.09em;text-transform:uppercase;'
            f'color:{FNT};padding-bottom:8px">')
    tbl = (f'<table class="sec" width="100%" cellpadding="0" cellspacing="0" style="background:{SURF};border:1px solid {RULE};'
           f'border-collapse:collapse">')
    return (f'<tr><td style="padding-top:22px">{head}Fail2Ban &middot; last 24 h &middot; jails</div>{tbl}'
            f'<tr style="background:{BG}"><th align="left" style="{th}">Jail</th><th align="right" style="{th}">Banned now</th>'
            f'<th align="right" style="{th}">Bans 24 h</th><th align="right" style="{th}">Failed attempts</th></tr>'
            f'{jail_rows}</table></td></tr>'
            f'<tr><td style="padding-top:16px">{head}Top offenders &middot; {len(f2b["top"])} of {b24} bans'
            f'{f" &middot; {hits} also hit {esc(label)}" if hits else ""}</div>{tbl}'
            f'<tr style="background:{BG}"><th align="left" style="{th}">IP &amp; where</th><th align="right" style="{th}">Bans</th>'
            f'<th align="left" style="{th}">Jails triggered</th></tr>{off_rows}</table>'
            f'<div style="font:11px/1.6 ui-monospace,monospace;color:{FNT};margin-top:6px">'
            f'One fail2ban for the whole box, so this block is the same in every site&#39;s email; '
            f'<i>hit this site</i> marks an offender that also appears in {esc(label)}&#39;s own log today.</div></td></tr>')


# ---------- box status: last backup + git state, shown on every report ----------
RESTIC_LOG = "/var/log/restic-backup.log"
REPO = "/srv/rp-server"
GOOD, WARN, BAD = "#15803d", "#b45309", "#b3261e"


def _run(cmd, timeout=20, env=None):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
        return r.returncode, r.stdout.strip()
    except Exception:
        return 1, ""


def backup_status():
    """(colour, headline, detail) for the last restic run."""
    now = datetime.now()
    start = done = failed = None
    try:
        for ln in open(RESTIC_LOG, errors="replace"):
            ts = ln[:19]
            try:
                t = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                continue
            m = ln[20:].strip()
            if m == "start":
                start, done, failed = t, None, None
            elif m == "done":
                done = t
            elif m.startswith("FAILED"):
                failed = (t, m)
    except FileNotFoundError:
        return BAD, "No backup log", "restic has never run on this box"
    # log times are UTC; show as local
    off = now - datetime.now(timezone.utc).replace(tzinfo=None)
    snap = ""
    env = dict(os.environ)
    try:
        for ln in open("/root/.restic.env"):
            if "=" in ln and not ln.startswith("#"):
                k, v = ln.rstrip("\n").split("=", 1); env[k] = v
        env["RESTIC_PASSWORD_FILE"] = "/root/.restic-password"
        env["RESTIC_CACHE_DIR"] = "/var/cache/restic"
        rc, out = _run(["restic", "snapshots", "--json", "--latest", "1"], 25, env)
        if rc == 0 and out:
            sn = json.loads(out)
            if sn:
                sid = sn[-1]["short_id"]
                rc2, st = _run(["restic", "stats", "--json", "--mode", "raw-data", sid], 40, env)
                size = ""
                if rc2 == 0 and st:
                    b = json.loads(st).get("total_size", 0)
                    size = f", {b / 2**30:.2f} GiB in the repository"
                rc3, cnt = _run(["restic", "snapshots", "--json"], 25, env)
                n = len(json.loads(cnt)) if rc3 == 0 and cnt else 0
                snap = f"snapshot {sid}{size}, {n} kept"
    except Exception:
        pass
    if failed and (not done or failed[0] > done):
        return BAD, f"FAILED {(failed[0] + off):%a %H:%M}", failed[1][:120]
    if done and start and done >= start:
        age = now - (done + off)
        if age > timedelta(hours=26):
            return BAD, f"Last run {(done + off):%a %-d %b %H:%M}", "more than a day ago; " + (snap or "check the log")
        return GOOD, f"OK {(done + off):%H:%M} today" if age < timedelta(hours=24) else f"OK {(done + off):%a %H:%M}", \
            (snap or "completed") + f", took {(done - start).seconds // 60} min"
    if start and not done:
        return WARN, f"Running since {(start + off):%H:%M}", "or the last run was interrupted"
    return BAD, "No completed run found", "check " + RESTIC_LOG


def git_status():
    """(colour, headline, detail) for the code checkout vs live files vs GitHub."""
    if not os.path.isdir(os.path.join(REPO, ".git")):
        return BAD, "No checkout", REPO + " is missing"
    g = ["git", "-C", REPO]
    _run(g + ["fetch", "--quiet"], 20)
    rc, head = _run(g + ["rev-parse", "--short", "HEAD"])
    _, dirty = _run(g + ["status", "--porcelain"])
    _, ahead = _run(g + ["rev-list", "--count", "origin/main..main"])
    _, behind = _run(g + ["rev-list", "--count", "main..origin/main"])
    _, drift = _run(["bash", os.path.join(REPO, "deploy.sh")], 60)
    drift_n = sum(1 for ln in drift.splitlines() if "/" in ln and not ln.startswith(("Nothing", "(dry")))
    dirty_n = len(dirty.splitlines())
    ahead, behind = int(ahead or 0), int(behind or 0)
    probs = []
    def names(lines):  # first few entries so the email says WHICH files, not just how many
        lines = [ln.strip() for ln in lines if ln.strip()]
        return ": " + ", ".join(lines[:5]) + (f" (+{len(lines) - 5} more)" if len(lines) > 5 else "")
    if drift_n:
        probs.append(f"{drift_n} live file{'s' if drift_n != 1 else ''} differ{'s' if drift_n == 1 else ''} from the checkout"
                     + names(ln for ln in drift.splitlines() if "/" in ln and not ln.startswith(("Nothing", "(dry")))
                     + " (run pull-live.sh and commit)")
    if dirty_n:
        probs.append(f"{dirty_n} uncommitted change{'s' if dirty_n != 1 else ''} in the checkout" + names(dirty.splitlines()))
    if ahead:
        probs.append(f"{ahead} commit{'s' if ahead != 1 else ''} not pushed")
    if behind:
        probs.append(f"GitHub is {behind} commit{'s' if behind != 1 else ''} ahead (run git pull, then deploy.sh)")
    if probs:
        return WARN, "Out of sync", "; ".join(probs)
    return GOOD, f"In sync at {head}", "live files match the checkout, checkout matches GitHub"


def mysql_status():
    """(colour, headline, detail) for MySQL and robertpowell.net visit tracking (track.php -> visits.events).
    Added 2026-10-24 after a package postrm stopped mysql and nobody noticed for 22 h."""
    rc, act = _run(["systemctl", "is-active", "mysql"])
    if act != "active":
        _, since = _run(["systemctl", "show", "mysql", "-p", "InactiveEnterTimestamp", "--value"])
        return BAD, f"MySQL {act or 'unknown'}", (f"stopped since {since}; " if since else "") + \
            "fix: install -d -o mysql -g adm -m 2750 /var/log/mysql && systemctl start mysql"
    rc, _ = _run(["mysqladmin", "ping", "--silent"])
    if rc != 0:
        return BAD, "MySQL not answering", "service is active but mysqladmin ping fails; check /var/log/mysql/error.log"
    rc, out = _run(["mysql", "-N", "-e",
                    "SELECT COUNT(*), IFNULL(MAX(timestamp),'') FROM visits.events "
                    "WHERE timestamp >= NOW() - INTERVAL 24 HOUR"])
    if rc != 0 or not out:
        return BAD, "MySQL up, visits query failed", "visits.events unreadable; check grants / table"
    n, newest = out.split("\t") if "\t" in out else (out, "")
    n = int(n)
    # track.php connection failures in the last 24 h (Apache error log, UTC timestamps)
    errs = 0
    try:
        day = datetime.now(timezone.utc) - timedelta(hours=24)
        for ln in open("/var/log/apache2/error.log", errors="replace"):
            if "Database connection failed" not in ln:
                continue
            m = re.match(r"\[\w{3} (\w{3}) +(\d{1,2}) (\d\d:\d\d:\d\d)\.\d+ (\d{4})\]", ln)
            if m:
                try:
                    t = datetime.strptime(" ".join(m.groups()), "%b %d %H:%M:%S %Y").replace(tzinfo=timezone.utc)
                    if t >= day:
                        errs += 1
                except ValueError:
                    pass
    except FileNotFoundError:
        pass
    newest_s = f", newest {newest[11:16]}" if newest else ""
    if errs:
        return WARN, f"Up, {errs} tracking error{'s' if errs != 1 else ''} in 24 h", \
            f"track.php could not connect {errs}x; {n} visits recorded{newest_s}"
    if n == 0:
        return WARN, "Up, nothing recorded in 24 h", "robertpowell.net visits.events gained no rows; tracking may be broken"
    return GOOD, f"Up, {n} visits recorded", f"robertpowell.net track.php -> visits.events, last 24 h{newest_s}"


def geoip_status():
    """(colour, headline, detail) for the nftables country filter (35 allowed countries, ROP-339)."""
    rc, out = _run(["nft", "-j", "list", "table", "inet", "geoip-filter"], 20)
    if rc != 0 or not out:
        return BAD, "GeoIP filter not loaded", "nft table inet geoip-filter is missing; systemctl status geoip-nftables"
    try:
        objs = json.loads(out)["nftables"]
        sets = {o["set"]["name"]: len(o["set"].get("elem", [])) for o in objs if "set" in o}
        total = next((e["counter"]["packets"] for r in objs if "rule" in r for e in r["rule"].get("expr", []) if "counter" in e), None)
    except Exception as e:
        return WARN, "GeoIP filter unreadable", str(e)[:120]
    if sets.get("allowed_v4", 0) < 1000:
        return BAD, f"GeoIP allow-list only {sets.get('allowed_v4', 0)} IPv4 ranges", "a bad weekly build would block real visitors; check /var/log/geoip-nftables-update.log"
    rc, j = _run(["journalctl", "-k", "--since", "24 hours ago", "-o", "cat"], 20)
    sampled = sum(1 for ln in j.splitlines() if "geoip-drop" in ln) if rc == 0 else 0
    built = ""
    try:
        for ln in open("/etc/nftables.d/geoip-allow.nft"):
            if "auto-generated" in ln:
                built = ln.split("auto-generated")[1].split()[0][:10]; break
    except OSError:
        pass
    tot = f"{total:,} dropped since load" if total is not None else "counter unavailable"
    return GOOD, f"Active, {sampled} drops logged in 24 h", f"{tot}; {sets.get('allowed_v4', 0):,} IPv4 / {sets.get('allowed_v6', 0):,} IPv6 ranges, 35 countries, built {built}"


def waf_status():
    """(colour, headline, detail) for ModSecurity + OWASP CRS (ROP-340)."""
    rc, mods = _run(["apache2ctl", "-M"], 20)
    if "security2_module" not in mods:
        return BAD, "ModSecurity not loaded", "a2enmod security2 && systemctl reload apache2"
    mode = "unknown"
    try:
        for ln in open("/etc/modsecurity/modsecurity.conf"):
            if ln.startswith("SecRuleEngine"):
                mode = ln.split()[1]; break
    except OSError:
        pass
    since = datetime.now() - timedelta(hours=24)
    hits, denied, rules = 0, 0, Counter()
    try:
        cur_t, cur_ids, cur_denied = None, set(), False
        for ln in open("/var/log/apache2/modsec_audit.log", errors="replace"):
            if ln.startswith("--") and ln.rstrip().endswith("-A--"):
                cur_t, cur_ids, cur_denied = None, set(), False
            elif cur_t is None and ln.startswith("["):
                try:
                    cur_t = datetime.strptime(ln[1:21], "%d/%b/%Y:%H:%M:%S")
                except ValueError:
                    cur_t = datetime.min
            elif ln.startswith("Message:") or ln.startswith("Apache-Error:"):
                m = re.search(r'\[id "(\d+)"\]', ln)
                if m: cur_ids.add(m.group(1))
                if "Access denied" in ln: cur_denied = True
            elif ln.startswith("--") and ln.rstrip().endswith("-Z--") and cur_t and cur_t >= since:
                hits += 1; denied += cur_denied; rules.update(i for i in cur_ids if not i.startswith(("949", "980", "959")))
    except OSError:
        pass
    top = ", ".join(f"{r} x{n}" for r, n in rules.most_common(3)) or "no rule hits"
    if mode == "DetectionOnly":
        return (WARN if hits > 50 else GOOD), f"Detection only, {hits} alerts in 24 h", f"soak until 3 Nov, then On; top rules: {top}"
    if mode == "On":
        return GOOD, f"Blocking, {denied} denied / {hits} alerts in 24 h", f"OWASP CRS 3.3.8, PL1; top rules: {top}"
    return WARN, f"SecRuleEngine {mode}", "/etc/modsecurity/modsecurity.conf"


def status_html(bk, gt, db, fb, gi, wf):
    def row(lab, c, head, detail):
        return (f'<tr><td width="10" bgcolor="{c}" style="width:10px;background:{c}">&nbsp;</td>'
                f'<td style="padding:9px 12px;border-bottom:1px solid {RULE}">'
                f'<span style="font:600 9px/1 ui-monospace,monospace;letter-spacing:.09em;text-transform:uppercase;'
                f'color:{FNT}">{lab}</span>&nbsp;&nbsp;'
                f'<span style="font:600 13px -apple-system,Segoe UI,Arial,sans-serif;color:{c}">{esc(head)}</span>'
                f'<div style="font:11px/1.5 ui-monospace,monospace;color:{MUT};margin-top:2px">{esc(detail)}</div></td></tr>')
    return (f'<tr><td style="padding-top:16px"><table class="sec" width="100%" cellpadding="0" cellspacing="0" '
            f'style="background:{SURF};border:1px solid {RULE};border-collapse:collapse">'
            f'{row("Backup", *bk)}{row("Code", *gt)}{row("MySQL", *db)}{row("Fail2Ban", *fb)}{row("GeoIP", *gi)}{row("WAF", *wf)}</table></td></tr>')


def status_text(bk, gt, db, fb, gi, wf):
    return (f"Backup:   {bk[1]} ({bk[2]})\nCode:     {gt[1]} ({gt[2]})\nMySQL:    {db[1]} ({db[2]})\n"
            f"Fail2Ban: {fb[1]} ({fb[2]})\nGeoIP:    {gi[1]} ({gi[2]})\nWAF:      {wf[1]} ({wf[2]})\n")


def sender_for(label):
    """Each site's report comes from that site's own domain, shown as the site name."""
    return f"{label} <{FROM_USER}@{label}>"


def send(subject, html_body, text_body, sender):
    msg = MIMEMultipart("alternative")
    msg["Subject"], msg["From"], msg["To"] = subject, sender, TO
    msg["Date"] = email.utils.formatdate(localtime=True)
    msg.attach(MIMEText(text_body or "No traffic.", "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))
    envelope = email.utils.parseaddr(sender)[1] or sender
    p = subprocess.Popen(["/usr/sbin/sendmail", "-t", "-oi", "-f", envelope], stdin=subprocess.PIPE)
    p.communicate(msg.as_bytes())


def main():
    global KNOWN_IPS
    KNOWN_IPS = {**KNOWN_IPS, **learned()}
    gcache, pcc = Geo(), jload(PC_CACHE)
    home = outcode(HOME_OUTCODE, pcc)
    watch = outcode(WATCH_OUTCODE, pcc)
    ring = set()
    if watch:
        key = f"__ring_{WATCH_OUTCODE}"
        if key not in pcc:
            try:
                url = (f"https://api.postcodes.io/outcodes?lat={watch['lat']}"
                       f"&lon={watch['lon']}&limit=12&radius=20000")
                with urllib.request.urlopen(url, timeout=15) as r:
                    pcc[key] = [x["outcode"] for x in (json.load(r).get("result") or [])]
            except Exception:
                pcc[key] = []
        ring = {o.upper() for o in (pcc.get(key) or [])}
    ring.add(WATCH_OUTCODE)

    bans = banned()
    bk, gt, db = backup_status(), git_status(), mysql_status()
    f2b = fail2ban_data()
    fb = fail2ban_status(f2b)
    gi, wf = geoip_status(), waf_status()
    # The report's own geodata (City/ASN/Private Relay files) shares the GeoIP row.
    if gcache.problems:
        gi = (WARN if gi[0] == GOOD else gi[0], gi[1], gi[2] + "; report geodata: " + "; ".join(gcache.problems))
    else:
        gi = (gi[0], gi[1], gi[2] + f"; report geodata {gcache.ages.get('GeoLite2-City.mmdb', '?')} d old")
    # every IP banned in 24 h, for the top-countries table (about 230 a day = 3 batch calls)
    geo(sorted({ip for ip, _ in f2b["ban_ips"]} | {ip for ip, _, _ in f2b["top"]}), gcache)
    status = status_html(bk, gt, db, fb, gi, wf)
    day = datetime.now().strftime("%A %-d %B %Y")
    tag = "[TEST] " if os.environ.get("REPORT_TEST") else ""
    only = os.environ.get("REPORT_SITE", "")
    sent = 0

    for label, logfile, on in SITES:
        if not on or (only and only != label):
            continue
        rows = read(os.path.join(LOGDIR, logfile))
        vis, pages, bots = visitors_for(rows, gcache, pcc, home, KNOWN_IPS, bans)
        guests = [v for v in vis if not v.get("known") and not v.get("banned")]
        if SKIP_EMPTY and not guests and not pages:
            print(f"  {label}: nothing to report, skipped")
            continue
        subject = (f"{tag}{label} — {len(guests)} visitor"
                   f"{'s' if len(guests) != 1 else ''}, {day}")
        line = lambda v: (f"{v['last']:%H:%M}  {v['ip']:<16} "
                          f"{(v['known'] or v['city'] or '?'):<16} "
                          f"{('%.0f km' % v['dist']) if v.get('dist') is not None else '?':>8}  "
                          f"{v['hits']} pages")
        text = "\n".join(line(v) for v in vis if not v.get("banned"))
        if any(v.get("banned") for v in vis):
            text += "\n\nBanned by fail2ban:\n" + "\n".join(line(v) for v in vis if v.get("banned"))
        contacts = contacts_sent(label)
        tracked = tracked_visits(label)
        clicks = outbound_clicks(label, rows)
        text = status_text(bk, gt, db, fb, gi, wf) + f"Contacts sent via the form: {contacts}\n" + (
            f"{OUTBOUND[label][1]}: {clicks[0]} ("
            + ", ".join(f"{k} {v}" for k, v in clicks[1].items()) + ")\n" if clicks is not None else "") + "\n" + text
        text += "\n\n" + fail2ban_text(f2b) + "\n" + countries_text(
            ban_countries(f2b, lambda ip: gcache.get(ip, {}).get("country", "")))
        if tracked is not None:
            text += f"\n\nTracked visits (track.php, 24 h): {len(tracked)}\n" + "\n".join(
                f"{r['when']}  {r['ip']:<16} {(r['city'] or r['country'] or '?'):<16} {r['page']}"
                for r in tracked[:20])
        site_ips = {r["ip"] for r in rows}
        send(subject, render_site(label, vis, pages, bots, day, home, ring, contacts, status, tracked,
                                  f2b, site_ips, gcache, clicks), text, sender_for(label))
        sent += 1
        print(f"  {label}: sent — {len(guests)} visitors, {len(pages)} views, {len(bots)} bot")

    jsave(PC_CACHE, pcc)
    print(f"{sent} email(s) sent")


if __name__ == "__main__":
    main()
```

### /etc/cron.d/site-visitor-report

```
# Standard daily visitor report: one email per site, all from the same template (ROP-320).
# 08:00 (moved from 08:15 on 2026-10-28, the Fail2Ban email it followed is gone). Replaced blog-visitor-report (Sep 2026) and the
# legacy robertpowell.net visitor-report.php at 09:00 (retired 2026-10-28).
SHELL=/bin/bash
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
0 8 * * * root /usr/local/bin/site-visitor-report.py >> /var/log/visitor-report-all.log 2>&1
```

### /usr/local/bin/mailq-check.sh (optional) and /etc/cron.d/mailq-check

```bash
#!/bin/bash
# Alert if the Postfix queue holds anything for more than an hour (plan phase 5). Runs hourly from /etc/cron.d/mailq-check.
n=$(find /var/spool/postfix/deferred /var/spool/postfix/active -type f -mmin +60 2>/dev/null | wc -l)
[ "$n" -gt 0 ] || exit 0
{ echo "Date: $(date -R)"; echo "Subject: [robertpowell.net] $n message(s) stuck in the Postfix queue"; echo "From: server@robertpowell.net"; echo "To: server@robertpowell.net"; echo; mailq; echo; grep -E "postfix/smtp\[.*(defer|bounce|timed out|refused)" /var/log/mail.log | tail -20; } | sendmail -t -i -f server@robertpowell.net
```

```
17 * * * * root /usr/local/bin/mailq-check.sh
```

### /usr/local/sbin/restic-backup.sh (writes the log the Backup row reads)

```bash
#!/bin/bash
# Nightly restic backup of this box to Backblaze B2 (bucket RPServer26, S3 API).
# Credentials: /root/.restic.env   Repository password: /root/.restic-password
# Excludes:    /etc/restic/excludes   Log: /var/log/restic-backup.log
# Retention:   7 daily, 4 weekly, 6 monthly. Prune + integrity check on Sundays.
# Mails "Backup FAILED" on any error, and a short "Backup OK" summary on Sundays.
set -uo pipefail
set -a; . /root/.restic.env; set +a
export RESTIC_PASSWORD_FILE=/root/.restic-password
export RESTIC_CACHE_DIR=/var/cache/restic
LOG=/var/log/restic-backup.log
PRE=/var/backups/restic-pre
MAILTO=mail@robertpowell.com
SENDER=server@robertpowell.net
FROM="robertpowell.net <$SENDER>"
HOST=$(hostname)
DOW=$(date +%u)   # 7 = Sunday

mkdir -p "$PRE" "$RESTIC_CACHE_DIR"
chmod 700 "$PRE" "$RESTIC_CACHE_DIR"

log() { echo "$(date -u +'%F %T') $*" >> "$LOG"; }
mail_out() {  # subject body
    printf 'From: %s\nTo: %s\nSubject: [%s] %s\nDate: %s\n\n%s\n' \
        "$FROM" "$MAILTO" "$HOST" "$1" "$(date -R)" "$2" | sendmail -t -oi -f "$SENDER"
}
fail() {
    log "FAILED: $1"
    mail_out "Backup FAILED: $1" "$1

Last 30 log lines from $LOG:

$(tail -30 "$LOG")"
    exit 1
}

log "start"

# Consistent database copies (the live files are not safe to copy directly).
mysqldump --single-transaction --routines --events visits | gzip -1 > "$PRE/visits.sql.gz" \
    || fail "mysqldump of visits"
sqlite3 /opt/ropo-blog/data/blog.db ".backup '$PRE/blog.db'" \
    || fail "sqlite3 backup of blog.db"

# Cheap inventory that makes a rebuild much easier.
dpkg --get-selections > "$PRE/dpkg-selections.txt"
crontab -l > "$PRE/root-crontab.txt" 2>/dev/null || true
ufw status numbered > "$PRE/ufw-status.txt" 2>/dev/null || true
systemctl list-unit-files --state=enabled --no-legend > "$PRE/enabled-units.txt" 2>/dev/null || true

restic backup --quiet --tag nightly --exclude-file=/etc/restic/excludes \
    /etc /root /home /var/www /opt/ropo-blog /var/spool/cron \
    /usr/local/bin /usr/local/sbin /mnt/ropo_volume/robertpowell-migration "$PRE" \
    >> "$LOG" 2>&1
rc=$?
# 3 = snapshot made but some files could not be read (warnings). Anything else is a failure.
if [ $rc -ne 0 ] && [ $rc -ne 3 ]; then fail "restic backup exited $rc"; fi
[ $rc -eq 3 ] && log "warning: some files were unreadable (exit 3), snapshot still made"

if [ "$DOW" -eq 7 ]; then
    restic forget --quiet --keep-daily 7 --keep-weekly 4 --keep-monthly 6 --prune >> "$LOG" 2>&1 \
        || fail "restic forget/prune"
    restic check --quiet --read-data-subset=5% >> "$LOG" 2>&1 \
        || fail "restic check"
    SUMMARY=$(restic snapshots --compact 2>/dev/null | tail -n +1)
    STATS=$(restic stats --mode raw-data 2>/dev/null | grep -E 'Snapshots|Total Size')
    log "weekly prune + check OK"
    mail_out "Backup OK: weekly check passed" "Nightly restic backups to Backblaze B2 (RPServer26) are healthy.

$STATS

Snapshots kept:
$SUMMARY

Log: $LOG on $HOST"
else
    restic forget --quiet --keep-daily 7 --keep-weekly 4 --keep-monthly 6 >> "$LOG" 2>&1 \
        || fail "restic forget"
fi

log "done"
```

### Postfix settings the sender rule relies on (main.cf extract)

```
inet_interfaces = loopback-only
inet_protocols = ipv4
message_size_limit = 26214400
milter_default_action = accept
milter_protocol = 6
myhostname = robertpowell.net
myorigin = /etc/mailname
non_smtpd_milters = $smtpd_milters
sender_canonical_maps = hash:/etc/postfix/sender_canonical
smtp_address_preference = ipv4
smtp_tls_security_level = may
smtpd_milters = unix:opendkim/opendkim.sock
smtpd_sender_restrictions = check_sender_access hash:/etc/postfix/sender_domains, reject
```

### OpenDKIM signing table (one line per sending domain; all seven keys published in DNS)

```
*@highlyconfidential.co.uk   box2026._domainkey.highlyconfidential.co.uk
*@robertpowell.net           box2026._domainkey.robertpowell.net
*@robertpowell.com           box2026._domainkey.robertpowell.com
*@rpowell.co.uk              box2026._domainkey.rpowell.co.uk
*@ultrasecret.net            box2026._domainkey.ultrasecret.net
*@robertpowell.org           box2026._domainkey.robertpowell.org
*@ittybit.co.uk              box2026._domainkey.ittybit.co.uk
```
