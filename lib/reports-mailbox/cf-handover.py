#!/usr/bin/python3 -I
"""One-off (RP, 16 Dec 2026): "remove my email once you receive the emails from cloudflare - you can
email me with the fact that this has been done."

Run by cron every 10 minutes until it has done its job, then it deletes its own cron entry.
Waits for a certificate notice that came STRAIGHT from Cloudflare (signed by Cloudflare, sent to the
certs address, read correctly). Then, on every zone, leaves only the certs address on Cloudflare's
certificate monitoring, reads each setting back, and emails RP the result.
  cf-handover.py --check   say what it would do; change nothing
"""
import json, os, re, sqlite3, subprocess, sys, time, urllib.error, urllib.request

CRON = "/etc/cron.d/reports-mailbox-cf-handover"
CONF = json.load(open("/etc/reports-mailbox/config.json"))
OURS = next(k for k, v in CONF["addresses"].items() if v == "certs") + "@" + CONF["domain"]
TOKEN = re.search(r"dns_cloudflare_api_token\s*=\s*(\S+)", open("/root/.cloudflare-allzones.ini").read()).group(1)


def api(path, method="GET", body=None):
    rq = urllib.request.Request("https://api.cloudflare.com/client/v4" + path, method=method,
                                data=json.dumps(body).encode() if body is not None else None,
                                headers={"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"})
    try:
        return json.load(urllib.request.urlopen(rq, timeout=30))
    except urllib.error.HTTPError as e:
        return {"success": False, "error": "HTTP %d" % e.code}


def main():
    check = "--check" in sys.argv[1:]
    db = sqlite3.connect("file:/var/lib/reports-mailbox/reports.db?mode=ro", uri=True, timeout=30)
    direct = db.execute(
        "SELECT count(*), min(received), count(DISTINCT c.zone) FROM messages m JOIN cert_alerts c ON c.message_id=m.id "
        "WHERE m.kind='certs' AND m.disposition='accepted' AND m.sender_name='Cloudflare' AND m.rcpt=?", (OURS,)).fetchone()
    refused = db.execute("SELECT count(*) FROM messages WHERE from_domain LIKE '%cloudflare.com' AND disposition!='accepted'").fetchone()[0]
    db.close()
    print(time.strftime("%Y-%m-%d %H:%M:%SZ", time.gmtime()),
          "direct notices from Cloudflare: %d, Cloudflare mail not accepted: %d" % (direct[0], refused))
    if not direct[0]:
        return 0
    zones = api("/zones?per_page=100")["result"]
    done, failed, mine = [], [], set()
    for z in zones:
        cur = api("/zones/%s/ct/alerting" % z["id"]).get("result") or {}
        others = [a for a in cur.get("emails", []) if a != OURS]
        mine.update(others)
        if check:
            print("  would leave only the certs address on", z["name"], "(removing %d)" % len(others))
            continue
        r = api("/zones/%s/ct/alerting" % z["id"], "PATCH", {"enabled": True, "emails": [OURS]})
        back = api("/zones/%s/ct/alerting" % z["id"]).get("result") or {}
        (done if r.get("success") and back.get("emails") == [OURS] and back.get("enabled") else failed).append(z["name"])
    if check:
        return 0
    to = sorted(mine)[0] if mine else None
    body = ("Cloudflare's certificate notices are now arriving at the reports mailbox directly, so your address has been\n"
            "taken off certificate monitoring.\n\n"
            "First direct notice received: %s UTC\n"
            "Zones changed and confirmed: %d of %d\n%s\n"
            "Notices now go only to the reports mailbox. Each one is checked as it arrives, and you get a push alert only if a\n"
            "certificate is not one of ours or the notices stop. The Certificates page shows them all:\n"
            "https://reports.robertpowell.co/certificates.html\n"
            % (time.strftime("%d %b %Y %H:%M", time.gmtime(direct[1])), len(done), len(zones),
               ("NOT changed (still sending to you as well): " + ", ".join(failed) + "\n") if failed else ""))
    print("  changed %d, failed %d" % (len(done), len(failed)))
    if to:
        msg = ("From: robertpowell.net server <server@robertpowell.net>\nTo: %s\n"
               "Subject: Cloudflare certificate notices now go to the reports mailbox\n"
               "Content-Type: text/plain; charset=utf-8\n\n%s" % (to, body))
        subprocess.run(["/usr/sbin/sendmail", "-f", "server@robertpowell.net", to], input=msg.encode(), check=True, timeout=60)
        print("  email sent")
    if not failed and os.path.exists(CRON):
        os.unlink(CRON)
        print("  finished; cron entry removed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
