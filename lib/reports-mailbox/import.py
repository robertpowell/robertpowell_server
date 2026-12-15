#!/usr/bin/python3 -I
"""reports-mailbox bulk import: feed saved report files through the normal sandboxed parser.

Usage (as root):  import.py FOLDER            import every file under FOLDER
                  import.py --count FOLDER    only say what would be imported

Takes saved emails (.eml) and bare report attachments (.zip .gz .xml .json). Each file goes into
the same spool as incoming mail, marked "import", and is then parsed exactly like a received
report: same size limits, same safe unpacking, same check that the report is about one of our
domains. A report already on record is recognised as a duplicate, so importing twice is harmless.
Nothing is deleted from FOLDER.
"""
import os, subprocess, sys, time
from email.message import EmailMessage

INTAKE = "/usr/local/lib/reports-mailbox/intake.py"
SPOOL_NEW = "/var/lib/reports-mailbox/spool/new"
RCPT = "dmarc@reports.robertpowell.co"     # the parser reads each report by its content, DMARC or TLS
TAKE = (".eml", ".zip", ".gz", ".xml", ".json")
MAX = 15 * 1024 * 1024


def wrap(path, data):
    m = EmailMessage()
    m["From"] = "import@reports.robertpowell.co"
    m["To"] = RCPT
    m["Subject"] = "Imported file: " + os.path.basename(path)[:150]
    m.set_content("Imported from a saved report file.")
    m.add_attachment(data, maintype="application", subtype="octet-stream", filename=os.path.basename(path)[:200])
    return m.as_bytes()


def main():
    args = [a for a in sys.argv[1:] if a != "--count"]
    count_only = "--count" in sys.argv[1:]
    if len(args) != 1 or not os.path.isdir(args[0]):
        print(__doc__)
        return 2
    files = sorted(os.path.join(d, f) for d, _, fs in os.walk(args[0]) for f in fs if f.lower().endswith(TAKE))
    print("%d files to import under %s" % (len(files), args[0]))
    if count_only:
        return 0
    done = skipped = 0
    for n, path in enumerate(files, 1):
        size = os.path.getsize(path)
        if size == 0 or size > MAX:
            skipped += 1
            print("skipped (empty or over 15 MB): " + path)
            continue
        with open(path, "rb") as f:
            data = f.read()
        body = data if path.lower().endswith(".eml") else wrap(path, data)
        while len(os.listdir(SPOOL_NEW)) > 400:       # let the parser keep up
            time.sleep(2)
        r = subprocess.run(["runuser", "-u", "reportsmail", "--", INTAKE, "IMP%06d" % n, "import",
                            "import@reports.robertpowell.co", RCPT], input=body)
        if r.returncode:
            skipped += 1
            print("not taken (exit %d): %s" % (r.returncode, path))
        else:
            done += 1
        if n % 200 == 0:
            print("  %d of %d" % (n, len(files)))
    print("handed to the parser: %d, skipped: %d. Results appear on the dashboard within a minute or two." % (done, skipped))
    return 0


if __name__ == "__main__":
    sys.exit(main())
