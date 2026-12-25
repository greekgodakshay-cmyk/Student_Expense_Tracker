"""Automated pytest suite for Student Expense & Budget Tracker.

All tests execute against isolated temporary SQLite databases so no real
or demonstration database is ever modified.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date
from pathlib import Path

import pytest

from app import create_app
from config import Config
from database import get_connection
from seed_demo import seed_demo_data
from services import (
    compute_budget_metrics,
    current_year_month,
    format_date_in,
    format_inr,
    parse_rupees_to_paise,
)


def _extract_csrf(html_bytes: bytes) -> str:
    text = html_bytes.decode("utf-8", errors="ignore")
    match = re.search(r'name="_csrf_token"\s+value="([^"]+)"', text)
    if match:
        return match.group(1)
    match = re.search(r'meta\s+name="csrf-token"\s+content="([^"]+)"', text)
    return match.group(1) if match else ""


@pytest.fixture
def temp_db(tmp_path: Path) -> str:
    return str(tmp_path / "test_expense.db")


@pytest.fixture
def app(temp_db: str):
    application = create_app(
        {
            "TESTING": True,
            "DATABASE_PATH": temp_db,
            "SEED_DEMO": False,
            "SECRET_KEY": "test-secret-key-for-pytest-only-do-not-use-prod",
            "CSRF_ENABLED": True,
        }
    )
    return application


@pytest.fixture
def client(app):
    return app.test_client()


def _register_user(client, name="Riya Verma", email="riya@example.com", password="Password@123"):
    page = client.get("/register")
    token = _extract_csrf(page.data)
    return client.post(
        "/register",
        data={
            "_csrf_token": token,
            "full_name": name,
            "email": email,
            "password": password,
            "confirm_password": password,
            "college": "DBIT Bengaluru",
            "semester": "5th Sem CSE",
        },
        follow_redirects=True,
    )


def _login_user(client, email, password):
    page = client.get("/login")
    token = _extract_csrf(page.data)
    return client.post(
        "/login",
        data={"_csrf_token": token, "email": email, "password": password},
        follow_redirects=True,
    )


def _get_category_id(db_path: str, email: str, name: str, kind: str = "expense") -> int:
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT c.id FROM categories c
            JOIN users u ON u.id = c.user_id
            WHERE lower(u.email) = lower(?) AND c.name = ? AND c.kind = ?
            """,
            (email, name, kind),
        ).fetchone()
        assert row is not None, f"Category {name} ({kind}) missing for {email}"
        return int(row["id"])
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Currency & Budget Pure Unit Tests
# ---------------------------------------------------------------------------

def test_currency_precision_and_validation():
    assert parse_rupees_to_paise("19.99") == 1999
    assert parse_rupees_to_paise("₹1,234.50") == 123450
    assert parse_rupees_to_paise("0", allow_zero=True) == 0
    assert parse_rupees_to_paise("0.10") + parse_rupees_to_paise("0.20") == 30

    assert format_inr(12345678) == "₹1,23,456.78"
    assert format_inr(-50050) == "-₹500.50"
    assert format_date_in("2026-12-25") == "25-12-2026"

    for bad in ("", "-10", "abc", "12.345", "NaN", "Infinity"):
        with pytest.raises(ValueError):
            parse_rupees_to_paise(bad, allow_zero=True)

    with pytest.raises(ValueError):
        parse_rupees_to_paise("0", allow_zero=False)


def test_budget_thresholds_and_edge_cases():
    assert compute_budget_metrics(None, 5000)["status_code"] == "unset"
    assert compute_budget_metrics(0, 0)["status_code"] == "zero"
    assert compute_budget_metrics(0, 100)["status_code"] == "exceeded"
    assert compute_budget_metrics(100000, 69999)["status_code"] == "safe"
    assert compute_budget_metrics(100000, 70000)["status_code"] == "warning"
    assert compute_budget_metrics(100000, 89999)["status_code"] == "warning"
    assert compute_budget_metrics(100000, 90000)["status_code"] == "danger"
    assert compute_budget_metrics(100000, 100000)["status_code"] == "danger"
    assert compute_budget_metrics(100000, 100001)["status_code"] == "exceeded"


