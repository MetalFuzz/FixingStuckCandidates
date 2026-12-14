#!/usr/bin/env python3
"""
stuck_candidates.py  (v3)
-------------------------
Finds candidates who are "stuck" in the hiring process and saves ONE CSV PER
HIRING MANAGER, a ranked priority list, and a data-check report.

A candidate is flagged if ANY of these are true:
  1. Assessment completed, but nobody has called them yet.
  2. Invited to interview, but never booked a time.
  3. Sitting in the same non-final status for more than 7 days.

Usage:
    python stuck_candidates.py candidates.csv
    python stuck_candidates.py candidates.csv --as-of 2026-12-13
    python stuck_candidates.py candidates.csv -o "C:/Users/me/Desktop"

Expected columns (matched by header NAME, so order doesn't matter):
    name, email, job_title, hiring_manager, status, status_date, assessment_score

WHERE THE FILES GO
Each run creates a new dated folder right NEXT TO YOUR INPUT FILE (or inside
the folder you give with -o), and opens it when finished:

    Stuck Candidates - 2026-12-13/
        00 START HERE - Priority List (All Managers) 2026-12-13.csv
        01 Data Check - Problems In Your File 2026-12-13.csv     (only if problems)
        Hiring Manager Files/
            Dana Cole - Stuck Candidates 2026-12-13.csv
            Mark Hill - Stuck Candidates 2026-12-13.csv
            ...

A run never overwrites an earlier one: running twice on the same day makes
"Stuck Candidates - 2026-12-13 (2)". Use --no-open to stop the folder from
opening automatically.

Only the Python standard library is needed.
"""

import argparse
import csv
import io
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

# ==========================================================================
# CONFIGURATION - edit these to match your company's wording
# ==========================================================================

# Process is over for these. Never flagged.
FINAL_STATUSES = {"hired", "rejected", "withdrawn", "declined", "offer accepted"}

# "Finished the assessment, waiting for a call."
ASSESSMENT_DONE_STATUSES = {"assessment completed", "assessment complete", "assessment done"}

# "Invited to interview, no time booked yet."
INTERVIEW_INVITED_STATUSES = {"interview invited", "invited to interview", "interview invite sent"}

# Every status your system normally uses. A status NOT in this list (or in the
# two sets above / FINAL_STATUSES) is reported in the data check, because the
# tool can't tell where it sits in the process.
OTHER_KNOWN_STATUSES = {
    "applied", "under review", "assessment sent", "phone screen",
    "interview scheduled", "interviewed", "reference check", "offer extended",
}

# Accepted header spellings (first one is the preferred name).
COLUMN_ALIASES = {
    "name": ["name", "candidate", "candidate_name", "full_name"],
    "email": ["email", "email_address", "candidate_email"],
    "job_title": ["job_title", "job", "position", "role", "title"],
    "hiring_manager": ["hiring_manager", "manager", "hm"],
    "status": ["status", "stage", "current_status"],
    "status_date": ["status_date", "date", "status_changed", "last_updated", "status_updated"],
    "assessment_score": ["assessment_score", "score", "assessment"],
}
LABELS = {
    "name": "Name", "email": "Email", "job_title": "Job Title",
    "hiring_manager": "Hiring Manager", "status": "Status",
    "status_date": "Status Date", "assessment_score": "Assessment Score",
}

# (strptime format, friendly label). Slash dates are read as MONTH/DAY/YEAR.
DATE_FORMATS = [
    ("%Y-%m-%d", "YYYY-MM-DD"),
    ("%Y-%m-%d %H:%M:%S", "YYYY-MM-DD HH:MM:SS"),
    ("%Y-%m-%dT%H:%M:%S", "YYYY-MM-DDTHH:MM:SS"),
    ("%m/%d/%Y", "MM/DD/YYYY"),
    ("%m/%d/%y", "MM/DD/YY"),
    ("%Y/%m/%d", "YYYY/MM/DD"),
    ("%d-%b-%Y", "DD-Mon-YYYY"),
    ("%b %d, %Y", "Mon DD, YYYY"),
]

