# DeskLogix

An IT help desk ticketing system built with Flask and MySQL. Employees report IT problems, technicians pick them up and fix them, and administrators manage users and use the ticket data to see where the IT team's time goes.

Built as a Final Year Project.

## Screenshots

**Reports and analytics:** period filters, summary KPIs and the created vs closed trend
![Reports and analytics overview](screenshots/reports-overview.png)

**Report breakdowns:** top problems detected from ticket text, age of open tickets, support group and technician performance
![Report breakdowns](screenshots/reports-breakdowns.png)

**Technician workspace:** working a ticket with Smart Solutions suggesting a fix from a similar past ticket
![Technician workspace](screenshots/technician-workspace.png)

## Features

### Employees
- Submit tickets (Issue or Request) to one of four support groups: Software, Hardware, Infrastructure or ERP
- Track active tickets and cancel them while they are still open
- View past closed and cancelled tickets
- Receive an email when a ticket is closed

### Technicians
- See the queue of unassigned tickets for their own support group and accept them
- Work on tickets in a personal workspace: log progress, record the solution and close the ticket
- **Smart Solutions:** suggests fixes from similar past tickets using TF-IDF and cosine similarity (scikit-learn), so known problems are solved faster
- Browse the full ticket history with turnaround times and a lifecycle audit trail

### Administrators
- Live overview of every open ticket, with how long each has been open
- User management: create accounts (with password strength rules), edit profiles, activate or deactivate accounts, reset passwords
- Ticket history with a bulk maintenance archive that hides old closed tickets (hidden from the log but kept in the database for reports), plus permanent deletion of a single ticket
- **Reports and analytics**
  - Filter by this week, month, year, all time or a custom date range, plus support group, ticket type and problem category
  - Summary cards: tickets created, closed, open now, average time to assign, average resolution time, cancel rate
  - Created vs closed trend chart (per day, week or month depending on the range)
  - Top problems, detected automatically from keywords in each ticket's subject and description
  - Age of open tickets, support group performance, technician performance and top requesting departments
  - Print view and CSV export of the filtered tickets

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python, Flask |
| Database | MySQL / MariaDB (`mysql-connector-python`) |
| Frontend | Jinja2 templates, Bootstrap 5, Chart.js |
| Machine learning | scikit-learn (TF-IDF, cosine similarity) |
| Email | SMTP (Gmail) |
| Testing | pytest |

## Project structure

```
app.py              Flask routes for employees, technicians and admins
reports.py          Report calculations (filters, KPIs, trends, problem detection, CSV export)
schema.sql          Database tables
templates/          Jinja2 pages for each role
tests/              pytest suite (runs without a database)
.env.example        Settings the app reads from .env
```

`reports.py` contains no database code: it works on lists of ticket rows, so every report calculation is unit-tested without MySQL.

## Getting started

**Requirements:** Python 3.10+ and MySQL or MariaDB (for example via Laragon or XAMPP).

1. **Install dependencies**
   ```bash
   python -m venv .venv
   .venv\Scripts\activate        # Windows
   pip install -r requirements.txt
   ```

2. **Create the database**
   ```bash
   mysql -u root -p < schema.sql
   ```
   Or paste the contents of `schema.sql` into phpMyAdmin's SQL tab.

3. **Configure settings:** copy `.env.example` to `.env` and fill in your values:
   - `FLASK_SECRET_KEY`: a long random string, e.g. from `python -c "import secrets; print(secrets.token_hex(32))"`
   - `DB_HOST`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`: your MySQL connection
   - `SENDER_EMAIL`, `SENDER_PASSWORD`: a Gmail address and [app password](https://support.google.com/accounts/answer/185833) for ticket-closed emails (optional; emails are skipped if unset)

4. **Create the first admin account.** There is no public sign-up, so add one admin by hand (the steps are at the bottom of `schema.sql`). The admin can then create every other account from **Manage Users**.

5. **Run the app**
   ```bash
   python app.py
   ```
   Open http://127.0.0.1:5000 and log in.

## Running the tests

```bash
pip install -r requirements-dev.txt
python -m pytest tests -q
```

The tests replace the database with an in-memory fake, so they need no MySQL server.

## Ticket lifecycle

```
Pending Assignment ──(technician accepts)──► In Progress ──(technician closes with a solution)──► Closed
        │                                         │
        └────────────(employee cancels)───────────┴──► Cancel
```
