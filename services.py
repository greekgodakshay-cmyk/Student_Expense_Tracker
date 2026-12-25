"""Business logic, validation, formatting, analytics, and helper services.

All monetary values are validated with Python's Decimal module and stored as
integer paise (1 INR = 100 paise) in SQLite to prevent floating-point errors.
"""

from __future__ import annotations

import calendar as py_calendar
import csv
import io
import re
import sqlite3
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Optional

PAYMENT_METHODS = ("Cash", "UPI", "Debit Card", "Credit Card", "Other")

DEFAULT_EXPENSE_CATEGORIES = (
    ("Food", "#E07A5F", "utensils"),
    ("Transportation", "#2E6F95", "bus"),
    ("Education", "#3B82F6", "book"),
    ("Hostel / Rent", "#16856B", "home"),
    ("Shopping", "#8B5CF6", "bag"),
    ("Entertainment", "#D97706", "film"),
    ("Medical", "#DC3545", "heart"),
    ("Mobile Recharge", "#0EA5E9", "phone"),
    ("Other", "#64748B", "tag"),
)

DEFAULT_INCOME_CATEGORIES = (
    ("Pocket money", "#16856B", "wallet"),
    ("Scholarship", "#102A43", "award"),
    ("Part-time work", "#0EA5E9", "briefcase"),
    ("Family support", "#2E6F95", "users"),
    ("Other", "#64748B", "tag"),
)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
YEAR_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
MAX_AMOUNT_PAISE = 10_000_000_000  # Rs. 10,00,00,000 (10 crore upper sanity guard)


# ---------------------------------------------------------------------------
# Currency & Date Formatting / Parsing
# ---------------------------------------------------------------------------