LARGE_FILE_ROWS = 20_000
LARGE_FILE_MB = 20

MANAGER_FOLDER = "Hiring Manager Files"


def priority_filename(stamp):
    return f"00 START HERE - Priority List (All Managers) {stamp}.csv"


def data_check_filename(stamp):
    return f"01 Data Check - Problems In Your File {stamp}.csv"


def manager_filename(manager, stamp):
    return f"{safe_filename(manager)} - Stuck Candidates {stamp}.csv"


MANAGER_COLUMNS = [
    "#", "Candidate", "Email", "Job Title", "Priority", "Days Stuck",
    "Why Stuck", "Suggested Next Action", "Current Status", "Status Date",
    "Assessment Score", "Also Applied For",
]
PRIORITY_COLUMNS = [
    "Rank", "Priority", "Candidate", "Job Title", "Hiring Manager",
    "Days Stuck", "Why Stuck", "Suggested Next Action",
]

# ==========================================================================
# DATA-CHECK COLLECTOR
# ==========================================================================

SEVERITY_ORDER = ["SKIPPED", "FIX IN SOURCE FILE", "HEADS UP"]
SEVERITY_HELP = {
    "SKIPPED": "these rows could not be checked at all",
    "FIX IN SOURCE FILE": "checked, but the data is wrong or incomplete",
    "HEADS UP": "worth knowing, no action strictly required",
}


class Issues:
    def __init__(self):
        self.items = []  # (severity, category, line, candidate, detail)

    def add(self, severity, category, line, candidate, detail):
        self.items.append((severity, category, "" if line is None else str(line), candidate or "", detail))

    def __len__(self):
        return len(self.items)

    def write_csv(self, path):
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["Severity", "Category", "Line In File", "Candidate", "Detail"])
            w.writerows(self.items)

    def print_report(self, per_category_limit=6):
        if not self.items:
            print("\nDATA CHECK: no problems found in the input file.")
            return
        counts = Counter(i[0] for i in self.items)
        print("\n" + "=" * 70)
        print("DATA CHECK - " + ", ".join(f"{counts[s]} {s.lower()}" for s in SEVERITY_ORDER if counts[s]))
        print("=" * 70)
        for sev in SEVERITY_ORDER:
            in_sev = [i for i in self.items if i[0] == sev]
            if not in_sev:
                continue
            print(f"\n[{sev}] {SEVERITY_HELP[sev]}")
            cats = defaultdict(list)
            for i in in_sev:
                cats[i[1]].append(i)
            for cat, rows in cats.items():
                print(f"  - {cat} ({len(rows)})")
                for _, _, line, cand, detail in rows[:per_category_limit]:
                    where = f"line {line}" if line else "whole file"
                    who = f" {cand}:" if cand else ""
                    print(f"      {where}:{who} {detail}")
                if len(rows) > per_category_limit:
                    print(f"      ...and {len(rows) - per_category_limit} more (full list in the _data_check file)")


# ==========================================================================
# SMALL HELPERS
# ==========================================================================

def norm_header(h):
    return re.sub(r"[\s\-]+", "_", (h or "").strip().lower())


def norm_status(v):
    return re.sub(r"[\s_\-]+", " ", (v or "").strip().lower())


def parse_date(text):
    """Return (date, format_label) or (None, None)."""
    text = (text or "").strip()
    for fmt, label in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date(), label
        except ValueError:
            continue
    return None, None


def safe_filename(text):
    """Readable file name: keeps spaces, drops characters operating systems reject."""
    cleaned = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "", text or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")[:80]
    return cleaned or "Unassigned"


def unique_folder(path):
    """Create the folder; if it exists, add (2), (3)... so nothing is overwritten."""
    candidate, n = path, 2
    while candidate.exists():
        candidate = path.with_name(f"{path.name} ({n})")
        n += 1
    try:
        candidate.mkdir(parents=True)
    except OSError as e:
        fail(f"Could not create the output folder '{candidate}': {e}\n"
             f"  Pick another location with -o")
    return candidate


