"""
Database module — SQLite with aiosqlite
Tables: users, subscriptions, tracked_accounts,
        account_filters, global_filters, payments,
        referrals, balances, sent_tweets
"""

import aiosqlite
import os
import json
from datetime import datetime, timedelta

DB_PATH = os.getenv("DATABASE_PATH", "data/bot.db")


# ──────────────────────────────────────────────
# INIT
# ──────────────────────────────────────────────

async def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                tg_id           INTEGER PRIMARY KEY,
                username        TEXT,
                first_name      TEXT,
                joined_at       TEXT    DEFAULT (datetime('now')),
                last_active     TEXT    DEFAULT (datetime('now')),
                is_banned       INTEGER DEFAULT 0,
                referrer_id     INTEGER DEFAULT NULL,
                last_message_ids TEXT   DEFAULT '[]'
            );

            CREATE TABLE IF NOT EXISTS subscriptions (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                tg_id        INTEGER NOT NULL,
                plan         TEXT    NOT NULL DEFAULT 'none',
                price_usd    REAL    DEFAULT 0,
                max_accounts INTEGER DEFAULT 0,
                started_at   TEXT,
                expires_at   TEXT,
                is_active    INTEGER DEFAULT 0,
                FOREIGN KEY (tg_id) REFERENCES users(tg_id)
            );

            CREATE TABLE IF NOT EXISTS tracked_accounts (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                tg_id            INTEGER NOT NULL,
                twitter_username TEXT    NOT NULL,
                added_at         TEXT    DEFAULT (datetime('now')),
                last_tweet_id    TEXT    DEFAULT NULL,
                last_checked     TEXT    DEFAULT NULL,
                is_active        INTEGER DEFAULT 1,
                UNIQUE(tg_id, twitter_username),
                FOREIGN KEY (tg_id) REFERENCES users(tg_id)
            );

            CREATE TABLE IF NOT EXISTS account_filters (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                tg_id            INTEGER NOT NULL,
                twitter_username TEXT    NOT NULL,
                include_retweets INTEGER DEFAULT 1,
                include_replies  INTEGER DEFAULT 0,
                translate_enabled INTEGER DEFAULT 0,
                show_link        INTEGER DEFAULT 1,
                keyword_filter   TEXT    DEFAULT '',
                UNIQUE(tg_id, twitter_username),
                FOREIGN KEY (tg_id) REFERENCES users(tg_id)
            );

            CREATE TABLE IF NOT EXISTS global_filters (
                tg_id             INTEGER PRIMARY KEY,
                include_retweets  INTEGER DEFAULT 1,
                include_replies   INTEGER DEFAULT 0,
                translate_enabled INTEGER DEFAULT 0,
                show_link         INTEGER DEFAULT 1,
                FOREIGN KEY (tg_id) REFERENCES users(tg_id)
            );

            CREATE TABLE IF NOT EXISTS payments (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                tg_id      INTEGER NOT NULL,
                invoice_id TEXT,
                amount     REAL,
                currency   TEXT,
                plan       TEXT,
                status     TEXT DEFAULT 'pending',
                created_at TEXT DEFAULT (datetime('now')),
                paid_at    TEXT DEFAULT NULL,
                FOREIGN KEY (tg_id) REFERENCES users(tg_id)
            );

            CREATE TABLE IF NOT EXISTS referrals (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                referrer_id     INTEGER NOT NULL,
                referred_id     INTEGER NOT NULL,
                has_paid        INTEGER DEFAULT 0,
                commission_ton  REAL    DEFAULT 0,
                commission_usdt REAL    DEFAULT 0,
                created_at      TEXT    DEFAULT (datetime('now')),
                FOREIGN KEY (referrer_id) REFERENCES users(tg_id),
                FOREIGN KEY (referred_id) REFERENCES users(tg_id)
            );

            CREATE TABLE IF NOT EXISTS balances (
                tg_id          INTEGER PRIMARY KEY,
                ton_balance    REAL DEFAULT 0,
                usdt_balance   REAL DEFAULT 0,
                ton_withdrawn  REAL DEFAULT 0,
                usdt_withdrawn REAL DEFAULT 0,
                FOREIGN KEY (tg_id) REFERENCES users(tg_id)
            );

            CREATE TABLE IF NOT EXISTS sent_tweets (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                tg_id            INTEGER NOT NULL,
                tweet_id         TEXT    NOT NULL,
                twitter_username TEXT    NOT NULL,
                sent_at          TEXT    DEFAULT (datetime('now')),
                UNIQUE(tg_id, tweet_id)
            );
        """)
        await db.commit()


# ──────────────────────────────────────────────
# USERS
# ──────────────────────────────────────────────

async def get_user(tg_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM users WHERE tg_id = ?", (tg_id,))
        return await cur.fetchone()


async def create_user(tg_id: int, username: str = None,
                      first_name: str = None, referrer_id: int = None):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR IGNORE INTO users (tg_id, username, first_name, referrer_id) VALUES (?,?,?,?)",
            (tg_id, username, first_name, referrer_id),
        )
        await db.execute("INSERT OR IGNORE INTO global_filters (tg_id) VALUES (?)", (tg_id,))
        await db.execute("INSERT OR IGNORE INTO balances      (tg_id) VALUES (?)", (tg_id,))
        await db.commit()


async def update_user_activity(tg_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE users SET last_active = datetime('now') WHERE tg_id = ?", (tg_id,)
        )
        await db.commit()


async def ban_user(tg_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET is_banned = 1 WHERE tg_id = ?", (tg_id,))
        await db.commit()


async def unban_user(tg_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET is_banned = 0 WHERE tg_id = ?", (tg_id,))
        await db.commit()


async def get_user_by_username(username: str):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM users WHERE username = ?", (username.lstrip("@"),)
        )
        return await cur.fetchone()


async def get_all_active_users():
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM users WHERE is_banned = 0")
        return await cur.fetchall()


async def save_message_ids(tg_id: int, message_ids: list):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE users SET last_message_ids = ? WHERE tg_id = ?",
            (json.dumps(message_ids), tg_id),
        )
        await db.commit()


async def get_message_ids(tg_id: int) -> list:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT last_message_ids FROM users WHERE tg_id = ?", (tg_id,)
        )
        row = await cur.fetchone()
        return json.loads(row[0]) if row and row[0] else []


# ──────────────────────────────────────────────
# SUBSCRIPTIONS
# ──────────────────────────────────────────────

async def get_subscription(tg_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """SELECT * FROM subscriptions
               WHERE tg_id = ? AND is_active = 1
               ORDER BY id DESC LIMIT 1""",
            (tg_id,),
        )
        return await cur.fetchone()


async def create_subscription(tg_id: int, plan: str, price_usd: float,
                               max_accounts: int, days: int):
    expires = (datetime.utcnow() + timedelta(days=days)).isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE subscriptions SET is_active = 0 WHERE tg_id = ?", (tg_id,)
        )
        await db.execute(
            """INSERT INTO subscriptions
               (tg_id, plan, price_usd, max_accounts, started_at, expires_at, is_active)
               VALUES (?, ?, ?, ?, datetime('now'), ?, 1)""",
            (tg_id, plan, price_usd, max_accounts, expires),
        )
        await db.commit()


async def activate_trial(tg_id: int, hours: int = 24) -> bool:
    expires = (datetime.utcnow() + timedelta(hours=hours)).isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT COUNT(*) FROM subscriptions WHERE tg_id = ? AND plan = 'trial'", (tg_id,)
        )
        if (await cur.fetchone())[0] > 0:
            return False

        await db.execute(
            "UPDATE subscriptions SET is_active = 0 WHERE tg_id = ?", (tg_id,)
        )
        await db.execute(
            """INSERT INTO subscriptions
               (tg_id, plan, price_usd, max_accounts, started_at, expires_at, is_active)
               VALUES (?, 'trial', 0, 1, datetime('now'), ?, 1)""",
            (tg_id, expires),
        )
        await db.commit()
        return True


async def check_subscription_active(tg_id: int) -> bool:
    sub = await get_subscription(tg_id)
    if not sub:
        return False
    if datetime.fromisoformat(sub["expires_at"]) < datetime.utcnow():
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute(
                "UPDATE subscriptions SET is_active = 0 WHERE tg_id = ? AND is_active = 1",
                (tg_id,),
            )
            await db.commit()
        return False
    return True


# ──────────────────────────────────────────────
# TRACKED ACCOUNTS
# ──────────────────────────────────────────────

async def get_tracked_accounts(tg_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM tracked_accounts WHERE tg_id = ? AND is_active = 1", (tg_id,)
        )
        return await cur.fetchall()


async def add_tracked_account(tg_id: int, twitter_username: str) -> bool:
    clean = twitter_username.lstrip("@").lower()
    async with aiosqlite.connect(DB_PATH) as db:
        try:
            await db.execute(
                "INSERT INTO tracked_accounts (tg_id, twitter_username) VALUES (?, ?)",
                (tg_id, clean),
            )
            await db.execute(
                "INSERT OR IGNORE INTO account_filters (tg_id, twitter_username) VALUES (?, ?)",
                (tg_id, clean),
            )
            await db.commit()
            return True
        except aiosqlite.IntegrityError:
            return False


async def remove_tracked_account(tg_id: int, twitter_username: str):
    clean = twitter_username.lstrip("@").lower()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE tracked_accounts SET is_active = 0 WHERE tg_id = ? AND twitter_username = ?",
            (tg_id, clean),
        )
        await db.commit()


async def count_tracked_accounts(tg_id: int) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT COUNT(*) FROM tracked_accounts WHERE tg_id = ? AND is_active = 1", (tg_id,)
        )
        return (await cur.fetchone())[0]


async def get_all_tracked_accounts():
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """SELECT ta.*, s.is_active AS sub_active, s.expires_at
               FROM tracked_accounts ta
               JOIN users u ON ta.tg_id = u.tg_id
               LEFT JOIN subscriptions s
                 ON ta.tg_id = s.tg_id AND s.is_active = 1
               WHERE ta.is_active = 1 AND u.is_banned = 0"""
        )
        return await cur.fetchall()


async def update_last_tweet(tg_id: int, twitter_username: str, tweet_id: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """UPDATE tracked_accounts
               SET last_tweet_id = ?, last_checked = datetime('now')
               WHERE tg_id = ? AND twitter_username = ?""",
            (tweet_id, tg_id, twitter_username),
        )
        await db.commit()


async def is_tweet_sent(tg_id: int, tweet_id: str) -> bool:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT COUNT(*) FROM sent_tweets WHERE tg_id = ? AND tweet_id = ?",
            (tg_id, tweet_id),
        )
        return (await cur.fetchone())[0] > 0


async def mark_tweet_sent(tg_id: int, tweet_id: str, twitter_username: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR IGNORE INTO sent_tweets (tg_id, tweet_id, twitter_username) VALUES (?,?,?)",
            (tg_id, tweet_id, twitter_username),
        )
        await db.commit()


# ──────────────────────────────────────────────
# FILTERS
# ──────────────────────────────────────────────

_ACCOUNT_FILTER_FIELDS = {
    "include_retweets", "include_replies",
    "translate_enabled", "show_link", "keyword_filter",
}
_GLOBAL_FILTER_FIELDS = {
    "include_retweets", "include_replies", "translate_enabled", "show_link",
}


async def get_account_filters(tg_id: int, twitter_username: str):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM account_filters WHERE tg_id = ? AND twitter_username = ?",
            (tg_id, twitter_username),
        )
        return await cur.fetchone()


async def update_account_filter(tg_id: int, twitter_username: str, field: str, value):
    if field not in _ACCOUNT_FILTER_FIELDS:
        return
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            f"UPDATE account_filters SET {field} = ? WHERE tg_id = ? AND twitter_username = ?",
            (value, tg_id, twitter_username),
        )
        await db.commit()


async def get_global_filters(tg_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM global_filters WHERE tg_id = ?", (tg_id,))
        row = await cur.fetchone()
        if not row:
            await db.execute("INSERT OR IGNORE INTO global_filters (tg_id) VALUES (?)", (tg_id,))
            await db.commit()
            cur = await db.execute("SELECT * FROM global_filters WHERE tg_id = ?", (tg_id,))
            row = await cur.fetchone()
        return row


async def update_global_filter(tg_id: int, field: str, value):
    if field not in _GLOBAL_FILTER_FIELDS:
        return
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            f"UPDATE global_filters SET {field} = ? WHERE tg_id = ?", (value, tg_id)
        )
        await db.commit()


# ──────────────────────────────────────────────
# PAYMENTS
# ──────────────────────────────────────────────

async def create_payment(tg_id: int, invoice_id: str,
                          amount: float, currency: str, plan: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO payments (tg_id, invoice_id, amount, currency, plan) VALUES (?,?,?,?,?)",
            (tg_id, invoice_id, amount, currency, plan),
        )
        await db.commit()


async def complete_payment(invoice_id: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE payments SET status='paid', paid_at=datetime('now') WHERE invoice_id=?",
            (invoice_id,),
        )
        await db.commit()
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM payments WHERE invoice_id = ?", (invoice_id,))
        return await cur.fetchone()


# ──────────────────────────────────────────────
# REFERRALS
# ──────────────────────────────────────────────

async def create_referral(referrer_id: int, referred_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR IGNORE INTO referrals (referrer_id, referred_id) VALUES (?,?)",
            (referrer_id, referred_id),
        )
        await db.commit()


async def get_referral_stats(tg_id: int) -> dict:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        total = (await (await db.execute(
            "SELECT COUNT(*) FROM referrals WHERE referrer_id = ?", (tg_id,)
        )).fetchone())[0]

        paid = (await (await db.execute(
            "SELECT COUNT(*) FROM referrals WHERE referrer_id = ? AND has_paid = 1", (tg_id,)
        )).fetchone())[0]

        comms = await (await db.execute(
            """SELECT COALESCE(SUM(commission_ton),  0) AS ton,
                      COALESCE(SUM(commission_usdt), 0) AS usdt
               FROM referrals WHERE referrer_id = ?""",
            (tg_id,),
        )).fetchone()

        bal = await (await db.execute(
            "SELECT * FROM balances WHERE tg_id = ?", (tg_id,)
        )).fetchone()

        return {
            "total_invited":  total,
            "total_paid":     paid,
            "earned_ton":     comms["ton"],
            "earned_usdt":    comms["usdt"],
            "balance_ton":    bal["ton_balance"]  if bal else 0,
            "balance_usdt":   bal["usdt_balance"] if bal else 0,
        }


async def process_referral_commission(referred_id: int, amount: float, currency: str):
    percent    = int(os.getenv("REFERRAL_PERCENT", "30"))
    commission = amount * percent / 100

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        ref = await (await db.execute(
            "SELECT * FROM referrals WHERE referred_id = ?", (referred_id,)
        )).fetchone()
        if not ref:
            return None

        referrer_id   = ref["referrer_id"]
        is_ton        = currency.lower() in ("toncoin", "ton")
        comm_field    = "commission_ton"  if is_ton else "commission_usdt"
        balance_field = "ton_balance"     if is_ton else "usdt_balance"

        await db.execute(
            f"UPDATE referrals SET has_paid=1, {comm_field}={comm_field}+? WHERE referred_id=?",
            (commission, referred_id),
        )
        await db.execute(
            f"UPDATE balances SET {balance_field}={balance_field}+? WHERE tg_id=?",
            (commission, referrer_id),
        )
        await db.commit()
        return referrer_id, commission, currency


async def withdraw_balance(tg_id: int, currency: str, amount: float) -> bool:
    is_ton         = currency.lower() in ("ton", "toncoin")
    field          = "ton_balance"    if is_ton else "usdt_balance"
    withdrawn_field= "ton_withdrawn"  if is_ton else "usdt_withdrawn"

    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(f"SELECT {field} FROM balances WHERE tg_id=?", (tg_id,))
        row = await cur.fetchone()
        if not row or row[0] < amount:
            return False
        await db.execute(
            f"""UPDATE balances
                SET {field}={field}-?, {withdrawn_field}={withdrawn_field}+?
                WHERE tg_id=?""",
            (amount, amount, tg_id),
        )
        await db.commit()
        return True


# ──────────────────────────────────────────────
# ADMIN STATS
# ──────────────────────────────────────────────

async def get_stats() -> dict:
    async with aiosqlite.connect(DB_PATH) as db:
        def q(sql):
            return db.execute(sql)

        return {
            "total_users":    (await (await q("SELECT COUNT(*) FROM users")).fetchone())[0],
            "active_users":   (await (await q("SELECT COUNT(*) FROM users WHERE is_banned=0")).fetchone())[0],
            "paid_subs":      (await (await q("SELECT COUNT(*) FROM subscriptions WHERE is_active=1 AND plan!='trial'")).fetchone())[0],
            "trial_subs":     (await (await q("SELECT COUNT(*) FROM subscriptions WHERE is_active=1 AND plan='trial'")).fetchone())[0],
            "unique_tracked": (await (await q("SELECT COUNT(DISTINCT twitter_username) FROM tracked_accounts WHERE is_active=1")).fetchone())[0],
            "total_tracked":  (await (await q("SELECT COUNT(*) FROM tracked_accounts WHERE is_active=1")).fetchone())[0],
            "total_revenue":  (await (await q("SELECT COALESCE(SUM(amount),0) FROM payments WHERE status='paid'")).fetchone())[0],
        }


async def ban_inactive_users(days: int) -> int:
    threshold = (datetime.utcnow() - timedelta(days=days)).isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "UPDATE users SET is_banned=1 WHERE last_active<? AND is_banned=0", (threshold,)
        )
        await db.commit()
        return cur.rowcount