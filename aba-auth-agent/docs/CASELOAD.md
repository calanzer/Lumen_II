# Caseload tracking: spec

Adapted from the spec for the offline Caseload Tracker (`caseload-app/`), which was merged into this app and removed. That code, including its synthetic demo-data generator and the original spec, is in git history at commit `f74169d`.

## 1. What it is for

Lumen writes reauthorization reports. This part answers the question that comes before them: is every client being seen, and every technician supervised, enough, and what should happen this week to stay on pace? It replaces a personal spreadsheet BCBAs keep because their practice management system doesn't answer that.

Assumed caseload: 8 to 20 clients and 5 to 15 technicians per BCBA. Data arrives by file import or manual entry; the app never connects to the practice management system.

### Status

| Piece | Status |
|---|---|
| Settings: name and credential, thresholds, service types, custom field names | **Built** (`/settings`) |
| Everything else below | Not started; order in section 12 |

The tracker had only finished its first milestone, so its other screens were never built. Nothing working was left behind except the parts listed as dropped in section 3.

### Glossary

| Term | Meaning |
|---|---|
| BCBA | Supervising clinician. The user. |
| RBT | Registered Behavior Technician. Delivers most direct therapy, supervised by the BCBA. |
| Authorization | An insurer's approval of a number of hours or units per service type for one client over a date range. |
| Service type | Billing category for a session. Common CPT codes: 97153 (direct therapy by technician), 97155 (BCBA protocol modification, often used for supervision), 97156 (parent training), 97151 (assessment). Configurable. |
| Unit | Billing increment, usually 15 minutes. Authorizations may be stated in units or hours. |
| Utilization | Delivered hours divided by authorized hours. |
| Reassessment | Periodic report the BCBA writes to renew an authorization. |

## 2. What changed by moving into Lumen

| Offline tracker | Here |
|---|---|
| Data in the browser on one laptop | Data in the server database, behind sign-in |
| One user | Several users. Settings are practice-wide except name and credential, which are per user. |
| Clients identified by a code only | Uses Lumen's existing clients, which have a display name. Codes instead of names is now a choice, not something the app guarantees. |
| No AI at all | Lumen uses Claude for reports. Tracker imports and calculations stay deterministic, and session data is not sent to a model. |

## 3. What was dropped, and why

- **The no-network rule, its Content Security Policy and test, and the single double-click HTML file.** A hosted app needs the network.
- **The data file** (save, open, autosave to disk, backup reminder, passphrase encryption) and "delete all data". The server database replaces it. Backups, encryption at rest and deletion become hosting concerns.
- **The first-run wizard.** Defaults apply until someone changes them in Settings.
- **The "your data stays on this computer" notice.** It would be false here.
- **Demo data.** It needs the session and staff tables; bring the generator back with the caseload board.

**Before real session data goes in:** this module stores far more client data than Lumen does today (every session, with dates and staff). Lumen now has an activity log, `clinician` and `admin` roles, and a hosting guide (`deploy.md`); the server should be set up that way first. Clients are also not assigned to a BCBA yet, so every signed-in user sees the whole roster.

## 4. Data model

Reuse what exists:

- **Client** is `clients`. Add `location` (home, clinic, school, other), `tags`, and `custom_fields` (values for the names set in Settings). "Paused" maps to `on_hold`.
- **Authorization** is an amount per service type within an `auth_periods` row, so it needs a child table: `period_id`, `service_type_code`, `amount`, `amount_unit` (hours or units), `start_date` and `end_date` when they differ from the period, `notes`. The `hours_utilization` already read from imported reports can pre-fill it.
- **ServiceType** is `service_types` (**built**). The code is the key. Removing one deactivates it so old records keep their label.
- **Settings** is `app_settings` (**built**). Still to add when something uses them: reassessment lead time per payor, default report period, "mark auto-filled values".

New tables, each added with the screen that first needs it:

