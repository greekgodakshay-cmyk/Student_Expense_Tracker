# Student Expense & Budget Tracker

**Fifth Semester B.E. Computer Science and Engineering — Software Engineering Mini Project**

- **Institution:** Don Bosco Institute of Technology, Bengaluru
- **Department:** Computer Science and Engineering
- **Academic Year:** 2026–2027
- **Project Guide:** Mr. Tejas K M, Assistant Professor

---

## Overview

**Student Expense & Budget Tracker** is a fully offline, portable local web application built with **Python 3.11**, **Flask 3.1.3**, **SQLite**, **HTML5/CSS3**, **Vanilla JavaScript**, and **Jinja2**. It helps students record daily expenses and income, manage monthly budgets with threshold alerts, inspect interactive charts and a calendar ledger, track savings goals separately from expenses, and export financial reports in **CSV**, **direct PDF**, and **printable HTML**.

The project is packaged with a self-contained **Windows x64 Python 3.11 embeddable runtime** and bundled dependencies inside `runtime/`, so it runs on borrowed laptops with **no Python installation, no internet connection, no VS Code, and no administrator privileges**.

---

## Quick Start (Portable Windows)

1. Extract the ZIP archive using **Extract All**.
2. Open `Student_Expense_Tracker`.
3. Double-click **`START.bat`**.
4. Wait for `[OK] Application ready` — your browser opens automatically at `http://127.0.0.1:5050`.
5. Log in with the demo account:
   - **Email:** `demo@example.com`
   - **Password:** `Demo@12345`
6. When finished, double-click **`STOP.bat`** (or press `Ctrl + C` in the server window).

See [HOW_TO_RUN.txt](HOW_TO_RUN.txt) for step-by-step instructions and troubleshooting.

---

## Implemented Modules

| Module | Features |
| --- | --- |
| **A. Authentication** | Register, login, logout, hashed passwords (`werkzeug.security`), sessions, CSRF protection, duplicate email guard, profile & password update |
| **B. Dashboard** | Monthly income, expenses, balance, budget status, today's spending, transaction count, top category, recent entries, active savings goals, interactive clickable KPI cards |
| **C. Expense CRUD** | Add, edit, view details, delete with confirmation modal, exact integer-paise storage validated with Python `Decimal` |
| **D. Income Management** | Record Pocket money, Scholarship, Part-time work, Family support, Other; live KPI updates |
| **E. Categories** | 9 default expense + 5 default income categories, custom color-coded categories, duplicate prevention, safe deletion guard |
| **F. Monthly Budgets** | Set/edit monthly budgets, previous budget history, thresholds: `<70%` Green, `70–89%` Amber, `90–100%` Red, `>100%` Exceeded, zero/unset handling |
| **G. Search, Filter & Sort** | Title/notes search, type, category, payment method, date range, min/max amount, sort newest/oldest/highest/lowest, reset filters |
| **H. Analytics** | Local pure-SVG charts: category donut, last 7 days spending, 6-month expense trend, income vs expense comparison, budget utilization, payment methods, savings summary, highest transaction |
| **I. Calendar** | Interactive monthly grid showing daily income/expense totals, prev/next month, Today button, clickable day panel, quick-add with prefilled date |
| **J. Notifications** | Local alert centre for 70%, 90%, exceeded budgets, and monthly summaries; unread header badge, mark read / mark all read, duplicate prevention |
| **K. Reports & Export** | Printable HTML report (Save as PDF), UTF-8 CSV export (with formula-injection safety), and direct pure-Python PDF 1.4 export (`pdf_export.py`) |
| **L. Savings Goals** | Create/edit/delete goals, record contributions, progress bars, auto-achieved detection, kept separate from expense totals |
| **M. Activity History** | Timestamped per-user audit log for transactions, budgets, categories, savings goals, and profile changes |

---

## Technology Stack

- **Backend:** Python 3.11.9 (embeddable x64 runtime), Flask 3.1.3, python-dotenv 1.2.4, Python standard library (`sqlite3`, `decimal`, `csv`, `hmac`, `secrets`, `datetime`, `json`, `urllib`, `ctypes`)
- **Database:** SQLite 3 (normalized 8-table relational schema with foreign keys, CHECK constraints, UNIQUE indexes, parameterized queries)
- **Frontend:** HTML5, CSS3 (Light / Dark / System modes, responsive, print styles, reduced-motion support), Vanilla JavaScript, Jinja2 templates, local SVG icons & charts
- **Testing:** `pytest` (development dependency only — not bundled into `runtime/`)

---

## Database Schema (8 Tables)

1. `users`
2. `categories`
3. `transactions`
4. `budgets`
5. `savings_goals`
6. `savings_contributions`
7. `notifications`
8. `activity_logs`

Schema definition: `schema.sql`. Foreign key enforcement (`PRAGMA foreign_keys = ON`) runs on every SQLite connection in `database.py`.

---

## Running Automated Tests (Development)

```powershell
pip install -r requirements-dev.txt
pytest -v
```

All tests use isolated temporary SQLite databases and verify authentication, CRUD, decimal precision, budget thresholds, search/filtering, analytics, calendar, savings, reports (CSV & PDF), cross-user isolation, CSRF validation, empty states, and demo seeding deduplication.

---

## Project Structure

```text
Student_Expense_Tracker/
├── app.py                  # Flask application factory & all routes
├── config.py               # Relative paths, port, local secret key
├── database.py             # SQLite connection & schema initialization
├── services.py             # Decimal currency, budgets, analytics, CSV
├── pdf_export.py           # Pure standard-library PDF 1.4 generator
├── schema.sql              # Normalized 8-table SQLite schema
├── seed_demo.py            # Idempotent demo data seeder
├── server_launcher.py      # Portable startup, health check & safe stop
├── START.bat               # Double-click Windows launcher
├── STOP.bat                # Safe project-only server stopper
├── requirements.txt        # Direct runtime dependencies
├── requirements-dev.txt    # Development test dependencies
├── HOW_TO_RUN.txt          # Plain-language user guide
├── VIVA_PREPARATION.txt    # Viva notes, 30 Q&As & demo script
├── templates/              # Jinja2 HTML templates (16 files)
├── static/                 # Local CSS, Vanilla JS & SVG logo
├── tests/                  # Automated pytest suite
├── instance/               # Created on first run (expense_tracker.db)
└── runtime/                # Self-contained Windows x64 Python 3.11 + deps
```
