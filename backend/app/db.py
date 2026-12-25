"""SQLite database initialization and connection management."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from app.config import DB_PATH


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS ingestion_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ledgers (
    name TEXT PRIMARY KEY,
    parent TEXT NOT NULL,
    opening_raw_str TEXT NOT NULL,
    opening_paise INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS stock_items (
    name TEXT PRIMARY KEY,
    unit TEXT NOT NULL,
    opening_qty_str TEXT NOT NULL,
    opening_value_str TEXT NOT NULL,
    opening_value_paise INTEGER NOT NULL,
    closing_qty_str TEXT NOT NULL,
    closing_value_str TEXT NOT NULL,
    closing_value_paise INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS vouchers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    voucher_number TEXT NOT NULL,
    vchtype TEXT NOT NULL,
    vdate TEXT NOT NULL,
    month TEXT NOT NULL,
    party_ledger TEXT NOT NULL,
    narration TEXT NOT NULL,
    net_balance_paise INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_vouchers_type_date ON vouchers(vchtype, vdate);
CREATE INDEX IF NOT EXISTS idx_vouchers_month ON vouchers(month);
CREATE INDEX IF NOT EXISTS idx_vouchers_number ON vouchers(voucher_number);

CREATE TABLE IF NOT EXISTS ledger_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    voucher_id INTEGER NOT NULL REFERENCES vouchers(id) ON DELETE CASCADE,
    ledger_name TEXT NOT NULL,
    amount_str TEXT NOT NULL,
    amount_paise INTEGER NOT NULL,
    is_deemed_positive TEXT NOT NULL,
    source_tag TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ledger_entries_ledger ON ledger_entries(ledger_name);
CREATE INDEX IF NOT EXISTS idx_ledger_entries_voucher ON ledger_entries(voucher_id);

CREATE TABLE IF NOT EXISTS inventory_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    voucher_id INTEGER NOT NULL REFERENCES vouchers(id) ON DELETE CASCADE,
    stock_item TEXT NOT NULL,
    rate_str TEXT NOT NULL,
    rate_unit TEXT NOT NULL,
    qty_str TEXT NOT NULL,
    qty_unit TEXT NOT NULL,
    amount_str TEXT NOT NULL,
    amount_paise INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_inventory_voucher ON inventory_entries(voucher_id);

CREATE TABLE IF NOT EXISTS bill_allocations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    voucher_id INTEGER NOT NULL REFERENCES vouchers(id) ON DELETE CASCADE,
    party_ledger TEXT NOT NULL,
    bill_name TEXT NOT NULL,
    bill_type TEXT NOT NULL,
    amount_str TEXT NOT NULL,
    amount_paise INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_bill_party_name ON bill_allocations(party_ledger, bill_name);
CREATE INDEX IF NOT EXISTS idx_bill_type ON bill_allocations(bill_type);

CREATE TABLE IF NOT EXISTS consent_scopes (
    scope_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    owner_title TEXT NOT NULL,
    lender_title TEXT NOT NULL,
    what_it_shows_lender TEXT NOT NULL,
    risk_flag_for_owner TEXT NOT NULL,
    impact_level TEXT NOT NULL,
    shared INTEGER NOT NULL,
    default_shared INTEGER NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS access_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scope_id TEXT NOT NULL REFERENCES consent_scopes(scope_id) ON DELETE CASCADE,
    reason TEXT NOT NULL,
    requested_by TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    resolved_at TEXT
);

CREATE TABLE IF NOT EXISTS lender_offers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    amount_paise INTEGER NOT NULL,
    annual_rate_pct REAL NOT NULL,
    tenure_months INTEGER NOT NULL,
    proposed_emi_paise INTEGER NOT NULL,
    verdict TEXT NOT NULL,
    verdict_title TEXT NOT NULL,
    score_earned REAL NOT NULL,
    confidence_pct INTEGER NOT NULL,
    conditions_json TEXT NOT NULL,
    note TEXT NOT NULL,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    target = db_path or DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)
    conn.commit()