# ---------------------------------------------------------------------------
# Authentication, Session, CSRF & Empty Dashboard
# ---------------------------------------------------------------------------

def test_auth_protection_and_csrf(client):
    # Protected pages redirect to login
    for path in ("/dashboard", "/transactions", "/budgets", "/categories", "/analytics", "/calendar", "/savings", "/reports"):
        resp = client.get(path)
        assert resp.status_code == 302
        assert "/login" in resp.headers["Location"]

    # CSRF failure on POST without token
    bad = client.post("/login", data={"email": "a@b.com", "password": "secret"})
    assert bad.status_code == 400


def test_registration_duplicate_login_logout_and_empty_dashboard(client):
    resp = _register_user(client)
    assert resp.status_code == 200
    assert b"No transactions yet" in resp.data  # Empty dashboard handled cleanly
    assert b"Not set" in resp.data

    # Logout
    token = _extract_csrf(resp.data)
    out = client.post("/logout", data={"_csrf_token": token}, follow_redirects=True)
    assert b"logged out" in out.data.lower()

    # Duplicate email blocked
    dup = _register_user(client, name="Another Riya", email="RIYA@example.com")
    assert b"already exists" in dup.data.lower()

    # Invalid password rejected
    bad = _login_user(client, "riya@example.com", "WrongPass@123")
    assert b"invalid email address or password" in bad.data.lower()

    # Valid login succeeds
    ok = _login_user(client, "riya@example.com", "Password@123")
    assert b"Welcome" in ok.data


# ---------------------------------------------------------------------------
# Expense/Income CRUD, Precision, Categories, Budget, Filter, Analytics
# ---------------------------------------------------------------------------

def test_expense_income_crud_and_persistence(app, client, temp_db):
    _register_user(client)
    food_id = _get_category_id(temp_db, "riya@example.com", "Food", "expense")
    pocket_id = _get_category_id(temp_db, "riya@example.com", "Pocket money", "income")

    token = _extract_csrf(client.get("/transactions/new").data)
    today_iso = date.today().isoformat()

    # Reject negative amount
    neg = client.post(
        "/transactions/new",
        data={
            "_csrf_token": token,
            "kind": "expense",
            "title": "Bad Entry",
            "amount": "-50.00",
            "category_id": str(food_id),
            "txn_date": today_iso,
            "payment_method": "UPI",
        },
        follow_redirects=True,
    )
    assert b"cannot be negative" in neg.data.lower()

    # Add income
    client.post(
        "/transactions/new",
        data={
            "_csrf_token": token,
            "kind": "income",
            "title": "Monthly Allowance",
            "amount": "5000.00",
            "category_id": str(pocket_id),
            "txn_date": today_iso,
            "payment_method": "UPI",
        },
        follow_redirects=True,
    )

    # Add exact paise expenses (0.10 + 0.20 + 125.70 = 126.00)
    for title, amt in (("Tea", "10.10"), ("Bun", "20.20"), ("Thali", "125.70")):
        client.post(
            "/transactions/new",
            data={
                "_csrf_token": token,
                "kind": "expense",
                "title": title,
                "amount": amt,
                "category_id": str(food_id),
                "txn_date": today_iso,
                "payment_method": "Cash" if title == "Tea" else "UPI",
            },
            follow_redirects=True,
        )

    dash = client.get("/dashboard")
    assert "₹5,000.00".encode("utf-8") in dash.data
    assert "₹156.00".encode("utf-8") in dash.data
    assert "₹4,844.00".encode("utf-8") in dash.data

    # Edit Tea -> 15.00
    conn = get_connection(temp_db)
    tea_id = conn.execute("SELECT id FROM transactions WHERE title = 'Tea'").fetchone()["id"]
    conn.close()

    detail = client.get(f"/api/transactions/{tea_id}")
    assert detail.status_code == 200
    assert detail.get_json()["amount_paise"] == 1010

    client.post(
        f"/transactions/{tea_id}/edit",
        data={
            "_csrf_token": token,
            "kind": "expense",
            "title": "Masala Tea",
            "amount": "15.00",
            "category_id": str(food_id),
            "txn_date": today_iso,
            "payment_method": "Cash",
        },
        follow_redirects=True,
    )

    # Search & filter
    filtered = client.get("/transactions?q=Masala&payment_method=Cash&sort=highest")
    assert b"Masala Tea" in filtered.data
    assert b"Thali" not in filtered.data

    # Delete Masala Tea
    client.post(f"/transactions/{tea_id}/delete", data={"_csrf_token": token}, follow_redirects=True)
    after = client.get("/dashboard")
    assert "₹145.90".encode("utf-8") in after.data

    # Verify DB persistence via a fresh Flask app instance
    app2 = create_app({"TESTING": True, "DATABASE_PATH": temp_db, "SEED_DEMO": False, "SECRET_KEY": "other-key"})
    client2 = app2.test_client()
    _login_user(client2, "riya@example.com", "Password@123")
    assert "₹145.90".encode("utf-8") in client2.get("/dashboard").data