def open_folder(path):
    """Show the finished folder in Explorer / Finder. Never fails the run."""
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(path))  # noqa
        elif sys.platform == "darwin":
            subprocess.run(["open", str(path)], check=False)
        else:
            subprocess.run(["xdg-open", str(path)], check=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def fail(msg):
    print(f"\nSTOPPED: {msg}", file=sys.stderr)
    sys.exit(1)


def clean(v):
    return v.strip() if isinstance(v, str) else ""


# ==========================================================================
# RULES
# ==========================================================================

@dataclass
class Settings:
    as_of: date
    stale_days: int = 7
    call_grace: int = 2
    booking_grace: int = 3


def evaluate(status_key, days, s):
    """Return [(why_stuck, next_action), ...] for one candidate."""
    out = []
    if status_key in ASSESSMENT_DONE_STATUSES and days >= s.call_grace:
        out.append((f"Finished assessment {days} days ago, no call yet",
                    "Review the score, then call the candidate or reject them."))
    if status_key in INTERVIEW_INVITED_STATUSES and days >= s.booking_grace:
        out.append((f"Invited to interview {days} days ago, never booked a time",
                    "Send a reminder with scheduling options, or call to book."))
    if days > s.stale_days:
        out.append((f"In '{status_key.title()}' for {days} days (limit is {s.stale_days})",
                    "Move to the next step or close the candidate out."))
    return out


def priority_for(days, stale_days):
    if days >= stale_days * 2:
        return "High"
    if days > stale_days:
        return "Medium"
    return "Low"


# ==========================================================================
# READING + CHECKING THE FILE
# ==========================================================================

def map_columns(fieldnames):
    """Match CSV headers to our canonical columns, by name."""
    norm, dups = {}, []
    for f in fieldnames:
        k = norm_header(f)
        if k in norm:
            dups.append(f)
        else:
            norm[k] = f
    mapping, used = {}, set()
    for canon, aliases in COLUMN_ALIASES.items():
        for a in aliases:
            if a in norm and norm[a] not in used:
                mapping[canon] = norm[a]
                used.add(norm[a])
                break
    missing = [c for c in COLUMN_ALIASES if c not in mapping]
    extras = [f for f in fieldnames if f not in used and f.strip()]
    return mapping, missing, extras, dups


def load_records(path, issues):
    """Read the CSV and return a list of clean candidate records (dicts)."""
    path = Path(path)
    if not path.exists():
        fail(f"File not found: {path}")

    size_mb = os.path.getsize(path) / (1024 * 1024)
    raw = path.read_bytes()
    if not raw.strip():
        fail("The file is empty. Re-export it from your tracking system and try again.")

    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
        issues.add("HEADS UP", "Unusual text encoding", None, "",
                   "File is not UTF-8, so it was read as Windows-1252. Check that accented names look right.")

    reader = csv.DictReader(io.StringIO(text, newline=""))
    try:
        fieldnames = reader.fieldnames
    except csv.Error as e:
        fail(f"Could not read the header row: {e}")
    if not fieldnames:
        fail("The file has no header row.")

    mapping, missing, extras, dups = map_columns(fieldnames)
    if missing:
        names = ", ".join(LABELS[m] for m in missing)
        fail(f"The file is missing required column(s): {names}\n"
             f"  Columns found: {', '.join(fieldnames)}\n"
             f"  Rename the headers (or add them to COLUMN_ALIASES in the script) and run again.")

    # --- structure checks ---------------------------------------------------
    positions = [fieldnames.index(mapping[c]) for c in COLUMN_ALIASES]
    if positions != sorted(positions):
        issues.add("HEADS UP", "Columns in a different order than expected", None, "",
                   "Matched by header name instead, so results are not affected.")
    for e in extras:
        issues.add("HEADS UP", "Extra column the tool doesn't know", None, "",
                   f"'{e}' was ignored.")
    for d in dups:
        issues.add("FIX IN SOURCE FILE", "Repeated column header", None, "",
                   f"Header '{d}' appears more than once; only the last column's values are used.")
    if size_mb > LARGE_FILE_MB:
        issues.add("HEADS UP", "Very large file", None, "",
                   f"File is {size_mb:.0f} MB. Make sure this is the candidate export and not a full system dump.")

    # --- row-by-row ---------------------------------------------------------
    records, date_formats = [], Counter()
    row_count = 0
    try:
        for row in reader:
            line = reader.line_num
            vals = [v for k, v in row.items() if k is not None]
            if not any(clean(v) for v in vals) and None not in row:
                continue  # blank line
            row_count += 1
            get = lambda key: clean(row.get(mapping[key]))

            name = get("name")
            if None in row:
                issues.add("FIX IN SOURCE FILE", "Row has more values than headers", line, name,
                           "Extra values were ignored. A comma inside a field may need quotes.")

            status, status_date = get("status"), get("status_date")
            status_key = norm_status(status)

            # missing fields
            miss = [LABELS[k] for k in ("name", "email", "job_title", "hiring_manager", "status", "status_date")
                    if not get(k)]
            if status_key in ASSESSMENT_DONE_STATUSES and not get("assessment_score"):
                miss.append("Assessment Score")
            can_check = bool(status and status_date)
            if miss:
                note = "" if can_check else " (row skipped)"
                if "Hiring Manager" in miss and can_check:
                    note = " (listed under 'Unassigned')"
                issues.add("SKIPPED" if not can_check else "FIX IN SOURCE FILE",
                           "Missing fields", line, name, "blank: " + ", ".join(miss) + note)
            if not can_check:
                continue

            # score sanity
            score = get("assessment_score")
            if score:
                try:
                    float(score)
                except ValueError:
                    issues.add("HEADS UP", "Assessment score is not a number", line, name, f"'{score}'")

            # date
            d, fmt = parse_date(status_date)
            if d is None:
                issues.add("SKIPPED", "Unreadable status date", line, name,
                           f"'{status_date}' (row skipped). Use a format like 2026-12-13.")
                continue
            date_formats[fmt] += 1

            records.append({
                "line": line, "name": name, "email": get("email"), "job": get("job_title"),
                "manager": get("hiring_manager") or "Unassigned", "status": status,
                "status_key": status_key, "date": d, "fmt": fmt, "raw_date": status_date, "score": score,
            })
    except csv.Error as e:
        fail(f"The file could not be read near line {reader.line_num}: {e}")

    if row_count == 0:
        fail("The file has a header row but no candidates in it.")
    if row_count > LARGE_FILE_ROWS:
        issues.add("HEADS UP", "Very large file", None, "",
                   f"{row_count:,} rows. Make sure this is the candidate export and not a full system dump.")

    # date formats mixed?
    if len(date_formats) > 1:
        dominant = date_formats.most_common(1)[0][0]
        summary = ", ".join(f"{k} ({v} row{'s' if v != 1 else ''})" for k, v in date_formats.most_common())
        others = [r for r in records if r["fmt"] != dominant]
        issues.add("HEADS UP", "Dates in more than one format", None, "",
                   f"{summary}. All were read, with slash dates taken as month/day/year.")
        for r in others:
            issues.add("HEADS UP", "Dates in more than one format", r["line"], r["name"],
                       f"'{r['raw_date']}' is {r['fmt']} (most rows use {dominant}).")

    return records, row_count


def identity(rec):
    return (rec["email"].lower() or rec["name"].lower() or f"line{rec['line']}")


def dedupe_and_link(records, issues):
    """Drop duplicate applications; note people applying to several jobs."""
    groups = defaultdict(list)
    for r in records:
        groups[(identity(r), r["job"].lower())].append(r)

    kept = []
    for recs in groups.values():
        recs.sort(key=lambda r: (r["date"], r["line"]))
        winner = recs[-1]
        kept.append(winner)
        for old in recs[:-1]:
            issues.add("FIX IN SOURCE FILE", "Duplicate candidate (same person, same job)", old["line"], old["name"],
                       f"Same email and job as line {winner['line']}; used the newer row "
                       f"({winner['status']}, {winner['date'].isoformat()}).")

    by_person = defaultdict(list)
    for r in kept:
        by_person[identity(r)].append(r)
    for recs in by_person.values():
        recs.sort(key=lambda r: r["line"])
        if len(recs) > 1:
            jobs = "; ".join(f"{r['job']} ({r['status']})" for r in recs)
            issues.add("HEADS UP", "Same person applied for more than one job",
                       ", ".join(str(r["line"]) for r in recs), recs[0]["name"], jobs)
            for r in recs:
                r["also"] = "; ".join(f"{o['job']} ({o['status']})" for o in recs if o is not r)
    return kept


def report_unfamiliar_statuses(records, issues):
    known = FINAL_STATUSES | ASSESSMENT_DONE_STATUSES | INTERVIEW_INVITED_STATUSES | OTHER_KNOWN_STATUSES
    unfamiliar = defaultdict(list)
    for r in records:
        if r["status_key"] not in known:
            unfamiliar[r["status"]].append(r)
    for status, recs in unfamiliar.items():
        lines = ", ".join(str(r["line"]) for r in recs[:8])
        issues.add("HEADS UP", "Unfamiliar status", lines, "",
                   f"'{status}' ({len(recs)} row{'s' if len(recs) != 1 else ''}). Only the general 'more than N days' rule can apply to it. "
                   f"If it's a finished status, add it to FINAL_STATUSES in the script.")


# ==========================================================================
# OUTPUT
# ==========================================================================

def write_csv(path, columns, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig opens cleanly in Excel
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def main():
    p = argparse.ArgumentParser(description="Find stuck candidates; write one CSV per hiring manager.")
    p.add_argument("csv_file", help="Candidate CSV exported from your tracking system")
    p.add_argument("-o", "--output-dir",
                   help="Where to create the dated report folder (default: next to the input file)")
    p.add_argument("--open", dest="open_folder", action=argparse.BooleanOptionalAction, default=None,
                   help="Open the finished folder (default: yes when run from a terminal/double-click)")
    p.add_argument("--as-of", help="Treat this date (YYYY-MM-DD) as today. Default: today.")
    p.add_argument("--stale-days", type=int, default=7, help="Flag anyone in a status longer than this (default 7)")
    p.add_argument("--call-grace", type=int, default=2, help="Days after assessment before a call is overdue (default 2)")
    p.add_argument("--booking-grace", type=int, default=3, help="Days after invite before 'unbooked' is flagged (default 3)")
    args = p.parse_args()

    as_of = parse_date(args.as_of)[0] if args.as_of else date.today()
    if as_of is None:
        fail("--as-of must look like 2026-12-13")
    settings = Settings(as_of, args.stale_days, args.call_grace, args.booking_grace)

    issues = Issues()
    records, row_count = load_records(args.csv_file, issues)

    # future dates can't be evaluated
    valid = []
    for r in records:
        if r["date"] > as_of:
            issues.add("SKIPPED", "Status date is in the future", r["line"], r["name"],
                       f"{r['date'].isoformat()} (row skipped)")
        else:
            valid.append(r)

    records = dedupe_and_link(valid, issues)
    report_unfamiliar_statuses(records, issues)

    # ---- find stuck candidates ----
    stuck = []
    for r in records:
        if r["status_key"] in FINAL_STATUSES:
            continue
        days = (as_of - r["date"]).days
        reasons = evaluate(r["status_key"], days, settings)
        if not reasons:
            continue
        stuck.append({
            "manager": r["manager"], "Candidate": r["name"], "Email": r["email"], "Job Title": r["job"],
            "Priority": priority_for(days, settings.stale_days), "Days Stuck": days,
            "Why Stuck": " | ".join(x[0] for x in reasons),
            "Suggested Next Action": " | ".join(dict.fromkeys(x[1] for x in reasons)),
            "Current Status": r["status"], "Status Date": r["date"].isoformat(),
            "Assessment Score": r["score"], "Also Applied For": r.get("also", ""),
        })
    rank = {"High": 0, "Medium": 1, "Low": 2}
    stuck.sort(key=lambda s: (rank[s["Priority"]], -s["Days Stuck"], s["Candidate"].lower()))

    stamp = as_of.isoformat()
    by_manager = defaultdict(list)
    for s_ in stuck:
        by_manager[s_["manager"]].append(s_)

    # ---- console summary ----
    print(f"Checked {row_count} row(s) as of {as_of}: {len(stuck)} stuck candidate(s) "
          f"across {len(by_manager)} hiring manager(s).")
    if stuck:
        print(f"\n{'Hiring Manager':<24}{'Stuck':>6}{'High':>6}{'Med':>6}{'Low':>6}")
        for manager, rows in sorted(by_manager.items()):
            c = Counter(r["Priority"] for r in rows)
            print(f"{manager:<24}{len(rows):>6}{c['High']:>6}{c['Medium']:>6}{c['Low']:>6}")
        high = [x for x in stuck if x["Priority"] == "High"]
        if high:
            print("\nHigh priority (longest waiting first):")
            for x in high:
                print(f"  {x['Candidate']} - {x['Job Title']} ({x['manager']}): {x['Days Stuck']} days. {x['Why Stuck']}")
    else:
        print("Nobody is stuck right now.")

    issues.print_report()

    # ---- write files (only if there is something to save) ----
    if not stuck and not len(issues):
        return

    parent = Path(args.output_dir).expanduser() if args.output_dir else Path(args.csv_file).resolve().parent
    out_dir = unique_folder(parent / f"Stuck Candidates - {stamp}")
    written = []  # (relative path, note)

    if stuck:
        write_csv(out_dir / priority_filename(stamp), PRIORITY_COLUMNS,
                  [{"Rank": i, "Priority": x["Priority"], "Candidate": x["Candidate"], "Job Title": x["Job Title"],
                    "Hiring Manager": x["manager"], "Days Stuck": x["Days Stuck"],
                    "Why Stuck": x["Why Stuck"], "Suggested Next Action": x["Suggested Next Action"]}
                   for i, x in enumerate(stuck, start=1)])
        written.append((priority_filename(stamp), f"{len(stuck)} candidates, ranked"))

    if len(issues):
        issues.write_csv(out_dir / data_check_filename(stamp))
        written.append((data_check_filename(stamp), f"{len(issues)} item(s) to review"))

    if by_manager:
        mgr_dir = out_dir / MANAGER_FOLDER
        mgr_dir.mkdir()
        used = set()
        for manager, rows in sorted(by_manager.items()):
            fname, n = manager_filename(manager, stamp), 2
            while fname.lower() in used:  # two managers whose names clean up the same
                fname, n = f"{safe_filename(manager)} ({n}) - Stuck Candidates {stamp}.csv", n + 1
            used.add(fname.lower())
            write_csv(mgr_dir / fname, MANAGER_COLUMNS, [{**r, "#": i} for i, r in enumerate(rows, start=1)])
            written.append((f"{MANAGER_FOLDER}/{fname}", f"{len(rows)} candidate(s)"))

    # ---- where everything is (printed last so it's the last thing you see) ----
    print("\n" + "=" * 70)
    print("YOUR FILES")
    print("=" * 70)
    print(f"Folder: {out_dir.resolve()}\n")
    for rel, note in written:
        print(f"  {rel}   [{note}]")
    print("\nStart with the file beginning '00'. Send each manager the file in "
          f"'{MANAGER_FOLDER}' that carries their name.")

    should_open = args.open_folder if args.open_folder is not None else sys.stdout.isatty()
    if should_open:
        open_folder(out_dir)


if __name__ == "__main__":
    main()
