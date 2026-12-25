"""Idempotent demonstration data seeder for Student Expense Tracker.

Creates a realistic fictional student account (demo@example.com / Demo@12345)
with dates relative to the first startup so the dashboard, charts, calendar,
budget warnings, savings goals, and notifications are immediately meaningful.

Never duplicates records on restart and never modifies other user accounts.
"""

from __future__ import annotations

import calendar as py_calendar
from datetime import date, timedelta
from werkzeug.security import generate_password_hash

from config import Config
from database import get_connection
from services import (
    current_year_month,
    format_inr,
    format_month_label,
    log_activity,
    seed_default_categories,
    shift_year_month,
    sync_budget_notifications,
)


def _clamp_day(year_month: str, day_num: int) -> str:
    year, month = int(year_month[:4]), int(year_month[5:7])
    max_day = py_calendar.monthrange(year, month)[1]
    return f"{year:04d}-{month:02d}-{min(max(1, day_num), max_day):02d}"


def _recent_date(today: date, days_ago: int, cur_ym: str) -> str:
    """Return a date days_ago, clamped into the current month when possible."""
    candidate = today - timedelta(days=days_ago)
    if candidate.strftime("%Y-%m") == cur_ym:
        return candidate.isoformat()
    # Stay inside current month if today is early in the month.
    return f"{cur_ym}-01"