def parse_rupees_to_paise(
    raw_value: Any,
    *,
    allow_zero: bool = False,
    field_label: str = "Amount",
) -> int:
    """Validate a rupee string/number using Decimal and return integer paise."""
    text = str(raw_value if raw_value is not None else "").strip()
    text = text.replace("\u20b9", "").replace(",", "").replace(" ", "")
    if not text:
        raise ValueError(f"{field_label} is required.")

    try:
        dec = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"{field_label} must be a valid number.") from exc

    if not dec.is_finite():
        raise ValueError(f"{field_label} must be a finite number.")

    if dec < 0:
        raise ValueError(f"{field_label} cannot be negative.")

    if not allow_zero and dec == 0:
        raise ValueError(f"{field_label} must be greater than zero.")

    # Reject values with more than two decimal places (sub-paise).
    exponent = dec.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -2:
        raise ValueError(f"{field_label} can have at most 2 decimal places.")

    paise = int((dec * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    if paise > MAX_AMOUNT_PAISE:
        raise ValueError(f"{field_label} exceeds the maximum supported limit.")
    return paise


def paise_to_input_str(paise: Optional[int]) -> str:
    """Convert integer paise to a plain decimal string suitable for form inputs."""
    if paise is None:
        return ""
    value = Decimal(paise) / Decimal(100)
    return f"{value:.2f}"


def _indian_group_digits(digits: str) -> str:
    """Format an integer digit string using Indian numbering (xx,xx,xxx)."""
    if len(digits) <= 3:
        return digits
    last_three = digits[-3:]
    rest = digits[:-3]
    groups = []
    while len(rest) > 2:
        groups.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.append(rest)
    groups.reverse()
    return ",".join(groups) + "," + last_three


def format_inr(paise: Optional[int], show_symbol: bool = True, show_paise: bool = True) -> str:
    """Format integer paise as Indian Rupees (e.g., ₹1,23,456.78)."""
    amount = int(paise or 0)
    sign = "-" if amount < 0 else ""
    abs_paise = abs(amount)
    rupees, rem_paise = divmod(abs_paise, 100)
    grouped = _indian_group_digits(str(rupees))
    symbol = "\u20b9" if show_symbol else ""
    if show_paise:
        return f"{sign}{symbol}{grouped}.{rem_paise:02d}"
    return f"{sign}{symbol}{grouped}"


def format_date_in(iso_date: Optional[str], short_month: bool = False) -> str:
    """Format YYYY-MM-DD into Indian date format (DD-MM-YYYY or DD Mon YYYY)."""
    if not iso_date:
        return "-"
    try:
        dt = date.fromisoformat(str(iso_date)[:10])
    except ValueError:
        return str(iso_date)
    if short_month:
        return dt.strftime("%d %b %Y")
    return dt.strftime("%d-%m-%Y")


def format_datetime_in(iso_ts: Optional[str]) -> str:
    """Format SQLite timestamp string into readable Indian date/time."""
    if not iso_ts:
        return "-"
    raw = str(iso_ts).strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            dt = datetime.strptime(raw[:19], fmt)
            return dt.strftime("%d-%m-%Y, %I:%M %p")
        except ValueError:
            continue
    return raw


def format_month_label(year_month: str) -> str:
    """Convert YYYY-MM into 'December 2026'."""
    if not YEAR_MONTH_RE.match(year_month):
        return year_month
    year, month = int(year_month[:4]), int(year_month[5:7])
    return date(year, month, 1).strftime("%B %Y")


def current_year_month(today: Optional[date] = None) -> str:
    ref = today or date.today()
    return ref.strftime("%Y-%m")


def shift_year_month(year_month: str, delta_months: int) -> str:
    """Shift a YYYY-MM string by delta_months."""
    year, month = int(year_month[:4]), int(year_month[5:7])
    total = year * 12 + (month - 1) + delta_months
    new_year, new_month_idx = divmod(total, 12)
    return f"{new_year:04d}-{new_month_idx + 1:02d}"


def month_date_bounds(year_month: str) -> tuple[str, str]:
    """Return inclusive (first_day_iso, last_day_iso) for a YYYY-MM string."""
    year, month = int(year_month[:4]), int(year_month[5:7])
    last_day = py_calendar.monthrange(year, month)[1]
    return f"{year:04d}-{month:02d}-01", f"{year:04d}-{month:02d}-{last_day:02d}"


def normalize_year_month(raw: Optional[str], fallback: Optional[str] = None) -> str:
    val = (raw or "").strip()
    if YEAR_MONTH_RE.match(val):
        return val
    return fallback or current_year_month()


def parse_iso_date(raw: Optional[str], field_label: str = "Date") -> str:
    text = (raw or "").strip()
    if not text:
        raise ValueError(f"{field_label} is required.")
    try:
        parsed = date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"{field_label} must be a valid date (YYYY-MM-DD).") from exc
    return parsed.isoformat()


def validate_email(raw: Optional[str]) -> str:
    email = (raw or "").strip().lower()
    if not email or not EMAIL_RE.match(email):
        raise ValueError("Please enter a valid email address.")
    if len(email) > 160:
        raise ValueError("Email address is too long.")
    return email


# ---------------------------------------------------------------------------
# User Setup & Activity Logging
# ---------------------------------------------------------------------------

def seed_default_categories(conn: sqlite3.Connection, user_id: int) -> None:
    """Create default expense and income categories for a newly registered user."""
    for name, color, icon in DEFAULT_EXPENSE_CATEGORIES:
        conn.execute(
            """
            INSERT OR IGNORE INTO categories (user_id, name, kind, color, icon, is_default)
            VALUES (?, ?, 'expense', ?, ?, 1)
            """,
            (user_id, name, color, icon),
        )
    for name, color, icon in DEFAULT_INCOME_CATEGORIES:
        conn.execute(
            """
            INSERT OR IGNORE INTO categories (user_id, name, kind, color, icon, is_default)
            VALUES (?, ?, 'income', ?, ?, 1)
            """,
            (user_id, name, color, icon),
        )


def log_activity(
    conn: sqlite3.Connection,
    user_id: int,
    action: str,
    entity_type: str,
    summary: str,
    entity_id: Optional[int] = None,
) -> None:
    """Record a user-specific activity entry."""
    conn.execute(
        """
        INSERT INTO activity_logs (user_id, action, entity_type, entity_id, summary)
        VALUES (?, ?, ?, ?, ?)
        """,
        (user_id, action, entity_type, entity_id, summary.strip()[:260]),
    )


# ---------------------------------------------------------------------------
# Budget & Notifications
# ---------------------------------------------------------------------------

def compute_budget_metrics(budget_paise: Optional[int], expense_paise: int) -> dict[str, Any]:
    """Compute budget utilization percentage, remaining paise, and status."""
    expense = int(expense_paise or 0)
    if budget_paise is None:
        return {
            "has_budget": False,
            "budget_paise": 0,
            "expense_paise": expense,
            "remaining_budget_paise": 0,
            "percent": 0.0,
            "bar_percent": 0.0,
            "status_code": "unset",
            "status_label": "No budget set",
            "badge_class": "neutral",
        }

    budget = int(budget_paise)
    remaining = budget - expense
    if budget == 0:
        if expense == 0:
            return {
                "has_budget": True,
                "budget_paise": 0,
                "expense_paise": 0,
                "remaining_budget_paise": 0,
                "percent": 0.0,
                "bar_percent": 0.0,
                "status_code": "zero",
                "status_label": "Zero budget set",
                "badge_class": "neutral",
            }
        return {
            "has_budget": True,
            "budget_paise": 0,
            "expense_paise": expense,
            "remaining_budget_paise": -expense,
            "percent": 100.0,
            "bar_percent": 100.0,
            "status_code": "exceeded",
            "status_label": "Budget exceeded",
            "badge_class": "danger",
        }

    percent = float((Decimal(expense) * Decimal(100)) / Decimal(budget))
    if percent < 70.0:
        status_code, label, badge = "safe", "Within budget", "success"
    elif percent < 90.0:
        status_code, label, badge = "warning", "Approaching limit", "warning"
    elif percent <= 100.0:
        status_code, label, badge = "danger", "Near budget limit", "danger"
    else:
        status_code, label, badge = "exceeded", "Budget exceeded", "danger"

    return {
        "has_budget": True,
        "budget_paise": budget,
        "expense_paise": expense,
        "remaining_budget_paise": remaining,
        "percent": round(percent, 1),
        "bar_percent": round(min(percent, 100.0), 1),
        "status_code": status_code,
        "status_label": label,
        "badge_class": badge,
    }


def _insert_notification_once(
    conn: sqlite3.Connection,
    user_id: int,
    notif_key: str,
    level: str,
    title: str,
    message: str,
) -> bool:
    cur = conn.execute(
        """
        INSERT OR IGNORE INTO notifications (user_id, notif_key, level, title, message)
        VALUES (?, ?, ?, ?, ?)
        """,
        (user_id, notif_key, level, title, message),
    )
    return cur.rowcount > 0


def sync_budget_notifications(
    conn: sqlite3.Connection,
    user_id: int,
    year_month: Optional[str] = None,
) -> None:
    """Create local notifications when budget crosses 70%, 90%, 100%, and for monthly summary."""
    ym = normalize_year_month(year_month)
    start_date, end_date = month_date_bounds(ym)
    month_name = format_month_label(ym)

    budget_row = conn.execute(
        "SELECT amount_paise FROM budgets WHERE user_id = ? AND year_month = ?",
        (user_id, ym),
    ).fetchone()

    totals = conn.execute(
        """
        SELECT
            COALESCE(SUM(CASE WHEN kind = 'expense' THEN amount_paise ELSE 0 END), 0) AS expense_paise,
            COALESCE(SUM(CASE WHEN kind = 'income' THEN amount_paise ELSE 0 END), 0) AS income_paise,
            COUNT(*) AS txn_count
        FROM transactions
        WHERE user_id = ? AND txn_date BETWEEN ? AND ?
        """,
        (user_id, start_date, end_date),
    ).fetchone()

    expense_paise = int(totals["expense_paise"])
    budget_paise = int(budget_row["amount_paise"]) if budget_row else None
    metrics = compute_budget_metrics(budget_paise, expense_paise)

    if budget_row and budget_paise is not None:
        if budget_paise > 0 and metrics["percent"] >= 70.0:
            _insert_notification_once(
                conn,
                user_id,
                f"budget_70_{ym}_{budget_paise}",
                "warning",
                f"70% budget reached ({month_name})",
                f"You have spent {format_inr(expense_paise)} of your {format_inr(budget_paise)} budget ({metrics['percent']:.1f}%).",
            )
        if budget_paise > 0 and metrics["percent"] >= 90.0:
            _insert_notification_once(
                conn,
                user_id,
                f"budget_90_{ym}_{budget_paise}",
                "danger",
                f"90% budget reached ({month_name})",
                f"Warning: {metrics['percent']:.1f}% of your {month_name} budget is used. Remaining: {format_inr(max(0, metrics['remaining_budget_paise']))}.",
            )
        if metrics["status_code"] == "exceeded":
            over_paise = max(0, expense_paise - budget_paise)
            _insert_notification_once(
                conn,
                user_id,
                f"budget_exceeded_{ym}_{budget_paise}",
                "danger",
                f"Budget exceeded ({month_name})",
                f"Your {month_name} expenses ({format_inr(expense_paise)}) exceeded your budget by {format_inr(over_paise)}.",
            )

    # Generate previous month summary notification if transactions exist for last month.
    prev_ym = shift_year_month(current_year_month(), -1)
    p_start, p_end = month_date_bounds(prev_ym)
    prev_totals = conn.execute(
        """
        SELECT
            COALESCE(SUM(CASE WHEN kind = 'expense' THEN amount_paise ELSE 0 END), 0) AS expense_paise,
            COALESCE(SUM(CASE WHEN kind = 'income' THEN amount_paise ELSE 0 END), 0) AS income_paise,
            COUNT(*) AS txn_count
        FROM transactions
        WHERE user_id = ? AND txn_date BETWEEN ? AND ?
        """,
        (user_id, p_start, p_end),
    ).fetchone()
    if int(prev_totals["txn_count"]) > 0:
        prev_label = format_month_label(prev_ym)
        prev_bal = int(prev_totals["income_paise"]) - int(prev_totals["expense_paise"])
        _insert_notification_once(
            conn,
            user_id,
            f"monthly_summary_{prev_ym}",
            "info",
            f"Monthly summary: {prev_label}",
            f"Income: {format_inr(prev_totals['income_paise'])} | Expenses: {format_inr(prev_totals['expense_paise'])} | Balance: {format_inr(prev_bal)}.",
        )


def get_unread_notification_count(conn: sqlite3.Connection, user_id: int) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS cnt FROM notifications WHERE user_id = ? AND is_read = 0",
        (user_id,),
    ).fetchone()
    return int(row["cnt"]) if row else 0


