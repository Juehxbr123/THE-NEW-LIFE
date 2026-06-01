"""
Admin Web Panel — Flask dashboard
Start: python admin_panel.py
Then open: http://localhost:8081/admin
"""

import os
import sqlite3
from flask import Flask, render_template_string, jsonify
from dotenv import load_dotenv

load_dotenv()

app         = Flask(__name__)
DB_PATH     = os.getenv("DATABASE_PATH",   "data/bot.db")
PANEL_PORT  = int(os.getenv("ADMIN_PANEL_PORT", "8081"))
PANEL_HOST  = os.getenv("ADMIN_PANEL_HOST", "0.0.0.0")

# ── HTML ──────────────────────────────────────────────────

_HTML = """
<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>Twitter Tracker Admin</title>
  <style>
    *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
    body   { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
             background: #0f172a; color: #e2e8f0; min-height: 100vh; }
    header { background: #1e293b; border-bottom: 1px solid #334155;
             padding: 18px 24px; display: flex; align-items: center; gap: 12px; }
    header h1 { font-size: 1.25rem; color: #38bdf8; }
    main   { padding: 24px; max-width: 1400px; margin: 0 auto; }

    /* Stats grid */
    .stats { display: grid; grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
             gap: 14px; margin-bottom: 28px; }
    .card  { background: #1e293b; border: 1px solid #334155; border-radius: 12px;
             padding: 18px 16px; }
    .card .v { font-size: 2rem; font-weight: 700; color: #38bdf8; line-height: 1; }
    .card .l { font-size: .75rem; color: #64748b; margin-top: 6px;
               text-transform: uppercase; letter-spacing: .05em; }

    /* Tabs */
    .tabs { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 16px; }
    .tab  { padding: 8px 18px; border-radius: 8px; border: 1px solid #334155;
            background: #1e293b; color: #94a3b8; cursor: pointer; font-size: .875rem;
            transition: all .15s; }
    .tab:hover  { border-color: #38bdf8; color: #38bdf8; }
    .tab.active { background: #0f4c75; border-color: #38bdf8; color: #e0f2fe; }

    /* Search */
    input.search { width: 100%; max-width: 320px; padding: 8px 14px;
                   background: #1e293b; border: 1px solid #334155; border-radius: 8px;
                   color: #e2e8f0; font-size: .875rem; margin-bottom: 14px;
                   outline: none; transition: border-color .15s; }
    input.search:focus { border-color: #38bdf8; }

    /* Table */
    .table-wrap { overflow-x: auto; border-radius: 12px;
                  border: 1px solid #334155; }
    table  { width: 100%; border-collapse: collapse; font-size: .8rem; }
    th     { background: #1e293b; padding: 11px 14px; text-align: left;
             color: #7dd3fc; font-weight: 600; white-space: nowrap;
             border-bottom: 1px solid #334155; }
    td     { padding: 9px 14px; border-bottom: 1px solid #1e293b;
             white-space: nowrap; }
    tr:last-child td { border-bottom: none; }
    tbody tr:hover td { background: #1e3a5f; }

    #empty { padding: 40px; text-align: center; color: #475569; }
  </style>
</head>
<body>
<header>
  <span style="font-size:1.6rem">🐦</span>
  <h1>Twitter Tracker — Admin Panel</h1>
</header>
<main>
  <div class="stats" id="stats"></div>

  <div class="tabs" id="tabs">
    <div class="tab active" data-tab="users">Users</div>
    <div class="tab" data-tab="subscriptions">Subscriptions</div>
    <div class="tab" data-tab="tracked">Tracked</div>
    <div class="tab" data-tab="payments">Payments</div>
    <div class="tab" data-tab="referrals">Referrals</div>
  </div>

  <input class="search" id="search" placeholder="🔍 Search..." autocomplete="off">
  <div class="table-wrap" id="wrap"><div id="empty">Loading…</div></div>
</main>

<script>
  const $ = id => document.getElementById(id);

  // ─── Stats ─────────────────────────────────────────────
  async function loadStats() {
    const data = await fetch('/api/stats').then(r => r.json());
    $('stats').innerHTML = Object.entries(data).map(([k,v]) =>
      `<div class="card">
         <div class="v">${typeof v === 'number' && !Number.isInteger(v) ? '$'+v.toFixed(2) : v}</div>
         <div class="l">${k.replace(/_/g,' ')}</div>
       </div>`
    ).join('');
  }

  // ─── Table ─────────────────────────────────────────────
  function renderTable(rows) {
    const wrap = $('wrap');
    if (!rows.length) { wrap.innerHTML = '<div id="empty">No data</div>'; return; }
    const keys = Object.keys(rows[0]);
    let html = `<table><thead><tr>${keys.map(k=>`<th>${k}</th>`).join('')}</tr></thead><tbody>`;
    rows.forEach(r => {
      html += `<tr>${keys.map(k=>`<td>${r[k] ?? '—'}</td>`).join('')}</tr>`;
    });
    wrap.innerHTML = html + '</tbody></table>';
  }

  let _rows = [];
  async function loadTab(tab) {
    $('search').value = '';
    $('wrap').innerHTML = '<div id="empty">Loading…</div>';
    _rows = await fetch('/api/' + tab).then(r => r.json());
    renderTable(_rows);
  }

  // ─── Search ────────────────────────────────────────────
  $('search').addEventListener('input', function() {
    const q = this.value.toLowerCase();
    const filtered = _rows.filter(r =>
      Object.values(r).some(v => String(v).toLowerCase().includes(q))
    );
    renderTable(filtered);
  });

  // ─── Tabs ──────────────────────────────────────────────
  let activeTab = 'users';
  document.querySelectorAll('.tab').forEach(t => {
    t.addEventListener('click', () => {
      document.querySelectorAll('.tab').forEach(x => x.classList.remove('active'));
      t.classList.add('active');
      activeTab = t.dataset.tab;
      loadTab(activeTab);
    });
  });

  // ─── Init ──────────────────────────────────────────────
  loadStats();
  loadTab('users');
  setInterval(loadStats, 30_000);
</script>
</body>
</html>
"""


