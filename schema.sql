-- Student Expense & Budget Tracker - SQLite Schema
-- Normalized relational schema with foreign keys, constraints, and indexes.
-- All monetary values are stored as integer paise (1 INR = 100 paise)
-- to avoid floating-point rounding errors.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL CHECK (length(trim(full_name)) >= 2),
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    college TEXT NOT NULL DEFAULT '',
    semester TEXT NOT NULL DEFAULT '',
    theme_preference TEXT NOT NULL DEFAULT 'system'
        CHECK (theme_preference IN ('system', 'light', 'dark')),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    name TEXT NOT NULL CHECK (length(trim(name)) >= 1),
    kind TEXT NOT NULL CHECK (kind IN ('expense', 'income')),
    color TEXT NOT NULL DEFAULT '#16856B',
    icon TEXT NOT NULL DEFAULT 'tag',
    is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_categories_user_name_kind
    ON categories (user_id, lower(trim(name)), kind);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    category_id INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('expense', 'income')),
    title TEXT NOT NULL CHECK (length(trim(title)) >= 1),
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    txn_date TEXT NOT NULL CHECK (length(txn_date) = 10),
    payment_method TEXT NOT NULL
        CHECK (payment_method IN ('Cash', 'UPI', 'Debit Card', 'Credit Card', 'Other')),
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY (category_id) REFERENCES categories (id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_transactions_user_date
    ON transactions (user_id, txn_date DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_transactions_user_kind_date
    ON transactions (user_id, kind, txn_date DESC);

CREATE INDEX IF NOT EXISTS idx_transactions_category
    ON transactions (category_id);

CREATE TABLE IF NOT EXISTS budgets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    year_month TEXT NOT NULL CHECK (length(year_month) = 7),
    amount_paise INTEGER NOT NULL CHECK (amount_paise >= 0),
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    UNIQUE (user_id, year_month),
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_budgets_user_month
    ON budgets (user_id, year_month DESC);

CREATE TABLE IF NOT EXISTS savings_goals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    title TEXT NOT NULL CHECK (length(trim(title)) >= 1),
    target_paise INTEGER NOT NULL CHECK (target_paise > 0),
    target_date TEXT,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'achieved')),
    notes TEXT NOT NULL DEFAULT '',
    achieved_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_savings_goals_user
    ON savings_goals (user_id, status, id DESC);

CREATE TABLE IF NOT EXISTS savings_contributions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    goal_id INTEGER NOT NULL,
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    contribution_date TEXT NOT NULL CHECK (length(contribution_date) = 10),
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY (goal_id) REFERENCES savings_goals (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_savings_contrib_goal
    ON savings_contributions (goal_id, contribution_date DESC);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    notif_key TEXT NOT NULL,
    level TEXT NOT NULL DEFAULT 'info'
        CHECK (level IN ('info', 'warning', 'danger', 'success')),
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    is_read INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    UNIQUE (user_id, notif_key),
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_notifications_user_read
    ON notifications (user_id, is_read, created_at DESC);

CREATE TABLE IF NOT EXISTS activity_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id INTEGER,
    summary TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_activity_logs_user_date
    ON activity_logs (user_id, created_at DESC, id DESC);