- **StaffMember**: `display_name` or code, `role` (BCBA, RBT, other), `target_weekly_hours`, `active`.
- **Assignment**: `client_id`, `staff_id`, `start_date`, `end_date`.
- **Session**: `client_id`, `staff_id`, `service_type_code`, `date`, `start_time`, `end_time`, `duration_minutes`, `status` (scheduled, completed, cancelled, no-show), `cancelled_by` (client, staff, provider, unknown), `cancel_notice_hours`, `supervised_staff_id` (optional), `observation`, `source` (import or manual), `import_batch_id`, `made_up_by_session_id`.
- **Deadline**: `client_id` (optional), `type` (auth expiry, reassessment due, custom), `title`, `due_date`, `status` (open, done), `snoozed_until`, `notes`. Expiry deadlines are generated from authorizations.
- **ImportProfile**: saved column mapping for an export layout: `name`, `target_entity`, `headers`, `column_map`, `value_maps`, `date_format`.
- **ImportBatch**: `file_name`, `profile_id`, counts (added, updated, skipped), and prior versions of the rows it updated, so a whole batch can be undone.
- **SupervisionOverride**: per technician per month, manual values that win over what sessions show.
- **WeekAction**: done or dismissed state for This Week items.
- **GoalDataPoint** (optional, for reports): `client_id`, `goal_name`, `date`, `measure`, `value`.

Use soft delete with undo. Record which fields a person edited by hand, so a re-import leaves them alone.

**Custom fields are required.** The BCBA's existing spreadsheet is the source of truth for what they track. Any column this model lacks must be representable as a custom client field, shown on the caseload board, sortable and filterable.

## 5. Screens and rules

### A1. Import

- Accept CSV and XLSX. Target entities: sessions, authorizations, clients, staff, goal data.
- Mapping screen: show the first 20 rows, let the BCBA map each column to a field or mark it "ignore". Pre-fill guesses with header-name heuristics (no AI).
- Map values as well as columns (e.g. "Cancelled - Client" to status cancelled, cancelledBy client).
- Save the mapping as an ImportProfile and auto-apply it when the same headers appear again.
- Re-importing must not duplicate. Match sessions on client + staff + date + start time + service type, and update status and duration when they change.
- Show a preview summary (added, updated, skipped, errors with row numbers) before committing. Each batch can be undone.
- One-time import of the BCBA's existing tracker spreadsheet, mapping unknown columns to custom fields.

### A2. Caseload board (home screen)

One row per active client and authorized service type. Columns:

- Client code, service type, authorization period
- Authorized, delivered, remaining (hours; toggle to units)
- **Pace**: delivered divided by expected-to-date, where expected-to-date = authorized x (days elapsed / days in period)
- **Needed per week** to finish on time: remaining / weeks remaining
- **Projected utilization** at period end: (delivered + scheduled future) / authorized
- Days since the BCBA last saw the client
- Status chip

Status rules (thresholds configurable in Settings):

- Green: pace at or above 95%
- Yellow: 85% to 95%
- Red: below 85%
- Over: delivered + scheduled exceeds authorized. This must be visually distinct, since over-delivery is unbillable.
- Not seen: no completed BCBA session in more than N days (default 14)

Status must never rely on color alone: include an icon and text label. Sort and filter by any column; default sort is worst status first. A summary strip at the top shows counts by status and total hours behind.

### A3. Client detail

- All authorizations with a progress bar per service type
- Session history (filterable), with cancellations marked
- Assigned technicians
- Deadlines, notes, custom fields
- A "Generate report" shortcut into Module B

### A4. Supervision tracker

Per technician, per calendar month:

- Direct hours: completed sessions with `countsAsRbtDirect`
- Supervised hours: time the BCBA supervised that technician. Derive it two ways and allow an override:
  1. Explicit: a session with `supervisedStaffId` set.
  2. Inferred: a BCBA session with `countsAsSupervision` that overlaps in time with that technician's session for the same client. Count the overlap duration.
- Supervision percent = supervised / direct. Target default 5%, configurable.
- Contacts this month (default minimum 2) and observations (default minimum 1), with manual checkboxes when the data cannot show it.
- **Projection**: given the technician's scheduled direct hours for the rest of the month, how many more supervision hours are needed, and by when.
- Status chip using the same green, yellow, red convention.