# ---------------------------------------------------------------------------
# Summaries & Analytics
# ---------------------------------------------------------------------------

def get_monthly_summary(
    conn: sqlite3.Connection,
    user_id: int,
    year_month: str,
    today: Optional[date] = None,
) -> dict[str, Any]:
    """Return financial KPI summary for a specific month."""
    ym = normalize_year_month(year_month)
    start_date, end_date = month_date_bounds(ym)
    today_iso = (today or date.today()).isoformat()

    totals = conn.execute(
        """
        SELECT
            COALESCE(SUM(CASE WHEN kind = 'income' THEN amount_paise ELSE 0 END), 0) AS income_paise,
            COALESCE(SUM(CASE WHEN kind = 'expense' THEN amount_paise ELSE 0 END), 0) AS expense_paise,
            COUNT(*) AS txn_count,
            COALESCE(SUM(CASE WHEN kind = 'expense' THEN 1 ELSE 0 END), 0) AS expense_count,
            COALESCE(SUM(CASE WHEN kind = 'income' THEN 1 ELSE 0 END), 0) AS income_count
        FROM transactions
        WHERE user_id = ? AND txn_date BETWEEN ? AND ?
        """,
        (user_id, start_date, end_date),
    ).fetchone()

    today_row = conn.execute(
        """
        SELECT COALESCE(SUM(amount_paise), 0) AS today_expense_paise
        FROM transactions
        WHERE user_id = ? AND kind = 'expense' AND txn_date = ?
        """,
        (user_id, today_iso),
    ).fetchone()

    budget_row = conn.execute(
        "SELECT id, amount_paise, notes FROM budgets WHERE user_id = ? AND year_month = ?",
        (user_id, ym),
    ).fetchone()

    top_cat = conn.execute(
        """
        SELECT c.name AS category_name, c.color, SUM(t.amount_paise) AS total_paise, COUNT(*) AS txn_count
        FROM transactions t
        JOIN categories c ON c.id = t.category_id
        WHERE t.user_id = ? AND t.kind = 'expense' AND t.txn_date BETWEEN ? AND ?
        GROUP BY c.id, c.name, c.color
        ORDER BY total_paise DESC
        LIMIT 1
        """,
        (user_id, start_date, end_date),
    ).fetchone()

    income_paise = int(totals["income_paise"])
    expense_paise = int(totals["expense_paise"])
    budget_paise = int(budget_row["amount_paise"]) if budget_row else None
    budget_info = compute_budget_metrics(budget_paise, expense_paise)

    return {
        "year_month": ym,
        "month_label": format_month_label(ym),
        "start_date": start_date,
        "end_date": end_date,
        "income_paise": income_paise,
        "expense_paise": expense_paise,
        "balance_paise": income_paise - expense_paise,
        "today_expense_paise": int(today_row["today_expense_paise"]),
        "today_iso": today_iso,
        "txn_count": int(totals["txn_count"]),
        "expense_count": int(totals["expense_count"]),
        "income_count": int(totals["income_count"]),
        "budget_paise": budget_info["budget_paise"],
        "has_budget": budget_info["has_budget"],
        "remaining_budget_paise": budget_info["remaining_budget_paise"],
        "budget_percent": budget_info["percent"],
        "budget_bar_percent": budget_info["bar_percent"],
        "budget_status": budget_info["status_label"],
        "budget_status_code": budget_info["status_code"],
        "budget_badge_class": budget_info["badge_class"],
        "budget_notes": budget_row["notes"] if budget_row else "",
        "top_category": dict(top_cat) if top_cat else None,
    }