def seed_demo_data(database_path: str, reference_date: date | None = None) -> bool:
    """Seed the demo account once. Returns True if created, False if already present."""
    today = reference_date or date.today()
    cur_ym = current_year_month(today)
    prev_ym = shift_year_month(cur_ym, -1)
    two_ago_ym = shift_year_month(cur_ym, -2)

    conn = get_connection(database_path)
    try:
        existing = conn.execute(
            "SELECT id FROM users WHERE lower(email) = lower(?)",
            (Config.DEMO_EMAIL,),
        ).fetchone()
        if existing:
            return False

        password_hash = generate_password_hash(Config.DEMO_PASSWORD)
        cur = conn.execute(
            """
            INSERT INTO users (full_name, email, password_hash, college, semester, theme_preference)
            VALUES (?, ?, ?, ?, ?, 'system')
            """,
            (
                "Aarav Sharma (Demo)",
                Config.DEMO_EMAIL.lower(),
                password_hash,
                "Don Bosco Institute of Technology, Bengaluru",
                "5th Semester CSE",
            ),
        )
        user_id = int(cur.lastrowid)
        seed_default_categories(conn, user_id)

        cat_rows = conn.execute(
            "SELECT id, name, kind FROM categories WHERE user_id = ?",
            (user_id,),
        ).fetchall()
        cat_map = {(r["kind"], r["name"]): int(r["id"]) for r in cat_rows}

        # Income transactions (5 realistic fictional entries)
        incomes = [
            (cur_ym, 1, "Pocket money", "Monthly Allowance", 850000, "UPI", "Regular allowance from parents"),
            (cur_ym, 4, "Family support", "Hostel & Mess Support", 550000, "UPI", "Transfer for hostel accommodation"),
            (cur_ym, 8, "Part-time work", "Python Lab Tutoring", 220000, "Cash", "Peer tutoring for first-year students"),
            (prev_ym, 2, "Pocket money", "Monthly Allowance", 850000, "UPI", "Previous month pocket money"),
            (prev_ym, 10, "Scholarship", "State Merit Stipend", 600000, "Debit Card", "Semester academic merit stipend"),
        ]
        for ym, day_n, cat_name, title, paise, method, desc in incomes:
            txn_date = _clamp_day(ym, day_n)
            if txn_date > today.isoformat() and ym == cur_ym:
                txn_date = today.isoformat()
            conn.execute(
                """
                INSERT INTO transactions
                    (user_id, category_id, kind, title, amount_paise, txn_date, payment_method, description)
                VALUES (?, ?, 'income', ?, ?, ?, ?, ?)
                """,
                (user_id, cat_map[("income", cat_name)], title, paise, txn_date, method, desc),
            )

        # Expense transactions (36 realistic student records across current & previous months)
        # Current month expenses total ~ ₹11,880 against ₹14,000 budget (~84.9% -> Amber warning!)
        current_expenses = [
            (_recent_date(today, 0, cur_ym), "Food", "Campus Canteen Lunch", 12000, "UPI", "Meals with project teammates"),
            (_recent_date(today, 0, cur_ym), "Transportation", "BMTC Bus Pass Top-up", 8500, "UPI", "Return trip to Kengeri"),
            (_recent_date(today, 1, cur_ym), "Food", "Filter Coffee & Snacks", 7500, "Cash", "Evening study break"),
            (_recent_date(today, 1, cur_ym), "Education", "Mini Project Spiral Binding", 24000, "Cash", "Draft report printing"),
            (_recent_date(today, 2, cur_ym), "Food", "Bakery Breakfast", 9500, "UPI", "Masala bun and tea"),
            (_recent_date(today, 3, cur_ym), "Entertainment", "Weekend Movie Ticket", 32000, "Debit Card", "Matinee show with friends"),
            (_recent_date(today, 4, cur_ym), "Transportation", "Metro Smart Card Recharge", 25000, "UPI", "Commute card balance"),
            (_recent_date(today, 5, cur_ym), "Food", "South Indian Thali", 15000, "UPI", "Lunch near college"),
            (_recent_date(today, 6, cur_ym), "Medical", "Pharmacy Cold Medicine", 18500, "Cash", "Basic tablets and balm"),
            (_clamp_day(cur_ym, 1), "Hostel / Rent", "Hostel Monthly Fee", 450000, "UPI", "Shared room and utilities"),
            (_clamp_day(cur_ym, 2), "Food", "Monthly Mess Plan", 220000, "UPI", "Weekday mess subscription"),
            (_clamp_day(cur_ym, 3), "Mobile Recharge", "Prepaid 5G Data Plan", 29900, "UPI", "28-day student pack"),
            (_clamp_day(cur_ym, 4), "Education", "Software Engineering Textbook", 65000, "Debit Card", "Prescribed reference book"),
            (_clamp_day(cur_ym, 5), "Transportation", "Auto to Railway Station", 14000, "Cash", "Weekend trip home"),
            (_clamp_day(cur_ym, 6), "Shopping", "USB-C Cable & Mouse Pad", 54900, "Credit Card", "Laptop accessories"),
            (_clamp_day(cur_ym, 8), "Food", "Fruit Juice & Sandwich", 13000, "UPI", "After lab afternoon snack"),
            (_clamp_day(cur_ym, 10), "Education", "Lab Record Notebooks", 26000, "Cash", "Three observation books"),
            (_clamp_day(cur_ym, 12), "Entertainment", "Streaming Plan Share", 19900, "UPI", "Monthly split subscription"),
            (_clamp_day(cur_ym, 14), "Shopping", "Cotton T-Shirt", 69900, "Debit Card", "Casual wear sale"),
            (_clamp_day(cur_ym, 16), "Other", "Laundry & Ironing", 22000, "Cash", "Weekly hostel laundry"),
            (_clamp_day(cur_ym, 18), "Food", "Dosa Dinner Out", 18000, "UPI", "Study group dinner"),
            (_clamp_day(cur_ym, 20), "Medical", "Bandages & First Aid", 12500, "Cash", "Room medical kit"),
        ]

        prev_expenses = [
            (_clamp_day(prev_ym, 1), "Hostel / Rent", "Hostel Monthly Fee", 450000, "UPI", "Monthly hostel rent"),
            (_clamp_day(prev_ym, 2), "Food", "Monthly Mess Plan", 220000, "UPI", "Monthly mess charges"),
            (_clamp_day(prev_ym, 4), "Mobile Recharge", "Prepaid 5G Data Plan", 29900, "UPI", "Monthly data recharge"),
            (_clamp_day(prev_ym, 6), "Education", "DBMS Notes Photocopy", 18000, "Cash", "Module 1-5 printed notes"),
            (_clamp_day(prev_ym, 9), "Transportation", "Metro Card Recharge", 30000, "UPI", "Commute balance"),
            (_clamp_day(prev_ym, 12), "Food", "Pizza Split with Friends", 38000, "UPI", "Post-IA celebration"),
            (_clamp_day(prev_ym, 15), "Shopping", "Backpack Rain Cover", 42000, "Debit Card", "Commute protection"),
            (_clamp_day(prev_ym, 18), "Entertainment", "Badminton Court Booking", 26000, "UPI", "Weekend sports slot"),
            (_clamp_day(prev_ym, 21), "Medical", "Clinic Consultation", 35000, "Cash", "General checkup"),
            (_clamp_day(prev_ym, 24), "Food", "Canteen Snacks & Tea", 14500, "Cash", "Exam prep week"),
            (_clamp_day(prev_ym, 27), "Other", "Haircut & Grooming", 18000, "Cash", "Monthly grooming"),
        ]

        two_ago_expenses = [
            (_clamp_day(two_ago_ym, 1), "Hostel / Rent", "Hostel Monthly Fee", 450000, "UPI", "Hostel accommodation"),
            (_clamp_day(two_ago_ym, 3), "Food", "Monthly Mess Plan", 215000, "UPI", "Mess subscription"),
            (_clamp_day(two_ago_ym, 12), "Education", "Exam Fee Receipt", 125000, "Debit Card", "Semester exam fee"),
        ]

        all_expenses = current_expenses + prev_expenses + two_ago_expenses
        for txn_date, cat_name, title, paise, method, desc in all_expenses:
            if txn_date > today.isoformat():
                txn_date = today.isoformat()
            conn.execute(
                """
                INSERT INTO transactions
                    (user_id, category_id, kind, title, amount_paise, txn_date, payment_method, description)
                VALUES (?, ?, 'expense', ?, ?, ?, ?, ?)
                """,
                (user_id, cat_map[("expense", cat_name)], title, paise, txn_date, method, desc),
            )

        # Monthly budgets for current & previous 2 months
        budgets = [
            (cur_ym, 1400000, "Keep daily canteen and shopping spending under control."),
            (prev_ym, 1300000, "Internal assessment month budget."),
            (two_ago_ym, 1250000, "Regular semester start budget."),
        ]
        for ym, amt_paise, note in budgets:
            conn.execute(
                """
                INSERT INTO budgets (user_id, year_month, amount_paise, notes)
                VALUES (?, ?, ?, ?)
                """,
                (user_id, ym, amt_paise, note),
            )

        # Savings goal + contributions (kept separate from expense transactions)
        target_dt = (today + timedelta(days=95)).isoformat()
        g_cur = conn.execute(
            """
            INSERT INTO savings_goals (user_id, title, target_paise, target_date, status, notes)
            VALUES (?, ?, ?, ?, 'active', ?)
            """,
            (
                user_id,
                "Laptop SSD Upgrade",
                650000,
                target_dt,
                "Saving for a 1TB NVMe SSD for coding and final-year project.",
            ),
        )
        goal_id = int(g_cur.lastrowid)
        contributions = [
            (goal_id, 150000, _clamp_day(prev_ym, 20), "Saved from stipend"),
            (goal_id, 120000, _clamp_day(cur_ym, 5), "Part-time tutoring savings"),
            (goal_id, 80000, _recent_date(today, 2, cur_ym), "Weekly pocket money savings"),
        ]
        for gid, amt, cdate, note in contributions:
            if cdate > today.isoformat():
                cdate = today.isoformat()
            conn.execute(
                """
                INSERT INTO savings_contributions (user_id, goal_id, amount_paise, contribution_date, note)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, gid, amt, cdate, note),
            )

        # Achieved mini goal to demonstrate achieved badge
        conn.execute(
            """
            INSERT INTO savings_goals (user_id, title, target_paise, target_date, status, notes, achieved_at)
            VALUES (?, ?, ?, ?, 'achieved', ?, datetime('now', 'localtime'))
            """,
            (
                user_id,
                "Scientific Calculator",
                120000,
                _clamp_day(prev_ym, 15),
                "Bought Casio fx-991CW for engineering math.",
            ),
        )
        calc_goal = conn.execute(
            "SELECT id FROM savings_goals WHERE user_id = ? AND title = 'Scientific Calculator'",
            (user_id,),
        ).fetchone()
        if calc_goal:
            conn.execute(
                """
                INSERT INTO savings_contributions (user_id, goal_id, amount_paise, contribution_date, note)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, int(calc_goal["id"]), 120000, _clamp_day(prev_ym, 10), "Goal completed"),
            )

        # Generate budget notifications & previous month summary
        sync_budget_notifications(conn, user_id, cur_ym)

        # Initial activity log entries
        log_activity(
            conn,
            user_id,
            "budget_set",
            "budget",
            f"Set monthly budget for {format_month_label(cur_ym)} to {format_inr(1400000)}.",
        )
        log_activity(
            conn,
            user_id,
            "goal_created",
            "savings_goal",
            "Created savings goal 'Laptop SSD Upgrade' with target ₹6,500.00.",
            goal_id,
        )
        log_activity(
            conn,
            user_id,
            "expense_created",
            "transaction",
            "Recorded expense 'Campus Canteen Lunch' (₹120.00).",
        )

        conn.commit()
        return True
    finally:
        conn.close()