Supervision rules vary by credentialing body, insurer, and employer. Every number here is a setting with a sensible default, never a hard-coded rule.

### A5. Deadlines

- A list sorted by due date with windows at 30, 14, and 7 days and overdue.
- Auto-generated: authorization expiry, plus a reassessment-due deadline N days before expiry (default 30, configurable per payer).
- Custom deadlines the BCBA adds. Mark done, snooze, add notes.

### A6. This Week

The screen to open on Monday. A prioritized, plain-language action list computed from A2, A4, and A5. Examples:

- "K7 is 3.5 hours behind on 97155. Add about 1.25 hours a week for the next 6 weeks."
- "RBT M.R. needs 1.5 more supervision hours by Oct 31. Overlap opportunities: Tue 3 to 5 pm with K7, Thu 4 to 6 pm with C3." (taken from that technician's scheduled sessions)
- "Authorization for C3 expires in 21 days. Reassessment report not started."
- "B2 not seen in 19 days."

Each item links to the relevant detail screen and can be checked off or dismissed for the week. Include a read-only week calendar of the BCBA's scheduled sessions so open time is visible.

### A7. Manual entry

Full create, edit, and delete for every entity, plus a quick-add session form (client, service type, date, start, duration, status) usable in under 10 seconds. Imported records are editable; manual edits survive re-import unless the BCBA chooses to overwrite.

### A8. Cancellations

A log of cancelled and no-show sessions with filters, plus simple rollups: rate by client, by weekday, by who cancelled, and hours lost this month. Mark a cancellation as "made up" by linking it to a later session.

### A9. Export

Export any table view to CSV or XLSX.

## 6. Session-based reports

Lumen already drafts reauthorization narratives with AI, keeps payor layouts in Templates and exports to Word. What the tracker's Report Writer adds is different: filling a practice's own Word document with numbers computed from session data, without AI, and highlighting whatever still needs a person. Decide whether that is a second kind of template or part of the existing export before building it.

### B1. Inputs

1. **Template**: a `.docx` file the BCBA uploads, normally their employer's or an insurer's progress or reassessment report format. Stored on the server.
2. **Session data**: from the database for the chosen client and period. They may also import a fresh export on the spot.
3. **Goal data** (optional): CSV or XLSX in long format (date, goal, measure, value), imported through the same mapping flow.
4. **Parameters**: client, period start and end, report date.

### B2. Template tokens

Templates are ordinary Word documents with tokens in the text. Formatting around a token is preserved.

- `{{token_name}}`: replaced with a computed value.
- `{{TODO: instruction text}}`: always becomes a yellow-highlighted placeholder containing the instruction text. This is how the template author marks sections that need clinical judgment.
- Table and loop tokens for repeating rows, using the syntax of the chosen docx library. Document the syntax in the user guide.
- Chart tokens insert a PNG rendered locally.

**The highlight rule**, which is the core requirement:

- Any `TODO` token becomes yellow-highlighted text.
- Any token the app cannot fill (unknown name, or no data for it) becomes yellow-highlighted text reading `[MISSING: token_name]`. Generation never fails because of a missing value and never silently leaves a blank.
- Use true Word highlighting (`w:highlight` with value `yellow`) so it can be cleared with Word's highlighter. Do not use shading or colored text.
- Auto-filled values are not highlighted by default. Provide a setting, "mark auto-filled values", that highlights them in a different color (e.g. cyan) for reviewing.
- Where data exists that would help write a narrative section, include it inside the placeholder. Example: `[SUMMARIZE PROGRESS. Goal 2: baseline 20%, current 65%, 14 sessions]`, highlighted yellow.

### B3. Token catalog (minimum)

- Identity: `client_code`, `report_date`, `period_start`, `period_end`, `bcba_name`, `bcba_credential`
- Authorization, per service type and total: authorized, delivered, remaining, utilization percent
- Sessions: counts scheduled, completed, cancelled, no-show; attendance rate; cancellation rate; cancellations by who cancelled; first and last session dates
- Tables: sessions by month, hours by service type, hours by staff member, cancellation list
- Supervision: supervision hours and percent in period, parent training hours
- Staff: list of assigned technicians
- Goals, when goal data exists: table of goal, baseline (first N data points), current (last N), change, session count; one line chart per goal
- Any client custom field: `{{custom.field_name}}`

### B4. Flow

1. Choose client, period, and template.
2. Preview screen: rendered report on the left; on the right, a list of every yellow placeholder (with jump links) and a count, e.g. "12 placeholders to complete".
3. Download as `.docx`. File name: `{client_code}_{template_name}_{period_end}.docx`. Never overwrite an earlier output; keep generated reports in history.
4. The BCBA finishes the report in Word. The app does not need to edit report text in v1.

### B5. Template manager

- Upload, rename, delete templates.
- On upload, list detected tokens and flag unknown ones with suggestions ("did you mean `period_start`?").
- Ship one sample template and a token reference page so the BCBA can adapt their own document.
- "Test with sample data" generates from synthetic data.

## 7. UX requirements

- New screens: This Week, Caseload, Staff and supervision, Deadlines, Cancellations, and a session import. Keep the session import clearly separate from the existing report import.
- Follow the component rules in `DESIGN.md`, including phone widths.
- Every calculated number has a tooltip or "how is this calculated" link showing the formula and inputs.
- Print-friendly views for Caseload and This Week.
- Undo for deletes and imports. Confirm destructive actions.
- Status never relies on color alone. WCAG AA contrast, fully keyboard navigable.

## 8. Technical notes

- Put all calculation logic in pure functions, separate from storage and screens, with unit tests.
- Treat calendar dates as plain dates, never as local timestamps, so daylight saving can't shift a day.
- `react-big-calendar` was set aside in `DESIGN.md` until a sessions view exists. The week calendar in A6 is that view.

## 9. Non-goals for v1

- Billing, claims, clinical data collection, session notes
- Writing anything back to the practice management system
- Automated scheduling or sending messages to families
- Sending session data to an AI model

## 10. Acceptance criteria

1. Importing the same export twice produces no duplicates. Undoing an import restores the prior state exactly.
2. For a fixture with known values, pace, needed-per-week, projected utilization, and supervision percent match hand-calculated results, including edge cases: authorization starting mid-month, period already ended, zero delivered hours, units versus hours, sessions spanning midnight, overlapping authorizations for the same service type.
3. Inferred supervision overlap is computed correctly for partial overlaps, and manual overrides take precedence.
4. This Week lists an item for every red or yellow status, every deadline inside its window, and every client past the not-seen threshold.
5. Generating a report from the sample template yields a valid `.docx` that opens in Word without repair prompts, preserves template formatting, fills all catalog tokens that have data, and renders every `TODO`, missing and unknown token as yellow-highlighted text.
6. The placeholder count in the preview equals the number of highlighted placeholders in the file.

All fixtures and demo data must be synthetic. Never commit real client data.

## 11. Assumptions to confirm with the BCBA

Each could change the build.

1. Their practice system can export sessions and authorizations to CSV or XLSX, and they are permitted to export them and store them in a hosted app.
2. Authorizations are tracked per service type over a date range, in hours or 15-minute units.
3. "Seeing a client enough" means meeting authorized BCBA hours per client plus supervision minimums per technician. If they use a different rule, A2 and A4 change.
4. How they currently know which technician a supervision session covered (explicit field, overlap, or memory).
5. Whether goal or behavior data is available as an export, and in what shape. Without it, goal sections of reports stay as placeholders.
6. Which report types they write (progress, reassessment, discharge) and how often, and whether the templates are Word documents.
7. The exact columns of their current spreadsheet. Get a copy with client details removed before starting the caseload board.

## 12. Build order

1. Session, staff and authorization-amount import with mapping, saved profiles, dedupe and undo; manual entry.
2. Caseload board and client detail with pacing calculations and tests; demo data.
3. Supervision tracker, deadlines, This Week, cancellations.
4. Session-based reports: template manager, token engine, highlight rule, preview, download.