def get_category_breakdown(
    conn: sqlite3.Connection,
    user_id: int,
    year_month: str,
    kind: str = "expense",
) -> list[dict[str, Any]]:
    """Return category totals and percentage shares for a month."""
    start_date, end_date = month_date_bounds(year_month)
    rows = conn.execute(
        """
        SELECT
            c.id AS category_id,
            c.name AS category_name,
            c.color AS color,
            SUM(t.amount_paise) AS total_paise,
            COUNT(*) AS txn_count
        FROM transactions t
        JOIN categories c ON c.id = t.category_id
        WHERE t.user_id = ? AND t.kind = ? AND t.txn_date BETWEEN ? AND ?
        GROUP BY c.id, c.name, c.color
        ORDER BY total_paise DESC, c.name ASC
        """,
        (user_id, kind, start_date, end_date),
    ).fetchall()

    grand_total = sum(int(r["total_paise"]) for r in rows)
    result = []
    for r in rows:
        amt = int(r["total_paise"])
        pct = round((amt * 100.0) / grand_total, 1) if grand_total > 0 else 0.0
        result.append(
            {
                "category_id": int(r["category_id"]),
                "category_name": r["category_name"],
                "color": r["color"],
                "total_paise": amt,
                "txn_count": int(r["txn_count"]),
                "percent": pct,
            }
        )
    return result