# ── DB helper ─────────────────────────────────────────────

def _db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _rows(sql: str) -> list:
    db  = _db()
    res = [dict(r) for r in db.execute(sql).fetchall()]
    db.close()
    return res


def _scalar(sql: str):
    db  = _db()
    val = db.execute(sql).fetchone()[0]
    db.close()
    return val


# ── Routes ────────────────────────────────────────────────

@app.route("/admin")
def admin_page():
    return render_template_string(_HTML)


@app.route("/api/stats")
def api_stats():
    return jsonify({
        "total_users":    _scalar("SELECT COUNT(*) FROM users"),
        "active_users":   _scalar("SELECT COUNT(*) FROM users WHERE is_banned=0"),
        "paid_subs":      _scalar("SELECT COUNT(*) FROM subscriptions WHERE is_active=1 AND plan!='trial'"),
        "trial_subs":     _scalar("SELECT COUNT(*) FROM subscriptions WHERE is_active=1 AND plan='trial'"),
        "unique_tracked": _scalar("SELECT COUNT(DISTINCT twitter_username) FROM tracked_accounts WHERE is_active=1"),
        "revenue_usd":    round(_scalar("SELECT COALESCE(SUM(amount),0) FROM payments WHERE status='paid'"), 2),
    })


@app.route("/api/users")
def api_users():
    return jsonify(_rows("SELECT * FROM users ORDER BY joined_at DESC"))


@app.route("/api/subscriptions")
def api_subscriptions():
    return jsonify(_rows(
        "SELECT s.*, u.username FROM subscriptions s "
        "LEFT JOIN users u ON s.tg_id=u.tg_id ORDER BY s.id DESC"
    ))


@app.route("/api/tracked")
def api_tracked():
    return jsonify(_rows(
        "SELECT ta.*, u.username FROM tracked_accounts ta "
        "LEFT JOIN users u ON ta.tg_id=u.tg_id ORDER BY ta.id DESC"
    ))


@app.route("/api/payments")
def api_payments():
    return jsonify(_rows(
        "SELECT p.*, u.username FROM payments p "
        "LEFT JOIN users u ON p.tg_id=u.tg_id ORDER BY p.id DESC"
    ))


@app.route("/api/referrals")
def api_referrals():
    return jsonify(_rows(
        "SELECT r.*, u1.username AS referrer, u2.username AS referred "
        "FROM referrals r "
        "LEFT JOIN users u1 ON r.referrer_id=u1.tg_id "
        "LEFT JOIN users u2 ON r.referred_id=u2.tg_id "
        "ORDER BY r.id DESC"
    ))


if __name__ == "__main__":
    print(f"✅  Admin panel → http://localhost:{PANEL_PORT}/admin")
    app.run(host=PANEL_HOST, port=PANEL_PORT, debug=False)