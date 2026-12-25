"""Student Expense & Budget Tracker - Main Flask Application.

Academic Software Engineering Mini Project (5th Semester B.E. CSE)
Don Bosco Institute of Technology, Bengaluru | Academic Year 2026-2027
"""

from __future__ import annotations

import hmac
import secrets
import sqlite3
from datetime import date
from functools import wraps
from typing import Any, Callable
from urllib.parse import urlparse

from flask import (
    Flask,
    Response,
    abort,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from config import Config
from database import get_db, init_app as init_database
from pdf_export import generate_monthly_pdf
from seed_demo import seed_demo_data
from services import (
    HEX_COLOR_RE,
    PAYMENT_METHODS,
    build_monthly_csv,
    compute_budget_metrics,
    current_year_month,
    format_date_in,
    format_datetime_in,
    format_inr,
    format_month_label,
    get_analytics_payload,
    get_calendar_grid,
    get_category_breakdown,
    get_monthly_summary,
    get_unread_notification_count,
    log_activity,
    month_date_bounds,
    normalize_year_month,
    paise_to_input_str,
    parse_iso_date,
    parse_rupees_to_paise,
    query_transactions,
    seed_default_categories,
    shift_year_month,
    sync_budget_notifications,
    validate_email,
)


def _is_safe_next_url(target: str) -> bool:
    if not target or not target.startswith("/"):
        return False
    parsed = urlparse(target)
    return not parsed.scheme and not parsed.netloc


def _get_or_create_csrf_token() -> str:
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_hex(24)
        session["csrf_token"] = token
    return token


def _validate_csrf() -> bool:
    expected = session.get("csrf_token", "")
    supplied = request.form.get("_csrf_token") or request.headers.get("X-CSRF-Token", "")
    if not expected or not supplied:
        return False
    return hmac.compare_digest(expected, supplied)


def login_required(view: Callable[..., Any]) -> Callable[..., Any]:
    """Redirect unauthenticated visitors to the login page."""

    @wraps(view)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        if g.user is None:
            if request.accept_mimetypes.best == "application/json" and request.path.startswith("/api/"):
                return jsonify({"error": "Authentication required."}), 401
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    """Application factory supporting isolated test configurations."""
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    init_database(app)
    if app.config.get("SEED_DEMO", True):
        seed_demo_data(app.config["DATABASE_PATH"])

    # Template filters for Indian Rupee and Indian date formatting
    app.jinja_env.filters["inr"] = lambda paise: format_inr(paise, True, True)
    app.jinja_env.filters["inr_short"] = lambda paise: format_inr(paise, True, False)
    app.jinja_env.filters["paise_input"] = paise_to_input_str
    app.jinja_env.filters["date_in"] = lambda val: format_date_in(val, False)
    app.jinja_env.filters["date_short"] = lambda val: format_date_in(val, True)
    app.jinja_env.filters["datetime_in"] = format_datetime_in
    app.jinja_env.filters["month_label"] = format_month_label

    @app.before_request
    def load_logged_in_user() -> None:
        g.user = None
        user_id = session.get("user_id")
        if user_id is not None:
            row = get_db().execute(
                "SELECT id, full_name, email, college, semester, theme_preference, created_at FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            if row is not None:
                g.user = dict(row)
            else:
                session.clear()

        if request.method in ("POST", "PUT", "DELETE") and app.config.get("CSRF_ENABLED", True):
            if not _validate_csrf():
                if request.path.startswith("/api/"):
                    abort(400, description="Invalid or missing security token.")
                flash("Your session token expired. Please try again.", "error")
                abort(400, description="CSRF validation failed. Please go back, refresh, and submit again.")

    @app.after_request
    def add_security_headers(response: Response) -> Response:
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response

    @app.context_processor
    def inject_globals() -> dict[str, Any]:
        unread_count = 0
        header_notifications: list[dict[str, Any]] = []
        if g.user is not None:
            db = get_db()
            unread_count = get_unread_notification_count(db, g.user["id"])
            rows = db.execute(
                """
                SELECT id, level, title, message, is_read, created_at
                FROM notifications
                WHERE user_id = ?
                ORDER BY is_read ASC, id DESC
                LIMIT 5
                """,
                (g.user["id"],),
            ).fetchall()
            header_notifications = [dict(r) for r in rows]

        return {
            "app_name": app.config["APP_NAME"],
            "csrf_token": _get_or_create_csrf_token,
            "current_user": g.user,
            "unread_count": unread_count,
            "header_notifications": header_notifications,
            "payment_methods": PAYMENT_METHODS,
            "today_iso": date.today().isoformat(),
            "current_ym": current_year_month(),
        }

    @app.errorhandler(400)
    def bad_request(err: Any) -> tuple[str, int]:
        return render_template("error.html", code=400, title="Bad Request", message=str(getattr(err, "description", "Invalid request."))), 400

    @app.errorhandler(404)
    def not_found(err: Any) -> tuple[str, int]:
        return render_template("error.html", code=404, title="Page Not Found", message="The requested page or record could not be found."), 404

    @app.errorhandler(500)
    def server_error(err: Any) -> tuple[str, int]:
        return render_template("error.html", code=500, title="Something Went Wrong", message="An unexpected error occurred while processing your request."), 500

    # -----------------------------------------------------------------------
    # Health Check (used by START.bat / STOP.bat to verify server identity)
    # -----------------------------------------------------------------------

    @app.route("/health")
    def health() -> Response:
        return jsonify({"app": "student_expense_tracker", "status": "ok"})

    @app.route("/")
    def index() -> Any:
        if g.user is not None:
            return redirect(url_for("dashboard"))
        return redirect(url_for("login"))

    # -----------------------------------------------------------------------
    # MODULE A — Authentication & Profile
    # -----------------------------------------------------------------------

    @app.route("/register", methods=["GET", "POST"])
    def register() -> Any:
        if g.user is not None:
            return redirect(url_for("dashboard"))

        form_data = {"full_name": "", "email": "", "college": "", "semester": ""}
        if request.method == "POST":
            full_name = request.form.get("full_name", "").strip()
            raw_email = request.form.get("email", "")
            password = request.form.get("password", "")
            confirm_password = request.form.get("confirm_password", "")
            college = request.form.get("college", "").strip()[:120]
            semester = request.form.get("semester", "").strip()[:40]
            form_data = {
                "full_name": full_name,
                "email": raw_email.strip(),
                "college": college,
                "semester": semester,
            }

            try:
                if len(full_name) < 2:
                    raise ValueError("Full name must be at least 2 characters long.")
                email = validate_email(raw_email)
                if len(password) < 8:
                    raise ValueError("Password must be at least 8 characters long.")
                if password != confirm_password:
                    raise ValueError("Passwords do not match.")

                db = get_db()
                exists = db.execute("SELECT id FROM users WHERE lower(email) = lower(?)", (email,)).fetchone()
                if exists:
                    raise ValueError("An account with this email address already exists.")

                cur = db.execute(
                    """
                    INSERT INTO users (full_name, email, password_hash, college, semester)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (full_name, email, generate_password_hash(password), college, semester),
                )
                user_id = int(cur.lastrowid)
                seed_default_categories(db, user_id)
                log_activity(db, user_id, "account_created", "user", "Student account registered.")
                db.commit()

                session.clear()
                session["user_id"] = user_id
                session.permanent = True
                _get_or_create_csrf_token()
                flash("Account created! Welcome to Student Expense Tracker.", "success")
                return redirect(url_for("dashboard"))
            except ValueError as exc:
                flash(str(exc), "error")
            except sqlite3.IntegrityError:
                flash("An account with this email address already exists.", "error")

        return render_template("register.html", form_data=form_data)

    @app.route("/login", methods=["GET", "POST"])
    def login() -> Any:
        if g.user is not None:
            return redirect(url_for("dashboard"))

        email_value = ""
        if request.method == "POST":
            raw_email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            email_value = raw_email

            if not raw_email or not password:
                flash("Please enter both your email address and password.", "error")
            else:
                db = get_db()
                user = db.execute(
                    "SELECT id, full_name, password_hash FROM users WHERE lower(email) = lower(?)",
                    (raw_email,),
                ).fetchone()
                if user is None or not check_password_hash(user["password_hash"], password):
                    flash("Invalid email address or password.", "error")
                else:
                    session.clear()
                    session["user_id"] = int(user["id"])
                    session.permanent = True
                    _get_or_create_csrf_token()
                    sync_budget_notifications(db, int(user["id"]))
                    db.commit()
                    next_url = request.args.get("next", "")
                    flash(f"Welcome back, {user['full_name'].split()[0]}!", "success")
                    if _is_safe_next_url(next_url):
                        return redirect(next_url)
                    return redirect(url_for("dashboard"))

        return render_template("login.html", email_value=email_value)

    @app.route("/logout", methods=["POST"])
    def logout() -> Any:
        session.clear()
        flash("You have been logged out safely.", "info")
        return redirect(url_for("login"))

    @app.route("/profile", methods=["GET", "POST"])
    @login_required
    def profile() -> Any:
        db = get_db()
        user_id = g.user["id"]

        if request.method == "POST":
            action = request.form.get("action", "update_profile")
            if action == "change_password":
                current_pw = request.form.get("current_password", "")
                new_pw = request.form.get("new_password", "")
                confirm_pw = request.form.get("confirm_password", "")
                row = db.execute("SELECT password_hash FROM users WHERE id = ?", (user_id,)).fetchone()
                if not check_password_hash(row["password_hash"], current_pw):
                    flash("Current password is incorrect.", "error")
                elif len(new_pw) < 8:
                    flash("New password must be at least 8 characters long.", "error")
                elif new_pw != confirm_pw:
                    flash("New passwords do not match.", "error")
                else:
                    db.execute(
                        "UPDATE users SET password_hash = ?, updated_at = datetime('now', 'localtime') WHERE id = ?",
                        (generate_password_hash(new_pw), user_id),
                    )
                    log_activity(db, user_id, "password_changed", "user", "Updated account password.")
                    db.commit()
                    flash("Password updated successfully.", "success")
                    return redirect(url_for("profile"))
            else:
                full_name = request.form.get("full_name", "").strip()
                college = request.form.get("college", "").strip()[:120]
                semester = request.form.get("semester", "").strip()[:40]
                theme_pref = request.form.get("theme_preference", "system")
                if theme_pref not in ("system", "light", "dark"):
                    theme_pref = "system"
                if len(full_name) < 2:
                    flash("Full name must be at least 2 characters long.", "error")
                else:
                    db.execute(
                        """
                        UPDATE users
                        SET full_name = ?, college = ?, semester = ?, theme_preference = ?,
                            updated_at = datetime('now', 'localtime')
                        WHERE id = ?
                        """,
                        (full_name, college, semester, theme_pref, user_id),
                    )
                    log_activity(db, user_id, "profile_updated", "user", "Updated profile preferences.")
                    db.commit()
                    flash("Profile updated successfully.", "success")
                    return redirect(url_for("profile"))

        stats = db.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM transactions WHERE user_id = ?) AS txn_count,
                (SELECT COUNT(*) FROM categories WHERE user_id = ?) AS cat_count,
                (SELECT COUNT(*) FROM budgets WHERE user_id = ?) AS budget_count,
                (SELECT COUNT(*) FROM savings_goals WHERE user_id = ?) AS goal_count
            """,
            (user_id, user_id, user_id, user_id),
        ).fetchone()
        return render_template("profile.html", stats=dict(stats))

    @app.route("/api/theme", methods=["POST"])
    @login_required
    def update_theme_api() -> Response:
        data = request.get_json(silent=True) or {}
        theme = str(data.get("theme", "system"))
        if theme not in ("system", "light", "dark"):
            return jsonify({"error": "Invalid theme value."}), 400
        db = get_db()
        db.execute(
            "UPDATE users SET theme_preference = ?, updated_at = datetime('now', 'localtime') WHERE id = ?",
            (theme, g.user["id"]),
        )
        db.commit()
        return jsonify({"ok": True, "theme": theme})

    # -----------------------------------------------------------------------
    # MODULE B — Dashboard
    # -----------------------------------------------------------------------

    @app.route("/dashboard")
    @login_required
    def dashboard() -> Any:
        db = get_db()
        user_id = g.user["id"]
        selected_ym = normalize_year_month(request.args.get("month"))
        sync_budget_notifications(db, user_id, selected_ym)
        db.commit()

        summary = get_monthly_summary(db, user_id, selected_ym)
        recent_txns, _, _ = query_transactions(db, user_id, limit=8)
        cat_rows = get_category_breakdown(db, user_id, selected_ym, kind="expense")

        # Active savings goal snapshot
        goals_rows = db.execute(
            """
            SELECT g.*, COALESCE(SUM(c.amount_paise), 0) AS saved_paise
            FROM savings_goals g
            LEFT JOIN savings_contributions c ON c.goal_id = g.id AND c.user_id = g.user_id
            WHERE g.user_id = ? AND g.status = 'active'
            GROUP BY g.id
            ORDER BY g.id DESC
            LIMIT 2
            """,
            (user_id,),
        ).fetchall()
        active_goals = []
        for row in goals_rows:
            d = dict(row)
            d["percent"] = round(min((int(d["saved_paise"]) * 100.0) / int(d["target_paise"]), 100.0), 1)
            active_goals.append(d)

        return render_template(
            "dashboard.html",
            summary=summary,
            recent_txns=recent_txns,
            top_categories=cat_rows[:5],
            active_goals=active_goals,
            prev_month=shift_year_month(selected_ym, -1),
            next_month=shift_year_month(selected_ym, 1),
        )

    # -----------------------------------------------------------------------
    # MODULE C, D, G — Expense / Income CRUD + Search, Filter & Sort
    # -----------------------------------------------------------------------

    @app.route("/transactions")
    @login_required
    def transactions() -> Any:
        db = get_db()
        user_id = g.user["id"]

        filters = {
            "q": request.args.get("q", "").strip(),
            "kind": request.args.get("kind", "").strip(),
            "category_id": request.args.get("category_id", "").strip(),
            "payment_method": request.args.get("payment_method", "").strip(),
            "date_from": request.args.get("date_from", "").strip(),
            "date_to": request.args.get("date_to", "").strip(),
            "min_amount": request.args.get("min_amount", "").strip(),
            "max_amount": request.args.get("max_amount", "").strip(),
            "sort": request.args.get("sort", "newest").strip() or "newest",
        }
        has_filters = any(v for k, v in filters.items() if k != "sort") or filters["sort"] != "newest"

        rows, total_income, total_expense = query_transactions(
            db,
            user_id,
            search=filters["q"],
            kind=filters["kind"],
            category_id=filters["category_id"],
            payment_method=filters["payment_method"],
            date_from=filters["date_from"],
            date_to=filters["date_to"],
            min_amount=filters["min_amount"],
            max_amount=filters["max_amount"],
            sort=filters["sort"],
        )
        categories = db.execute(
            "SELECT id, name, kind, color FROM categories WHERE user_id = ? ORDER BY kind DESC, name ASC",
            (user_id,),
        ).fetchall()

        return render_template(
            "transactions.html",
            transactions=rows,
            total_income=total_income,
            total_expense=total_expense,
            net_total=total_income - total_expense,
            categories=[dict(c) for c in categories],
            filters=filters,
            has_filters=has_filters,
        )

    def _load_user_categories(db: sqlite3.Connection, user_id: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        all_cats = db.execute(
            "SELECT id, name, kind, color FROM categories WHERE user_id = ? ORDER BY is_default DESC, name ASC",
            (user_id,),
        ).fetchall()
        exp = [dict(c) for c in all_cats if c["kind"] == "expense"]
        inc = [dict(c) for c in all_cats if c["kind"] == "income"]
        return exp, inc

    @app.route("/transactions/new", methods=["GET", "POST"])
    @login_required
    def add_transaction() -> Any:
        db = get_db()
        user_id = g.user["id"]
        exp_cats, inc_cats = _load_user_categories(db, user_id)

        default_kind = request.args.get("kind", "expense")
        if default_kind not in ("expense", "income"):
            default_kind = "expense"
        default_date = request.args.get("date", date.today().isoformat())
        try:
            default_date = parse_iso_date(default_date)
        except ValueError:
            default_date = date.today().isoformat()

        form_data = {
            "kind": default_kind,
            "title": "",
            "amount": "",
            "category_id": "",
            "txn_date": default_date,
            "payment_method": "UPI",
            "description": "",
        }

        if request.method == "POST":
            kind = request.form.get("kind", "expense").strip()
            title = request.form.get("title", "").strip()
            raw_amount = request.form.get("amount", "")
            raw_cat_id = request.form.get("category_id", "").strip()
            raw_date = request.form.get("txn_date", "")
            payment_method = request.form.get("payment_method", "UPI").strip()
            description = request.form.get("description", "").strip()[:500]
            form_data = {
                "kind": kind,
                "title": title,
                "amount": raw_amount,
                "category_id": raw_cat_id,
                "txn_date": raw_date,
                "payment_method": payment_method,
                "description": description,
            }

            try:
                if kind not in ("expense", "income"):
                    raise ValueError("Invalid transaction type.")
                if not title or len(title) > 120:
                    raise ValueError("Title is required and must be under 120 characters.")
                amount_paise = parse_rupees_to_paise(raw_amount, allow_zero=False, field_label="Amount")
                txn_date = parse_iso_date(raw_date, "Transaction date")
                if payment_method not in PAYMENT_METHODS:
                    raise ValueError("Please select a valid payment method.")
                if not raw_cat_id.isdigit():
                    raise ValueError("Please select a category.")

                cat = db.execute(
                    "SELECT id, name, kind FROM categories WHERE id = ? AND user_id = ? AND kind = ?",
                    (int(raw_cat_id), user_id, kind),
                ).fetchone()
                if cat is None:
                    raise ValueError("Selected category is invalid for this transaction type.")

                cur = db.execute(
                    """
                    INSERT INTO transactions
                        (user_id, category_id, kind, title, amount_paise, txn_date, payment_method, description)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (user_id, int(cat["id"]), kind, title, amount_paise, txn_date, payment_method, description),
                )
                txn_id = int(cur.lastrowid)
                action = "expense_created" if kind == "expense" else "income_created"
                log_activity(
                    db,
                    user_id,
                    action,
                    "transaction",
                    f"Added {kind} '{title}' ({format_inr(amount_paise)}).",
                    txn_id,
                )
                if kind == "expense":
                    sync_budget_notifications(db, user_id, txn_date[:7])
                db.commit()

                flash(f"{kind.title()} '{title}' added successfully.", "success")
                return redirect(url_for("transactions", kind=kind) if request.form.get("stay") != "dashboard" else url_for("dashboard"))
            except ValueError as exc:
                flash(str(exc), "error")

        return render_template(
            "transaction_form.html",
            mode="add",
            form_data=form_data,
            expense_categories=exp_cats,
            income_categories=inc_cats,
            txn_id=None,
        )

    @app.route("/transactions/<int:txn_id>/edit", methods=["GET", "POST"])
    @login_required
    def edit_transaction(txn_id: int) -> Any:
        db = get_db()
        user_id = g.user["id"]
        txn = db.execute(
            """
            SELECT t.*, c.name AS category_name
            FROM transactions t
            JOIN categories c ON c.id = t.category_id
            WHERE t.id = ? AND t.user_id = ?
            """,
            (txn_id, user_id),
        ).fetchone()
        if txn is None:
            abort(404)

        exp_cats, inc_cats = _load_user_categories(db, user_id)
        form_data = {
            "kind": txn["kind"],
            "title": txn["title"],
            "amount": paise_to_input_str(txn["amount_paise"]),
            "category_id": str(txn["category_id"]),
            "txn_date": txn["txn_date"],
            "payment_method": txn["payment_method"],
            "description": txn["description"],
            "created_at": txn["created_at"],
            "updated_at": txn["updated_at"],
        }

        if request.method == "POST":
            kind = request.form.get("kind", txn["kind"]).strip()
            title = request.form.get("title", "").strip()
            raw_amount = request.form.get("amount", "")
            raw_cat_id = request.form.get("category_id", "").strip()
            raw_date = request.form.get("txn_date", "")
            payment_method = request.form.get("payment_method", "UPI").strip()
            description = request.form.get("description", "").strip()[:500]
            form_data.update(
                {
                    "kind": kind,
                    "title": title,
                    "amount": raw_amount,
                    "category_id": raw_cat_id,
                    "txn_date": raw_date,
                    "payment_method": payment_method,
                    "description": description,
                }
            )
            try:
                if kind not in ("expense", "income"):
                    raise ValueError("Invalid transaction type.")
                if not title or len(title) > 120:
                    raise ValueError("Title is required and must be under 120 characters.")
                amount_paise = parse_rupees_to_paise(raw_amount, allow_zero=False, field_label="Amount")
                txn_date = parse_iso_date(raw_date, "Transaction date")
                if payment_method not in PAYMENT_METHODS:
                    raise ValueError("Please select a valid payment method.")
                if not raw_cat_id.isdigit():
                    raise ValueError("Please select a category.")

                cat = db.execute(
                    "SELECT id FROM categories WHERE id = ? AND user_id = ? AND kind = ?",
                    (int(raw_cat_id), user_id, kind),
                ).fetchone()
                if cat is None:
                    raise ValueError("Selected category is invalid for this transaction type.")

                db.execute(
                    """
                    UPDATE transactions
                    SET category_id = ?, kind = ?, title = ?, amount_paise = ?, txn_date = ?,
                        payment_method = ?, description = ?, updated_at = datetime('now', 'localtime')
                    WHERE id = ? AND user_id = ?
                    """,
                    (int(cat["id"]), kind, title, amount_paise, txn_date, payment_method, description, txn_id, user_id),
                )
                action = "expense_updated" if kind == "expense" else "income_updated"
                log_activity(
                    db,
                    user_id,
                    action,
                    "transaction",
                    f"Updated {kind} '{title}' to {format_inr(amount_paise)}.",
                    txn_id,
                )
                sync_budget_notifications(db, user_id, txn_date[:7])
                db.commit()

                flash(f"{kind.title()} updated successfully.", "success")
                return redirect(url_for("transactions"))
            except ValueError as exc:
                flash(str(exc), "error")

        return render_template(
            "transaction_form.html",
            mode="edit",
            form_data=form_data,
            expense_categories=exp_cats,
            income_categories=inc_cats,
            txn_id=txn_id,
        )

    @app.route("/transactions/<int:txn_id>/delete", methods=["POST"])
    @login_required
    def delete_transaction(txn_id: int) -> Any:
        db = get_db()
        user_id = g.user["id"]
        txn = db.execute(
            "SELECT id, kind, title, amount_paise, txn_date FROM transactions WHERE id = ? AND user_id = ?",
            (txn_id, user_id),
        ).fetchone()
        if txn is None:
            abort(404)

        db.execute("DELETE FROM transactions WHERE id = ? AND user_id = ?", (txn_id, user_id))
        action = "expense_deleted" if txn["kind"] == "expense" else "income_deleted"
        log_activity(
            db,
            user_id,
            action,
            "transaction",
            f"Deleted {txn['kind']} '{txn['title']}' ({format_inr(txn['amount_paise'])}).",
            txn_id,
        )
        db.commit()
        flash(f"Deleted '{txn['title']}'.", "info")
        next_url = request.form.get("next", "")
        if _is_safe_next_url(next_url):
            return redirect(next_url)
        return redirect(url_for("transactions"))

    @app.route("/api/transactions/<int:txn_id>")
    @login_required
    def transaction_detail_api(txn_id: int) -> Response:
        db = get_db()
        row = db.execute(
            """
            SELECT t.*, c.name AS category_name, c.color AS category_color
            FROM transactions t
            JOIN categories c ON c.id = t.category_id
            WHERE t.id = ? AND t.user_id = ?
            """,
            (txn_id, g.user["id"]),
        ).fetchone()
        if row is None:
            return jsonify({"error": "Transaction not found."}), 404
        data = dict(row)
        data["amount_formatted"] = format_inr(data["amount_paise"])
        data["date_formatted"] = format_date_in(data["txn_date"], short_month=True)
        data["created_formatted"] = format_datetime_in(data["created_at"])
        data["updated_formatted"] = format_datetime_in(data["updated_at"])
        return jsonify(data)

    # -----------------------------------------------------------------------
    # MODULE E — Category Management
    # -----------------------------------------------------------------------

    @app.route("/categories", methods=["GET", "POST"])
    @login_required
    def categories() -> Any:
        db = get_db()
        user_id = g.user["id"]

        if request.method == "POST":
            name = request.form.get("name", "").strip()
            kind = request.form.get("kind", "expense").strip()
            color = request.form.get("color", "#16856B").strip()
            if not HEX_COLOR_RE.match(color):
                color = "#16856B"

            try:
                if not name or len(name) > 50:
                    raise ValueError("Category name must be between 1 and 50 characters.")
                if kind not in ("expense", "income"):
                    raise ValueError("Category type must be expense or income.")

                exists = db.execute(
                    "SELECT id FROM categories WHERE user_id = ? AND lower(trim(name)) = lower(trim(?)) AND kind = ?",
                    (user_id, name, kind),
                ).fetchone()
                if exists:
                    raise ValueError(f"The {kind} category '{name}' already exists.")

                cur = db.execute(
                    """
                    INSERT INTO categories (user_id, name, kind, color, icon, is_default)
                    VALUES (?, ?, ?, ?, 'tag', 0)
                    """,
                    (user_id, name, kind, color),
                )
                log_activity(
                    db,
                    user_id,
                    "category_created",
                    "category",
                    f"Created custom {kind} category '{name}'.",
                    int(cur.lastrowid),
                )
                db.commit()
                flash(f"Category '{name}' added.", "success")
                return redirect(url_for("categories"))
            except ValueError as exc:
                flash(str(exc), "error")
            except sqlite3.IntegrityError:
                flash(f"Category '{name}' already exists.", "error")

        rows = db.execute(
            """
            SELECT
                c.*,
                COUNT(t.id) AS usage_count,
                COALESCE(SUM(t.amount_paise), 0) AS total_paise
            FROM categories c
            LEFT JOIN transactions t ON t.category_id = c.id AND t.user_id = c.user_id
            WHERE c.user_id = ?
            GROUP BY c.id
            ORDER BY c.kind DESC, c.is_default DESC, c.name ASC
            """,
            (user_id,),
        ).fetchall()
        exp_cats = [dict(r) for r in rows if r["kind"] == "expense"]
        inc_cats = [dict(r) for r in rows if r["kind"] == "income"]
        return render_template("categories.html", expense_categories=exp_cats, income_categories=inc_cats)

    @app.route("/categories/<int:cat_id>/delete", methods=["POST"])
    @login_required
    def delete_category(cat_id: int) -> Any:
        db = get_db()
        user_id = g.user["id"]
        cat = db.execute(
            "SELECT id, name, kind FROM categories WHERE id = ? AND user_id = ?",
            (cat_id, user_id),
        ).fetchone()
        if cat is None:
            abort(404)

        usage = db.execute(
            "SELECT COUNT(*) AS cnt FROM transactions WHERE category_id = ? AND user_id = ?",
            (cat_id, user_id),
        ).fetchone()
        if int(usage["cnt"]) > 0:
            flash(
                f"Cannot delete '{cat['name']}' because {usage['cnt']} transaction(s) reference it. "
                "Reassign or remove those transactions first.",
                "warning",
            )
            return redirect(url_for("categories"))

        db.execute("DELETE FROM categories WHERE id = ? AND user_id = ?", (cat_id, user_id))
        log_activity(db, user_id, "category_deleted", "category", f"Deleted {cat['kind']} category '{cat['name']}'.", cat_id)
        db.commit()
        flash(f"Category '{cat['name']}' deleted.", "info")
        return redirect(url_for("categories"))

    # -----------------------------------------------------------------------
    # MODULE F — Monthly Budget Management
    # -----------------------------------------------------------------------

    @app.route("/budgets", methods=["GET", "POST"])
    @login_required
    def budgets() -> Any:
        db = get_db()
        user_id = g.user["id"]
        selected_ym = normalize_year_month(request.values.get("month"))

        if request.method == "POST":
            ym = normalize_year_month(request.form.get("year_month"))
            raw_amount = request.form.get("amount", "")
            notes = request.form.get("notes", "").strip()[:250]
            try:
                amount_paise = parse_rupees_to_paise(raw_amount, allow_zero=True, field_label="Monthly budget")
                existing = db.execute(
                    "SELECT id FROM budgets WHERE user_id = ? AND year_month = ?",
                    (user_id, ym),
                ).fetchone()
                if existing:
                    db.execute(
                        """
                        UPDATE budgets
                        SET amount_paise = ?, notes = ?, updated_at = datetime('now', 'localtime')
                        WHERE id = ? AND user_id = ?
                        """,
                        (amount_paise, notes, int(existing["id"]), user_id),
                    )
                    log_activity(
                        db,
                        user_id,
                        "budget_updated",
                        "budget",
                        f"Updated {format_month_label(ym)} budget to {format_inr(amount_paise)}.",
                        int(existing["id"]),
                    )
                    flash(f"Budget for {format_month_label(ym)} updated.", "success")
                else:
                    cur = db.execute(
                        """
                        INSERT INTO budgets (user_id, year_month, amount_paise, notes)
                        VALUES (?, ?, ?, ?)
                        """,
                        (user_id, ym, amount_paise, notes),
                    )
                    log_activity(
                        db,
                        user_id,
                        "budget_set",
                        "budget",
                        f"Set {format_month_label(ym)} budget to {format_inr(amount_paise)}.",
                        int(cur.lastrowid),
                    )
                    flash(f"Budget for {format_month_label(ym)} saved.", "success")

                sync_budget_notifications(db, user_id, ym)
                db.commit()
                return redirect(url_for("budgets", month=ym))
            except ValueError as exc:
                flash(str(exc), "error")
                selected_ym = ym

        summary = get_monthly_summary(db, user_id, selected_ym)

        # Previous and configured monthly budgets
        history_rows = db.execute(
            "SELECT * FROM budgets WHERE user_id = ? ORDER BY year_month DESC",
            (user_id,),
        ).fetchall()
        budget_history = []
        for row in history_rows:
            s_date, e_date = month_date_bounds(row["year_month"])
            exp_row = db.execute(
                """
                SELECT COALESCE(SUM(amount_paise), 0) AS expense_paise
                FROM transactions
                WHERE user_id = ? AND kind = 'expense' AND txn_date BETWEEN ? AND ?
                """,
                (user_id, s_date, e_date),
            ).fetchone()
            metrics = compute_budget_metrics(int(row["amount_paise"]), int(exp_row["expense_paise"]))
            budget_history.append(
                {
                    "id": row["id"],
                    "year_month": row["year_month"],
                    "month_label": format_month_label(row["year_month"]),
                    "notes": row["notes"],
                    **metrics,
                }
            )

        return render_template(
            "budgets.html",
            summary=summary,
            budget_history=budget_history,
            prev_month=shift_year_month(selected_ym, -1),
            next_month=shift_year_month(selected_ym, 1),
        )

    # -----------------------------------------------------------------------
    # MODULE H — Analytics
    # -----------------------------------------------------------------------

    @app.route("/analytics")
    @login_required
    def analytics() -> Any:
        db = get_db()
        selected_ym = normalize_year_month(request.args.get("month"))
        data = get_analytics_payload(db, g.user["id"], selected_ym)
        return render_template(
            "analytics.html",
            analytics=data,
            prev_month=shift_year_month(selected_ym, -1),
            next_month=shift_year_month(selected_ym, 1),
        )

    # -----------------------------------------------------------------------
    # MODULE I — Interactive Calendar
    # -----------------------------------------------------------------------

    @app.route("/calendar")
    @login_required
    def calendar_view() -> Any:
        db = get_db()
        user_id = g.user["id"]
        selected_ym = normalize_year_month(request.args.get("month"))
        cal = get_calendar_grid(db, user_id, selected_ym)

        selected_date = request.args.get("date", "")
        if selected_date:
            try:
                selected_date = parse_iso_date(selected_date)
            except ValueError:
                selected_date = ""
        if not selected_date:
            selected_date = cal["today_iso"] if selected_ym == cal["today_month"] else f"{selected_ym}-01"

        day_txns, day_inc, day_exp = query_transactions(
            db, user_id, date_from=selected_date, date_to=selected_date, sort="newest"
        )
        return render_template(
            "calendar.html",
            cal=cal,
            selected_date=selected_date,
            day_txns=day_txns,
            day_income=day_inc,
            day_expense=day_exp,
        )

    @app.route("/api/calendar/day")
    @login_required
    def calendar_day_api() -> Response:
        raw_date = request.args.get("date", "")
        try:
            iso_date = parse_iso_date(raw_date)
        except ValueError:
            return jsonify({"error": "Invalid date."}), 400
        txns, inc, exp = query_transactions(
            get_db(), g.user["id"], date_from=iso_date, date_to=iso_date, sort="newest"
        )
        items = [
            {
                "id": t["id"],
                "title": t["title"],
                "kind": t["kind"],
                "category_name": t["category_name"],
                "category_color": t["category_color"],
                "payment_method": t["payment_method"],
                "amount_formatted": format_inr(t["amount_paise"]),
                "edit_url": url_for("edit_transaction", txn_id=t["id"]),
            }
            for t in txns
        ]
        return jsonify(
            {
                "date": iso_date,
                "date_label": format_date_in(iso_date, short_month=True),
                "income_formatted": format_inr(inc),
                "expense_formatted": format_inr(exp),
                "transactions": items,
            }
        )

    # -----------------------------------------------------------------------
    # MODULE J — Notifications
    # -----------------------------------------------------------------------

    @app.route("/notifications")
    @login_required
    def notifications() -> Any:
        db = get_db()
        user_id = g.user["id"]
        sync_budget_notifications(db, user_id)
        db.commit()
        rows = db.execute(
            """
            SELECT * FROM notifications
            WHERE user_id = ?
            ORDER BY is_read ASC, id DESC
            """,
            (user_id,),
        ).fetchall()
        return render_template("notifications.html", notifications=[dict(r) for r in rows])

    @app.route("/notifications/<int:notif_id>/read", methods=["POST"])
    @login_required
    def mark_notification_read(notif_id: int) -> Any:
        db = get_db()
        db.execute(
            "UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ?",
            (notif_id, g.user["id"]),
        )
        db.commit()
        if request.headers.get("X-Requested-With") == "fetch":
            return jsonify({"ok": True, "unread": get_unread_notification_count(db, g.user["id"])})
        return redirect(url_for("notifications"))

    @app.route("/notifications/read-all", methods=["POST"])
    @login_required
    def mark_all_notifications_read() -> Any:
        db = get_db()
        db.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (g.user["id"],))
        db.commit()
        flash("All notifications marked as read.", "success")
        if request.headers.get("X-Requested-With") == "fetch":
            return jsonify({"ok": True, "unread": 0})
        return redirect(url_for("notifications"))

    # -----------------------------------------------------------------------
    # MODULE K — Report Export (HTML Print, CSV, Pure-Python PDF)
    # -----------------------------------------------------------------------

    @app.route("/reports")
    @login_required
    def reports() -> Any:
        db = get_db()
        user_id = g.user["id"]
        selected_ym = normalize_year_month(request.args.get("month"))
        summary = get_monthly_summary(db, user_id, selected_ym)
        categories = get_category_breakdown(db, user_id, selected_ym, kind="expense")
        income_categories = get_category_breakdown(db, user_id, selected_ym, kind="income")
        txns, _, _ = query_transactions(
            db, user_id, date_from=summary["start_date"], date_to=summary["end_date"], sort="oldest"
        )
        return render_template(
            "reports.html",
            summary=summary,
            categories=categories,
            income_categories=income_categories,
            transactions=txns,
            prev_month=shift_year_month(selected_ym, -1),
            next_month=shift_year_month(selected_ym, 1),
            print_mode=request.args.get("print") == "1",
        )

    @app.route("/reports/export/csv")
    @login_required
    def export_csv() -> Response:
        db = get_db()
        user_id = g.user["id"]
        selected_ym = normalize_year_month(request.args.get("month"))
        summary = get_monthly_summary(db, user_id, selected_ym)
        categories = get_category_breakdown(db, user_id, selected_ym, kind="expense")
        txns, _, _ = query_transactions(
            db, user_id, date_from=summary["start_date"], date_to=summary["end_date"], sort="oldest"
        )
        csv_text = build_monthly_csv(summary["month_label"], summary, categories, txns)
        filename = f"expense_report_{selected_ym}.csv"
        return Response(
            csv_text.encode("utf-8"),
            mimetype="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @app.route("/reports/export/pdf")
    @login_required
    def export_pdf() -> Response:
        db = get_db()
        user_id = g.user["id"]
        selected_ym = normalize_year_month(request.args.get("month"))
        summary = get_monthly_summary(db, user_id, selected_ym)
        categories = get_category_breakdown(db, user_id, selected_ym, kind="expense")
        txns, _, _ = query_transactions(
            db, user_id, date_from=summary["start_date"], date_to=summary["end_date"], sort="oldest"
        )
        pdf_bytes = generate_monthly_pdf(
            user_name=g.user["full_name"],
            month_label=summary["month_label"],
            summary=summary,
            category_rows=categories,
            transactions=txns,
            format_money=lambda p: format_inr(p, True, True),
        )
        filename = f"expense_report_{selected_ym}.pdf"
        return Response(
            pdf_bytes,
            mimetype="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    # -----------------------------------------------------------------------
    # MODULE L — Savings Goals (separate from ordinary expenses)
    # -----------------------------------------------------------------------

    @app.route("/savings", methods=["GET", "POST"])
    @login_required
    def savings() -> Any:
        db = get_db()
        user_id = g.user["id"]

        if request.method == "POST":
            title = request.form.get("title", "").strip()
            raw_target = request.form.get("target_amount", "")
            raw_date = request.form.get("target_date", "").strip()
            notes = request.form.get("notes", "").strip()[:300]
            try:
                if not title or len(title) > 100:
                    raise ValueError("Goal title is required (max 100 characters).")
                target_paise = parse_rupees_to_paise(raw_target, allow_zero=False, field_label="Target amount")
                target_date = parse_iso_date(raw_date, "Target date") if raw_date else None
                cur = db.execute(
                    """
                    INSERT INTO savings_goals (user_id, title, target_paise, target_date, notes)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (user_id, title, target_paise, target_date, notes),
                )
                log_activity(
                    db,
                    user_id,
                    "goal_created",
                    "savings_goal",
                    f"Created savings goal '{title}' ({format_inr(target_paise)}).",
                    int(cur.lastrowid),
                )
                db.commit()
                flash(f"Savings goal '{title}' created.", "success")
                return redirect(url_for("savings"))
            except ValueError as exc:
                flash(str(exc), "error")

        rows = db.execute(
            """
            SELECT g.*, COALESCE(SUM(c.amount_paise), 0) AS saved_paise, COUNT(c.id) AS contrib_count
            FROM savings_goals g
            LEFT JOIN savings_contributions c ON c.goal_id = g.id AND c.user_id = g.user_id
            WHERE g.user_id = ?
            GROUP BY g.id
            ORDER BY CASE WHEN g.status = 'active' THEN 0 ELSE 1 END, g.id DESC
            """,
            (user_id,),
        ).fetchall()

        goals = []
        total_target = 0
        total_saved = 0
        for row in rows:
            g_dict = dict(row)
            saved = int(g_dict["saved_paise"])
            target = int(g_dict["target_paise"])
            total_target += target
            total_saved += saved
            pct = round((saved * 100.0) / target, 1) if target > 0 else 0.0
            g_dict["percent"] = pct
            g_dict["bar_percent"] = min(pct, 100.0)
            g_dict["remaining_paise"] = max(0, target - saved)
            contribs = db.execute(
                """
                SELECT * FROM savings_contributions
                WHERE goal_id = ? AND user_id = ?
                ORDER BY contribution_date DESC, id DESC
                LIMIT 5
                """,
                (g_dict["id"], user_id),
            ).fetchall()
            g_dict["contributions"] = [dict(c) for c in contribs]
            goals.append(g_dict)

        return render_template(
            "savings.html",
            goals=goals,
            total_target=total_target,
            total_saved=total_saved,
            overall_percent=round(min((total_saved * 100.0) / total_target, 100.0), 1) if total_target > 0 else 0.0,
        )

    @app.route("/savings/<int:goal_id>/contribute", methods=["POST"])
    @login_required
    def contribute_savings(goal_id: int) -> Any:
        db = get_db()
        user_id = g.user["id"]
        goal = db.execute(
            "SELECT id, title, target_paise, status FROM savings_goals WHERE id = ? AND user_id = ?",
            (goal_id, user_id),
        ).fetchone()
        if goal is None:
            abort(404)

        try:
            amount_paise = parse_rupees_to_paise(
                request.form.get("amount", ""), allow_zero=False, field_label="Contribution amount"
            )
            contrib_date = parse_iso_date(request.form.get("contribution_date", date.today().isoformat()), "Date")
            note = request.form.get("note", "").strip()[:200]
            db.execute(
                """
                INSERT INTO savings_contributions (user_id, goal_id, amount_paise, contribution_date, note)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, goal_id, amount_paise, contrib_date, note),
            )
            total_row = db.execute(
                "SELECT COALESCE(SUM(amount_paise), 0) AS saved FROM savings_contributions WHERE goal_id = ? AND user_id = ?",
                (goal_id, user_id),
            ).fetchone()
            achieved_now = False
            if int(total_row["saved"]) >= int(goal["target_paise"]) and goal["status"] != "achieved":
                db.execute(
                    """
                    UPDATE savings_goals
                    SET status = 'achieved', achieved_at = datetime('now', 'localtime'),
                        updated_at = datetime('now', 'localtime')
                    WHERE id = ? AND user_id = ?
                    """,
                    (goal_id, user_id),
                )
                achieved_now = True

            log_activity(
                db,
                user_id,
                "goal_contribution",
                "savings_goal",
                f"Contributed {format_inr(amount_paise)} to '{goal['title']}'.",
                goal_id,
            )
            db.commit()
            if achieved_now:
                flash(f"Congratulations! Savings goal '{goal['title']}' is achieved!", "success")
            else:
                flash(f"Added {format_inr(amount_paise)} to '{goal['title']}'.", "success")
        except ValueError as exc:
            flash(str(exc), "error")
        return redirect(url_for("savings"))

    @app.route("/savings/<int:goal_id>/edit", methods=["POST"])
    @login_required
    def edit_savings_goal(goal_id: int) -> Any:
        db = get_db()
        user_id = g.user["id"]
        goal = db.execute("SELECT id, title FROM savings_goals WHERE id = ? AND user_id = ?", (goal_id, user_id)).fetchone()
        if goal is None:
            abort(404)
        try:
            title = request.form.get("title", "").strip()
            if not title or len(title) > 100:
                raise ValueError("Goal title is required.")
            target_paise = parse_rupees_to_paise(
                request.form.get("target_amount", ""), allow_zero=False, field_label="Target amount"
            )
            raw_date = request.form.get("target_date", "").strip()
            target_date = parse_iso_date(raw_date, "Target date") if raw_date else None
            notes = request.form.get("notes", "").strip()[:300]
            db.execute(
                """
                UPDATE savings_goals
                SET title = ?, target_paise = ?, target_date = ?, notes = ?,
                    updated_at = datetime('now', 'localtime')
                WHERE id = ? AND user_id = ?
                """,
                (title, target_paise, target_date, notes, goal_id, user_id),
            )
            log_activity(db, user_id, "goal_updated", "savings_goal", f"Updated savings goal '{title}'.", goal_id)
            db.commit()
            flash(f"Savings goal '{title}' updated.", "success")
        except ValueError as exc:
            flash(str(exc), "error")
        return redirect(url_for("savings"))

    @app.route("/savings/<int:goal_id>/toggle", methods=["POST"])
    @login_required
    def toggle_savings_goal(goal_id: int) -> Any:
        db = get_db()
        user_id = g.user["id"]
        goal = db.execute("SELECT id, title, status FROM savings_goals WHERE id = ? AND user_id = ?", (goal_id, user_id)).fetchone()
        if goal is None:
            abort(404)
        new_status = "active" if goal["status"] == "achieved" else "achieved"
        achieved_at_sql = "datetime('now', 'localtime')" if new_status == "achieved" else "NULL"
        db.execute(
            f"UPDATE savings_goals SET status = ?, achieved_at = {achieved_at_sql}, updated_at = datetime('now', 'localtime') WHERE id = ? AND user_id = ?",
            (new_status, goal_id, user_id),
        )
        log_activity(
            db,
            user_id,
            "goal_status",
            "savings_goal",
            f"Marked savings goal '{goal['title']}' as {new_status}.",
            goal_id,
        )
        db.commit()
        flash(f"Goal '{goal['title']}' marked as {new_status}.", "info")
        return redirect(url_for("savings"))

    @app.route("/savings/<int:goal_id>/delete", methods=["POST"])
    @login_required
    def delete_savings_goal(goal_id: int) -> Any:
        db = get_db()
        user_id = g.user["id"]
        goal = db.execute("SELECT id, title FROM savings_goals WHERE id = ? AND user_id = ?", (goal_id, user_id)).fetchone()
        if goal is None:
            abort(404)
        db.execute("DELETE FROM savings_goals WHERE id = ? AND user_id = ?", (goal_id, user_id))
        log_activity(db, user_id, "goal_deleted", "savings_goal", f"Deleted savings goal '{goal['title']}'.", goal_id)
        db.commit()
        flash(f"Deleted savings goal '{goal['title']}'.", "info")
        return redirect(url_for("savings"))

    # -----------------------------------------------------------------------
    # MODULE M — Activity History
    # -----------------------------------------------------------------------

    @app.route("/activity")
    @login_required
    def activity() -> Any:
        rows = get_db().execute(
            """
            SELECT * FROM activity_logs
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT 100
            """,
            (g.user["id"],),
        ).fetchall()
        return render_template("activity.html", logs=[dict(r) for r in rows])

    return app


if __name__ == "__main__":
    application = create_app()
    host = application.config["APP_HOST"]
    port = application.config["APP_PORT"]
    print(f"Serving Student Expense Tracker at http://{host}:{port}")
    # Strictly disable debug mode and automatic reloader for portable offline execution.
    application.run(host=host, port=port, debug=False, use_reloader=False, threaded=True)
