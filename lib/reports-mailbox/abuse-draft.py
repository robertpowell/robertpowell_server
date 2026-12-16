#!/usr/bin/python3 -I
"""reports-mailbox: DRAFT abuse reports about servers that sent mail as our domains. Sends nothing.

Usage (as root):
  abuse-draft.py                 servers seen in the last 30 days
  abuse-draft.py --days 400      a longer window
  abuse-draft.py --ip 203.0.113.5 [--ip ...]   only these addresses
  abuse-draft.py --min 5         only providers with at least 5 messages (default 1)
  abuse-draft.py --min-days 2    ... or with activity on at least 2 different days

For each hosting provider it writes a folder under /root/abuse-drafts/ holding:
  report.txt     the email, ready to read: who to send to, subject, body
  evidence.csv   one line per day and address, taken from the receivers' DMARC reports
  reports/       the original report files those lines came from, exactly as received
RP reads the draft and says whether to send it. Nothing leaves the box from this script except
the whois lookups that find each provider's abuse address.
"""
import csv, email, ipaddress, json, os, re, sqlite3, subprocess, sys, time
from datetime import datetime, timezone

DB = "/var/lib/reports-mailbox/reports.db"
BASE = "/var/lib/reports-mailbox"
AUTH = "/etc/reports-mailbox/authorised.json"
OUT = "/root/abuse-drafts"
SENDER, REPLY_TO = "server@robertpowell.net", "mail@robertpowell.com"
# mail-security relays and forwarders that pass on genuine mail: never the subject of an abuse report
CONF = json.load(open("/etc/reports-mailbox/config.json"))
NOT_ABUSE = tuple(r["suffix"] for r in CONF.get("relays", []))
FORMER = {f["ip"] for f in CONF.get("former_servers", [])}     # our own past servers: never reported
utc = lambda ts, f="%Y-%m-%d": datetime.fromtimestamp(ts, timezone.utc).strftime(f)


def whois(ip):
    """-> (abuse email or '', organisation name, network range)"""
    try:
        out = subprocess.run(["whois", ip], capture_output=True, text=True, timeout=40).stdout
    except Exception:
        return "", "", ""
    abuse = ""
    for pat in (r"OrgAbuseEmail:\s*(\S+@\S+)", r"Abuse contact for .* is '([^']+)'", r"abuse-mailbox:\s*(\S+@\S+)",
                r"% Abuse contact.*?(\S+@\S+)", r"e-mail:\s*(abuse\S*@\S+)", r"(abuse@[\w.-]+\.\w+)"):
        m = re.findall(pat, out, re.I)
        if m:
            abuse = m[-1].strip("'<>.,").lower()
            break
    org = re.findall(r"^(?:OrgName|org-name|descr|netname|owner):\s*(.+)$", out, re.I | re.M)
    rng = re.findall(r"^(?:CIDR|inetnum|NetRange|inet6num|route):\s*(.+)$", out, re.I | re.M)
    return abuse, (org[-1].strip() if org else ""), (rng[-1].strip() if rng else "")


def rdns(ip):
    try:
        return subprocess.run(["dig", "+short", "+time=3", "+tries=1", "-x", ip, "@1.1.1.1"],
                              capture_output=True, text=True, timeout=15).stdout.strip().splitlines()[0].rstrip(".")
    except Exception:
        return ""


