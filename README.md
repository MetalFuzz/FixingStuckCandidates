# FixingStuckCandidates

A small Python tool that helps office managers find candidates who are **stuck** in the hiring process, without reading through the whole tracking spreadsheet. It reads a CSV export, flags who needs attention and why, and saves **one CSV per hiring manager** plus a ranked priority list.

# "What is 'stuck'?"
- A “stuck” candidate is one that has been stuck in between steps of the application process. Such as candidates that have completed the assessment but have not been called, those who were invited to interview but never booked a time, and applicants that have been sitting in a status for more than one week.
- Candidates that have a final status such as hired, rejected, withdrawn, declined, offer accepted are never flagged because there are no expected "else" once this status is received.
  
# Requirements
- Python 3.9 or newer
- No extra packages, this uses the default python library

# Quick Start
1. Export your candidates from your tracking system using a CSV file
2. Download and install 'stuck_candidates.py' anywhere on your computer
3. Run:
   ```    python stuck_candidates.py candidates.csv    ```
   - within your command prompt (Found pressing the Windows key + R and typing 'cmd' before pressing enter).
   - 'candidates.csv' will be the file of your original CSV export with your candidates.
   - If your command prompt cannot find these files, you may have to insert their file paths by finding the file where you placed it, right clicking it, and copying its path.
   - Once ran, it should automatically open a folder containing the results of the command. This is where you can easily find your complied notes for every hiring manager listed in the original CSV as well as unassigned candidates and issues with formatting.

# Input file
- The CSV must include these seven columns: Name, Email, Job Title, Hiring Manager, Status, Status Date, and Assessment Score.
- These are not case sensative. I have provided an example below to show what these might be written in the CSV as and will still work.

```
| Column | Example | Other accepted header names |
|--------|---------|-----------------------------|
| Name | Ana Ruiz | candidate, candidate_name, full_name |
| Email | ana@example.com | email_address, candidate_email |
| Job Title | Sales Associate | job, position, role, title |
| Hiring Manager | Dana Cole | manager, hm |
| Status | Assessment Completed | stage, current_status |
| Status Date | 2026-12-08 | date, status_changed, last_updated, status_updated |
| Assessment Score | 88 | score, assessment |
```

- Any extra columns are ignored, dates can be in multiple formats, but it is preferred to be all one format. You will see any issues with the dates listed in the 01 Data Check file.

# Output
- Each run creates a new dated folder **next to your input file**:

```
Stuck Candidates - 2026-12-13/
├── 00 START HERE - Priority List (All Managers) 2026-12-13.csv
├── 01 Data Check - Problems In Your File 2026-12-13.csv
└── Hiring Manager Files/
    ├── Dana Cole - Stuck Candidates 2026-12-13.csv
    └── Mark Hill - Stuck Candidates 2026-12-13.csv
```

| File | What it is |
|------|-----------|
| **00 START HERE** | Every stuck candidate across all managers, ranked 1, 2, 3… Shows candidate, job, manager, days stuck, why, and next action. |
| **01 Data Check** | Problems found in your input file (see below). Only created if there are any. |
| **Hiring Manager Files** | One file per manager with only their candidates. Send each manager the file with their name on it. |

- Each manager file contains: `#`, Candidate, Email, Job Title, Priority, **Days Stuck**, **Why Stuck**, **Suggested Next Action**, Current Status, Status Date, Assessment Score, and Also Applied For.
- **Priority** (based on days stuck, with the default 7-day limit):

| Priority | Days stuck |
|----------|-----------|
| High | 14 or more |
| Medium | 8 to 13 |
| Low | 7 or fewer (flagged by the call or booking rules) |

- Candidates with no hiring manager are listed in an **Unassigned** file so nobody is lost. Files open cleanly in Excel.
- Runs never overwrite each other. A second run on the same day creates `Stuck Candidates - 2026-12-13 (2)`.

# Data check