def test_categories_duplicate_and_in_use_protection(client, temp_db):
    _register_user(client)
    token = _extract_csrf(client.get("/categories").data)

    # Duplicate default category rejected
    dup = client.post(
        "/categories",
        data={"_csrf_token": token, "name": "food", "kind": "expense", "color": "#16856B"},
        follow_redirects=True,
    )
    assert b"already exists" in dup.data.lower()

    # Create custom category
    ok = client.post(
        "/categories",
        data={"_csrf_token": token, "name": "Lab Printing", "kind": "expense", "color": "#102A43"},
        follow_redirects=True,
    )
    assert b"Lab Printing" in ok.data

    cat_id = _get_category_id(temp_db, "riya@example.com", "Lab Printing", "expense")

    # Reference it with a transaction
    client.post(
        "/transactions/new",
        data={
            "_csrf_token": token,
            "kind": "expense",
            "title": "Record Print",
            "amount": "90.00",
            "category_id": str(cat_id),
            "txn_date": date.today().isoformat(),
            "payment_method": "UPI",
        },
        follow_redirects=True,
    )

    # Deleting a referenced category is safely prevented
    blocked = client.post(f"/categories/{cat_id}/delete", data={"_csrf_token": token}, follow_redirects=True)
    assert b"cannot delete" in blocked.data.lower()


def test_budget_notifications_savings_calendar_analytics_and_reports(client, temp_db):
    _register_user(client)
    food_id = _get_category_id(temp_db, "riya@example.com", "Food", "expense")
    ym = current_year_month()
    today_iso = date.today().isoformat()
    token = _extract_csrf(client.get("/budgets").data)

    # Set budget ₹1000.00
    client.post(
        "/budgets",
        data={"_csrf_token": token, "year_month": ym, "amount": "1000.00", "notes": "Test cap"},
        follow_redirects=True,
    )
    # Spend ₹800.00 -> 80% warning & notification generated
    client.post(
        "/transactions/new",
        data={
            "_csrf_token": token,
            "kind": "expense",
            "title": "=FormulaTitle Lunch",
            "amount": "800.00",
            "category_id": str(food_id),
            "txn_date": today_iso,
            "payment_method": "UPI",
        },
        follow_redirects=True,
    )
    notif_page = client.get("/notifications")
    assert b"70% budget reached" in notif_page.data

    # Savings goal kept separate from expenses
    client.post(
        "/savings",
        data={"_csrf_token": token, "title": "USB Drive", "target_amount": "1000.00", "target_date": today_iso},
        follow_redirects=True,
    )
    conn = get_connection(temp_db)
    goal_id = conn.execute("SELECT id FROM savings_goals WHERE title = 'USB Drive'").fetchone()["id"]
    conn.close()

    client.post(
        f"/savings/{goal_id}/contribute",
        data={"_csrf_token": token, "amount": "500.00", "contribution_date": today_iso, "note": "Saved"},
        follow_redirects=True,
    )
    # Expenses must STILL be ₹800.00 (no double counting!)
    assert "₹800.00".encode("utf-8") in client.get("/dashboard").data
    assert b"50.0%" in client.get("/savings").data

    # Calendar API accuracy
    cal = client.get(f"/api/calendar/day?date={today_iso}")
    assert cal.status_code == 200
    assert cal.get_json()["expense_formatted"] == "₹800.00"

    # Analytics page renders real SQLite data
    analytics_html = client.get(f"/analytics?month={ym}")
    assert analytics_html.status_code == 200
    assert b"analyticsData" in analytics_html.data
    assert b"80000" in analytics_html.data

    # CSV export includes totals & protects formula injection
    csv_resp = client.get(f"/reports/export/csv?month={ym}")
    assert csv_resp.status_code == 200
    csv_body = csv_resp.data.decode("utf-8")
    assert "800.00" in csv_body
    assert "'=FormulaTitle Lunch" in csv_body

    # Pure-Python PDF export produces valid PDF 1.4 bytes
    pdf_resp = client.get(f"/reports/export/pdf?month={ym}")
    assert pdf_resp.status_code == 200
    assert pdf_resp.mimetype == "application/pdf"
    assert pdf_resp.data.startswith(b"%PDF-1.4")
    assert b"%%EOF" in pdf_resp.data