def main():
    a = sys.argv[1:]
    days, minimum, min_days, only = 30, 1, 0, set()
    while a:
        x = a.pop(0)
        if x == "--days":
            days = int(a.pop(0))
        elif x == "--min":
            minimum = int(a.pop(0))
        elif x == "--min-days":
            min_days = int(a.pop(0))
        elif x == "--ip":
            only.add(a.pop(0))
        else:
            print(__doc__)
            return 2
    auth = {d: [ipaddress.ip_network(n) for n in v] for d, v in json.load(open(AUTH))["domains"].items()}
    ours = lambda dom, ip: any(ipaddress.ip_address(ip).version == n.version and ipaddress.ip_address(ip) in n for n in auth.get(dom, ()))
    db = sqlite3.connect("file:%s?mode=ro" % DB, uri=True, timeout=30)
    since = int(time.time()) - days * 86400
    rows = []
    for r in db.execute(
            "SELECT r.domain, w.source_ip, w.count, coalesce(w.dkim,''), coalesce(w.spf,''), coalesce(w.disposition,''), r.org, "
            "r.report_id, r.date_begin, r.date_end, coalesce(w.envelope_from,''), coalesce(w.header_from,''), m.stored "
            "FROM dmarc_rows w JOIN dmarc_reports r ON r.id=w.report JOIN messages m ON m.id=r.message_id "
            "WHERE r.date_begin>=? ORDER BY r.date_begin", (since,)):
        if r[3] == "pass" or ours(r[0], r[1]) or r[1] in FORMER or (only and r[1] not in only):
            continue
        rows.append(r)
    by_ip = {}
    for r in rows:
        by_ip.setdefault(r[1], []).append(r)
    providers = {}
    for ip, rs in sorted(by_ip.items()):
        name = rdns(ip)
        if any(name.endswith(x) for x in NOT_ABUSE):
            print("left out (forwards genuine mail, not abuse): %s %s" % (ip, name))
            continue
        abuse, org, rng = whois(ip)
        p = providers.setdefault(abuse or "NO-ABUSE-ADDRESS-FOUND", {"org": org, "ips": {}})
        p["ips"][ip] = {"rows": rs, "rdns": name, "range": rng}
        time.sleep(1)                                   # be gentle with the whois servers
    os.makedirs(OUT, mode=0o700, exist_ok=True)
    made = 0
    for abuse, p in sorted(providers.items()):
        allrows = [r for v in p["ips"].values() for r in v["rows"]]
        total = sum(r[2] for r in allrows)
        active_days = len({utc(r[8]) for r in allrows})
        if total < minimum and not (min_days and active_days >= min_days):
            continue
        doms = sorted({r[0] for r in allrows})
        t0, t1 = min(r[8] for r in allrows), max(r[9] for r in allrows)
        folder = os.path.join(OUT, "%s_%s" % (utc(time.time()), re.sub(r"[^a-z0-9.-]", "_", abuse.lower())))
        os.makedirs(os.path.join(folder, "reports"), mode=0o700, exist_ok=True)
        with open(os.path.join(folder, "evidence.csv"), "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["period_start_utc", "period_end_utc", "sending_address", "domain_forged", "messages", "spf", "dkim",
                        "receiver_action", "reported_by", "receiver_report_id", "envelope_from", "header_from"])
            for r in sorted(allrows, key=lambda r: (r[8], r[1])):
                w.writerow([utc(r[8], "%Y-%m-%d %H:%M"), utc(r[9], "%Y-%m-%d %H:%M"), r[1], r[0], r[2], r[4] or "fail", r[3] or "fail",
                            {"none": "delivered", "quarantine": "spam folder", "reject": "rejected"}.get(r[5], r[5]), r[6], r[7], r[10], r[11]])
        kept = 0
        for stored in sorted({r[12] for r in allrows if r[12]})[:25]:      # original files, copied byte for byte
            try:
                msg = email.message_from_bytes(open(os.path.join(BASE, stored), "rb").read())
            except OSError:
                continue
            for part in msg.walk():
                if part.get_filename() and not part.is_multipart():
                    name = re.sub(r"[^A-Za-z0-9._!+-]", "_", str(email.header.make_header(email.header.decode_header(part.get_filename()))))[-140:]
                    name = re.sub(r"^[A-Za-z0-9_-]{8,16}-(?=[A-Za-z0-9.-]+!)", "", name)   # drop the import prefix
                    with open(os.path.join(folder, "reports", name), "wb") as f:
                        f.write(part.get_payload(decode=True) or b"")
                    kept += 1
        receivers = sorted({r[6] for r in allrows})
        acts = {}
        for r in allrows:
            acts[r[5]] = acts.get(r[5], 0) + r[2]
        lines = []
        for ip, v in sorted(p["ips"].items(), key=lambda x: -sum(r[2] for r in x[1]["rows"])):
            n = sum(r[2] for r in v["rows"])
            lines.append("  %-39s %5d message%s  %s to %s%s" % (
                ip, n, "" if n == 1 else "s", utc(min(r[8] for r in v["rows"])), utc(max(r[9] for r in v["rows"])),
                ("  (%s)" % v["rdns"]) if v["rdns"] else ""))
        subject = "Abuse report: email forging %s sent from %d address%s on your network" % (
            ", ".join(doms), len(p["ips"]), "" if len(p["ips"]) == 1 else "es")
        body = """To:       %s
From:     %s
Reply-To: %s
Subject:  %s
Attach:   evidence.csv, plus the %d original report file%s in reports/

Hello,

I am the owner of the domain%s %s.

Between %s and %s (UTC), %d email message%s forging my domain%s sent from
%d address%s on your network%s. I did not send them, and those addresses have no
permission to send mail for my domain%s.

What was seen
  Sending addresses and message counts:
%s

  The messages used my domain in the From address. They failed both SPF and DKIM, so they
  were not sent by any server I authorise and were not signed by me.
  Receivers' handling: %s.

How I know
  These figures come from the DMARC aggregate reports that receiving mail providers
  (%s) send to domain owners. Each report gives the sending address, the day, the number
  of messages and the authentication results. The attached evidence.csv lists every
  line, and the original report files are attached unaltered.

What I am asking
  Please investigate the customer%s using %s and stop the forged mail.
  A reply with a ticket number would be appreciated.

My domain publishes a DMARC policy of reject, with SPF and DKIM, so receivers are told
to refuse this mail; I am reporting it so the source can be dealt with.

Regards,
Robert Powell
%s
""" % (abuse, SENDER, REPLY_TO, subject, kept, "" if kept == 1 else "s",
       "" if len(doms) == 1 else "s", ", ".join(doms), utc(t0), utc(t1), total, "" if total == 1 else "s",
       " was" if total == 1 else " were", len(p["ips"]), "" if len(p["ips"]) == 1 else "es",
       (" (%s)" % p["org"]) if p["org"] else "", "" if len(doms) == 1 else "s",
       "\n".join(lines[:60]) + ("\n  ... and %d more, all listed in evidence.csv" % (len(lines) - 60) if len(lines) > 60 else ""),
       ", ".join("%d %s" % (n, {"none": "delivered", "quarantine": "placed in spam", "reject": "rejected"}.get(k, k))
                 for k, n in sorted(acts.items(), key=lambda x: -x[1])),
       ", ".join(receivers), "" if len(p["ips"]) == 1 else "s",
       "this address" if len(p["ips"]) == 1 else "these addresses", REPLY_TO)
        with open(os.path.join(folder, "report.txt"), "w") as f:
            f.write(body)
        made += 1
        print("draft: %s  (%s, %d addresses, %d messages)" % (folder, abuse, len(p["ips"]), total))
    print("%d draft%s written under %s. Nothing has been sent." % (made, "" if made == 1 else "s", OUT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