- The tool checks your input file and reports problems with the **line number and candidate name**, grouped by how much they matter:

- **SKIPPED** (row could not be checked)
  - Missing status or status date
  - Unreadable date
  - Date in the future

- **FIX IN SOURCE FILE** (checked, but the data is wrong or incomplete)
  - Missing fields (name, email, job title, manager; score on completed assessments)
  - Duplicate candidates (same email and job). The newer row is used.
  - Repeated column headers
  - Rows with more values than headers

- **HEADS UP** (worth knowing)
  - Dates written in more than one format
  - Same person applied for more than one job
  - Columns in a different order than expected (handled automatically)
  - Extra columns the tool doesn't recognize (ignored)
  - Unfamiliar statuses
  - Assessment scores that aren't numbers
  - Very large file (over 20,000 rows or 20 MB)
  - File isn't UTF-8 (read as Windows-1252)

- The tool **stops with a plain-language message** if the file is empty, has a header but no candidates, or is missing a required column.

# Options

```
python stuck_candidates.py candidates.csv [options]
```

| Option | Default | What it does |
|--------|---------|--------------|
| `-o, --output-dir PATH` | next to input file | Where to create the dated folder (for example your Desktop or a shared drive) |
| `--as-of YYYY-MM-DD` | today | Run the check as if it were another date |
| `--stale-days N` | 7 | Flag anyone in a status longer than N days |
| `--call-grace N` | 2 | Days after an assessment before a call is overdue |
| `--booking-grace N` | 3 | Days after an invite before "no booking" is flagged |
| `--open` / `--no-open` | open when run from a terminal | Open the finished folder automatically |

Example:

```
python stuck_candidates.py candidates.csv --stale-days 5 -o "C:/Users/me/Desktop"
```

# Customizing for your company

- Open `stuck_candidates.py`. The section marked `CONFIGURATION` near the top controls the wording the tool looks for:

  - `FINAL_STATUSES`: statuses that mean the process is over
  - `ASSESSMENT_DONE_STATUSES`: labels meaning "assessment finished, waiting for a call"
  - `INTERVIEW_INVITED_STATUSES`: labels meaning "invited, not yet booked"
  - `OTHER_KNOWN_STATUSES`: every other status your system uses
  - `COLUMN_ALIASES`: other header names to accept

- **Do this before your first real run:** make sure the status labels match what your system actually exports. If a finished status such as "Not Selected" is missing from `FINAL_STATUSES`, those candidates will keep showing up as stuck. The data check lists any status it doesn't recognize, which helps you spot this.

# Known limitations

- **Slash dates are read as month/day/year.** If your system exports day/month/year, those dates will be misread.
- **The same person is matched by email** (or by name if the email is blank). Someone using two different emails won't be linked.
- **Input and output are CSV only.**
- **The tool doesn't send email.** You send each manager their file yourself.

# Troubleshooting

| Problem | Fix |
|---------|-----|
| "missing required column(s)" | Rename the header in your CSV, or add the name to `COLUMN_ALIASES` |
| Everyone shows as stuck | Check status labels against the `CONFIGURATION` section, and check the date format |
| A finished candidate keeps appearing | Add their status to `FINAL_STATUSES` |
| Accented names look wrong | Save the CSV as UTF-8 before running |
| Folder didn't open | Use the folder path printed under "YOUR FILES", or run with `--open` |
| Can't create the folder | Choose a location you can write to with `-o` |

# Project files

| File | Purpose |
|------|---------|
| `stuck_candidates_tool.zip` | The zip file containing `stuck_candidates.py`, `stuck_candidates.py`, `sample_candidates_messy.csv`|
| `stuck_candidates.py` | The tool |
| `stuck_candidates.py` | Clean example input |
| `sample_candidates_messy.csv` | Example with deliberate problems, to see the data check |
| `README.md` | This file |
| `Stuck Candidates - 2026-12-13` | An example output using another example input |