# ---------------------------------------------------------------------------
# Cross-user Isolation & Demo Seeding Deduplication
# ---------------------------------------------------------------------------

def test_cross_user_isolation(app, temp_db):
    c_alice = app.test_client()
    c_bob = app.test_client()

    _register_user(c_alice, name="Alice", email="alice@example.com")
    _register_user(c_bob, name="Bob", email="bob@example.com")

    alice_food = _get_category_id(temp_db, "alice@example.com", "Food", "expense")
    alice_token = _extract_csrf(c_alice.get("/transactions/new").data)
    c_alice.post(
        "/transactions/new",
        data={
            "_csrf_token": alice_token,
            "kind": "expense",
            "title": "Alice Secret Coffee",
            "amount": "250.00",
            "category_id": str(alice_food),
            "txn_date": date.today().isoformat(),
            "payment_method": "UPI",
        },
        follow_redirects=True,
    )

    conn = get_connection(temp_db)
    txn_id = conn.execute("SELECT id FROM transactions WHERE title = 'Alice Secret Coffee'").fetchone()["id"]
    conn.close()

    # Bob cannot view, edit, or delete Alice's transaction
    assert b"Alice Secret Coffee" not in c_bob.get("/transactions").data
    assert c_bob.get(f"/api/transactions/{txn_id}").status_code == 404
    assert c_bob.get(f"/transactions/{txn_id}/edit").status_code == 404
    bob_token = _extract_csrf(c_bob.get("/dashboard").data)
    assert c_bob.post(f"/transactions/{txn_id}/delete", data={"_csrf_token": bob_token}).status_code == 404


def test_demo_seeding_is_idempotent(temp_db):
    create_app({"TESTING": True, "DATABASE_PATH": temp_db, "SEED_DEMO": False})
    first = seed_demo_data(temp_db)
    second = seed_demo_data(temp_db)
    assert first is True
    assert second is False

    conn = get_connection(temp_db)
    try:
        user_count = conn.execute("SELECT COUNT(*) FROM users WHERE email = ?", (Config.DEMO_EMAIL,)).fetchone()[0]
        exp_count = conn.execute("SELECT COUNT(*) FROM transactions WHERE kind = 'expense'").fetchone()[0]
        inc_count = conn.execute("SELECT COUNT(*) FROM transactions WHERE kind = 'income'").fetchone()[0]
        notif_count = conn.execute("SELECT COUNT(*) FROM notifications").fetchone()[0]
        assert user_count == 1
        assert 30 <= exp_count <= 45
        assert 4 <= inc_count <= 6
        assert notif_count >= 1
    finally:
        conn.close()