def get_analytics_payload(
    conn: sqlite3.Connection,
    user_id: int,
    year_month: str,
    today: Optional[date] = None,
) -> dict[str, Any]:
    """Assemble real SQLite analytics data for charts and summary cards."""
    ref_today = today or date.today()
    ym = normalize_year_month(year_month, current_year_month(ref_today))
    summary = get_monthly_summary(conn, user_id, ym, today=ref_today)
    category_rows = get_category_breakdown(conn, user_id, ym, kind="expense")
    income_category_rows = get_category_breakdown(conn, user_id, ym, kind="income")

    # Last 6 months trend ending at selected month
    monthly_series = []
    for offset in range(-5, 1):
        m_ym = shift_year_month(ym, offset)
        s_date, e_date = month_date_bounds(m_ym)
        row = conn.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN kind = 'expense' THEN amount_paise ELSE 0 END), 0) AS expense_paise,
                COALESCE(SUM(CASE WHEN kind = 'income' THEN amount_paise ELSE 0 END), 0) AS income_paise
            FROM transactions
            WHERE user_id = ? AND txn_date BETWEEN ? AND ?
            """,
            (user_id, s_date, e_date),
        ).fetchone()
        b_row = conn.execute(
            "SELECT amount_paise FROM budgets WHERE user_id = ? AND year_month = ?",
            (user_id, m_ym),
        ).fetchone()
        yr, mo = int(m_ym[:4]), int(m_ym[5:7])
        monthly_series.append(
            {
                "year_month": m_ym,
                "label": date(yr, mo, 1).strftime("%b %y"),
                "expense_paise": int(row["expense_paise"]),
                "income_paise": int(row["income_paise"]),
                "budget_paise": int(b_row["amount_paise"]) if b_row else 0,
            }
        )

    # Last 7 days daily expenditure (relative to ref_today)
    last_7_days = []
    seven_start = (ref_today - timedelta(days=6)).isoformat()
    daily_rows = conn.execute(
        """
        SELECT txn_date, COALESCE(SUM(amount_paise), 0) AS total_paise
        FROM transactions
        WHERE user_id = ? AND kind = 'expense' AND txn_date BETWEEN ? AND ?
        GROUP BY txn_date
        """,
        (user_id, seven_start, ref_today.isoformat()),
    ).fetchall()
    daily_map = {r["txn_date"]: int(r["total_paise"]) for r in daily_rows}
    for d_off in range(6, -1, -1):
        d_obj = ref_today - timedelta(days=d_off)
        iso = d_obj.isoformat()
        last_7_days.append(
            {
                "iso": iso,
                "label": d_obj.strftime("%d %b"),
                "weekday": d_obj.strftime("%a"),
                "expense_paise": daily_map.get(iso, 0),
            }
        )

    # Highest single expense transaction for the month
    highest_txn = conn.execute(
        """
        SELECT t.*, c.name AS category_name, c.color AS category_color
        FROM transactions t
        JOIN categories c ON c.id = t.category_id
        WHERE t.user_id = ? AND t.kind = 'expense' AND t.txn_date BETWEEN ? AND ?
        ORDER BY t.amount_paise DESC, t.txn_date DESC
        LIMIT 1
        """,
        (user_id, summary["start_date"], summary["end_date"]),
    ).fetchone()

    # Savings goals summary
    savings_row = conn.execute(
        """
        SELECT
            COUNT(*) AS goal_count,
            COALESCE(SUM(CASE WHEN status = 'achieved' THEN 1 ELSE 0 END), 0) AS achieved_count,
            COALESCE(SUM(target_paise), 0) AS total_target_paise
        FROM savings_goals
        WHERE user_id = ?
        """,
        (user_id,),
    ).fetchone()
    contrib_row = conn.execute(
        """
        SELECT COALESCE(SUM(amount_paise), 0) AS total_saved_paise
        FROM savings_contributions
        WHERE user_id = ?
        """,
        (user_id,),
    ).fetchone()
    month_contrib_row = conn.execute(
        """
        SELECT COALESCE(SUM(amount_paise), 0) AS month_saved_paise
        FROM savings_contributions
        WHERE user_id = ? AND contribution_date BETWEEN ? AND ?
        """,
        (user_id, summary["start_date"], summary["end_date"]),
    ).fetchone()

    total_target = int(savings_row["total_target_paise"])
    total_saved = int(contrib_row["total_saved_paise"])
    savings_pct = round(min((total_saved * 100.0) / total_target, 100.0), 1) if total_target > 0 else 0.0

    # Payment method breakdown for the month
    payment_rows = conn.execute(
        """
        SELECT payment_method, SUM(amount_paise) AS total_paise, COUNT(*) AS txn_count
        FROM transactions
        WHERE user_id = ? AND kind = 'expense' AND txn_date BETWEEN ? AND ?
        GROUP BY payment_method
        ORDER BY total_paise DESC
        """,
        (user_id, summary["start_date"], summary["end_date"]),
    ).fetchall()

    return {
        "summary": summary,
        "categories": category_rows,
        "income_categories": income_category_rows,
        "monthly_series": monthly_series,
        "last_7_days": last_7_days,
        "highest_expense": dict(highest_txn) if highest_txn else None,
        "payment_methods": [dict(r) for r in payment_rows],
        "savings": {
            "goal_count": int(savings_row["goal_count"]),
            "achieved_count": int(savings_row["achieved_count"]),
            "total_target_paise": total_target,
            "total_saved_paise": total_saved,
            "month_saved_paise": int(month_contrib_row["month_saved_paise"]),
            "percent": savings_pct,
        },
    }


def get_calendar_grid(
    conn: sqlite3.Connection,
    user_id: int,
    year_month: str,
    today: Optional[date] = None,
) -> dict[str, Any]:
    """Build a Sunday-first calendar grid with daily income and expense totals."""
    ref_today = today or date.today()
    ym = normalize_year_month(year_month, current_year_month(ref_today))
    year, month = int(ym[:4]), int(ym[5:7])
    start_date, end_date = month_date_bounds(ym)

    rows = conn.execute(
        """
        SELECT
            txn_date,
            COALESCE(SUM(CASE WHEN kind = 'expense' THEN amount_paise ELSE 0 END), 0) AS expense_paise,
            COALESCE(SUM(CASE WHEN kind = 'income' THEN amount_paise ELSE 0 END), 0) AS income_paise,
            COUNT(*) AS txn_count
        FROM transactions
        WHERE user_id = ? AND txn_date BETWEEN ? AND ?
        GROUP BY txn_date
        """,
        (user_id, start_date, end_date),
    ).fetchall()
    day_totals = {r["txn_date"]: dict(r) for r in rows}

    cal = py_calendar.Calendar(firstweekday=6)  # Sunday first
    weeks = []
    for week in cal.monthdatescalendar(year, month):
        week_cells = []
        for d_obj in week:
            iso = d_obj.isoformat()
            info = day_totals.get(iso)
            week_cells.append(
                {
                    "iso": iso,
                    "day": d_obj.day,
                    "in_month": d_obj.month == month,
                    "is_today": d_obj == ref_today,
                    "expense_paise": int(info["expense_paise"]) if info else 0,
                    "income_paise": int(info["income_paise"]) if info else 0,
                    "txn_count": int(info["txn_count"]) if info else 0,
                }
            )
        weeks.append(week_cells)

    return {
        "year_month": ym,
        "month_label": format_month_label(ym),
        "prev_month": shift_year_month(ym, -1),
        "next_month": shift_year_month(ym, 1),
        "today_iso": ref_today.isoformat(),
        "today_month": current_year_month(ref_today),
        "weeks": weeks,
    }


def query_transactions(
    conn: sqlite3.Connection,
    user_id: int,
    *,
    search: str = "",
    kind: str = "",
    category_id: str = "",
    payment_method: str = "",
    date_from: str = "",
    date_to: str = "",
    min_amount: str = "",
    max_amount: str = "",
    sort: str = "newest",
    limit: Optional[int] = None,
) -> tuple[list[dict[str, Any]], int, int]:
    """Filter and sort transactions with parameterized SQL queries.

    Returns (rows, total_income_paise, total_expense_paise).
    """
    clauses = ["t.user_id = ?"]
    params: list[Any] = [user_id]

    clean_search = search.strip()
    if clean_search:
        clauses.append("(t.title LIKE ? OR t.description LIKE ? OR c.name LIKE ?)")
        like = f"%{clean_search}%"
        params.extend([like, like, like])

    if kind in ("expense", "income"):
        clauses.append("t.kind = ?")
        params.append(kind)

    if category_id.isdigit():
        clauses.append("t.category_id = ?")
        params.append(int(category_id))

    if payment_method in PAYMENT_METHODS:
        clauses.append("t.payment_method = ?")
        params.append(payment_method)

    if date_from:
        try:
            iso_from = parse_iso_date(date_from)
            clauses.append("t.txn_date >= ?")
            params.append(iso_from)
        except ValueError:
            pass

    if date_to:
        try:
            iso_to = parse_iso_date(date_to)
            clauses.append("t.txn_date <= ?")
            params.append(iso_to)
        except ValueError:
            pass

    if min_amount.strip():
        try:
            min_p = parse_rupees_to_paise(min_amount, allow_zero=True)
            clauses.append("t.amount_paise >= ?")
            params.append(min_p)
        except ValueError:
            pass

    if max_amount.strip():
        try:
            max_p = parse_rupees_to_paise(max_amount, allow_zero=True)
            clauses.append("t.amount_paise <= ?")
            params.append(max_p)
        except ValueError:
            pass

    order_map = {
        "newest": "t.txn_date DESC, t.id DESC",
        "oldest": "t.txn_date ASC, t.id ASC",
        "highest": "t.amount_paise DESC, t.txn_date DESC",
        "lowest": "t.amount_paise ASC, t.txn_date DESC",
    }
    order_sql = order_map.get(sort, order_map["newest"])

    where_sql = " AND ".join(clauses)
    limit_sql = f" LIMIT {int(limit)}" if limit is not None else ""

    rows = conn.execute(
        f"""
        SELECT
            t.*,
            c.name AS category_name,
            c.color AS category_color,
            c.icon AS category_icon
        FROM transactions t
        JOIN categories c ON c.id = t.category_id
        WHERE {where_sql}
        ORDER BY {order_sql}
        {limit_sql}
        """,
        params,
    ).fetchall()

    items = [dict(r) for r in rows]
    total_income = sum(int(i["amount_paise"]) for i in items if i["kind"] == "income")
    total_expense = sum(int(i["amount_paise"]) for i in items if i["kind"] == "expense")
    return items, total_income, total_expense


def _csv_safe_cell(value: Any) -> str:
    """Guard against spreadsheet formula injection on text cells."""
    text = str(value if value is not None else "")
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def build_monthly_csv(
    month_label: str,
    summary: dict[str, Any],
    category_rows: list[dict[str, Any]],
    transactions: list[dict[str, Any]],
) -> str:
    """Generate a UTF-8 CSV report with summary, category totals, and transactions."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)

    writer.writerow(["Student Expense Tracker - Monthly Financial Report"])
    writer.writerow(["Period", month_label])
    writer.writerow([])
    writer.writerow(["Summary Metric", "Amount (INR)"])
    writer.writerow(["Total Income", paise_to_input_str(summary["income_paise"])])
    writer.writerow(["Total Expenses", paise_to_input_str(summary["expense_paise"])])
    writer.writerow(["Remaining Balance", paise_to_input_str(summary["balance_paise"])])
    writer.writerow(["Monthly Budget", paise_to_input_str(summary["budget_paise"])])
    writer.writerow(["Remaining Budget", paise_to_input_str(summary["remaining_budget_paise"])])
    writer.writerow(["Budget Utilization (%)", f"{summary['budget_percent']:.1f}"])
    writer.writerow(["Budget Status", summary["budget_status"]])
    writer.writerow([])

    writer.writerow(["Category Breakdown (Expenses)"])
    writer.writerow(["Category", "Transactions", "Share (%)", "Amount (INR)"])
    for row in category_rows:
        writer.writerow(
            [
                _csv_safe_cell(row["category_name"]),
                row["txn_count"],
                f"{row['percent']:.1f}",
                paise_to_input_str(row["total_paise"]),
            ]
        )
    writer.writerow([])

    writer.writerow(["Transaction Ledger"])
    writer.writerow(["Date", "Title", "Type", "Category", "Payment Method", "Amount (INR)", "Description"])
    for t in transactions:
        writer.writerow(
            [
                format_date_in(t["txn_date"]),
                _csv_safe_cell(t["title"]),
                t["kind"].title(),
                _csv_safe_cell(t["category_name"]),
                _csv_safe_cell(t["payment_method"]),
                paise_to_input_str(t["amount_paise"]),
                _csv_safe_cell(t["description"]),
            ]
        )

    return "\ufeff" + buffer.getvalue()
