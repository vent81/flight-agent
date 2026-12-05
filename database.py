import sqlite3
from datetime import datetime
from pathlib import Path

DB_PATH = Path("data/flights.db")

# Medie di partenza indicative A/R Economy base (EUR) per mese su LIS <-> Italia
# Si aggiornano automaticamente mano a mano che il sistema raccoglie dati reali.
INITIAL_MONTHLY_BASELINE = {
    "milan": {1: 85, 2: 80, 3: 95, 4: 130, 5: 120, 6: 145, 7: 185, 8: 215, 9: 135, 10: 105, 11: 80, 12: 140},
    "rome":  {1: 90, 2: 85, 3: 100, 4: 135, 5: 125, 6: 150, 7: 190, 8: 220, 9: 140, 10: 110, 11: 85, 12: 145},
    "genoa": {1: 140, 2: 135, 3: 150, 4: 180, 5: 175, 6: 205, 7: 245, 8: 270, 9: 190, 10: 160, 11: 135, 12: 195},
}


def get_conn():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_conn() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS price_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            checked_at TEXT NOT NULL,
            direction TEXT NOT NULL,      -- OUTBOUND o RETURN
            hub TEXT NOT NULL,            -- milan | rome | genoa
            origin TEXT NOT NULL,
            destination TEXT NOT NULL,
            flight_date TEXT NOT NULL,
            month INTEGER NOT NULL,
            airline TEXT NOT NULL,
            stops INTEGER NOT NULL,
            duration_min INTEGER,
            base_price_eur REAL NOT NULL,
            booking_url TEXT
        );

        CREATE TABLE IF NOT EXISTS seasonal_baseline (
            hub TEXT NOT NULL,
            month INTEGER NOT NULL,
            seed_avg_rt_eur REAL NOT NULL,
            observed_avg_rt_eur REAL,
            samples_count INTEGER DEFAULT 0,
            PRIMARY KEY (hub, month)
        );

        CREATE TABLE IF NOT EXISTS combo_deals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            checked_at TEXT NOT NULL,
            out_date TEXT NOT NULL,
            ret_date TEXT NOT NULL,
            out_route TEXT NOT NULL,
            ret_route TEXT NOT NULL,
            train_info TEXT,
            train_cost_eur REAL DEFAULT 0,
            total_base_eur REAL NOT NULL,
            bag_10kg_est_eur REAL NOT NULL,
            baseline_eur REAL NOT NULL,
            discount_pct REAL NOT NULL,
            booking_links TEXT
        );

        CREATE TABLE IF NOT EXISTS alerts_sent (
            deal_key TEXT PRIMARY KEY,
            last_price REAL NOT NULL,
            sent_at TEXT NOT NULL
        );
        """)

        # Seed iniziale dei 12 mesi se vuoto
        for hub, months in INITIAL_MONTHLY_BASELINE.items():
            for month, price in months.items():
                conn.execute(
                    """INSERT OR IGNORE INTO seasonal_baseline (hub, month, seed_avg_rt_eur)
                       VALUES (?, ?, ?)""",
                    (hub, month, price),
                )


def log_flight(row: dict):
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO price_logs
               (checked_at, direction, hub, origin, destination, flight_date, month,
                airline, stops, duration_min, base_price_eur, booking_url)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                datetime.utcnow().isoformat(),
                row["direction"],
                row["hub"],
                row["origin"],
                row["destination"],
                row["flight_date"],
                int(row["flight_date"].split("-")[1]),
                row["airline"],
                row["stops"],
                row.get("duration_min"),
                row["price"],
                row.get("url", ""),
            ),
        )


def get_monthly_baseline_rt(hub: str, month: int) -> float:
    with get_conn() as conn:
        r = conn.execute(
            "SELECT seed_avg_rt_eur, observed_avg_rt_eur, samples_count FROM seasonal_baseline WHERE hub=? AND month=?",
            (hub, month),
        ).fetchone()
        if not r:
            return 120.0
        # Media ponderata: man mano che crescono i campioni reali, pesa di più la storia osservata
        if r["observed_avg_rt_eur"] and r["samples_count"] >= 5:
            weight_obs = min(0.85, r["samples_count"] / 40.0)
            return round(r["observed_avg_rt_eur"] * weight_obs + r["seed_avg_rt_eur"] * (1 - weight_obs), 2)
        return float(r["seed_avg_rt_eur"])


def refresh_observed_baselines():
    """Aggiorna le medie mensili usando i prezzi osservati (andata * 2 come stima A/R equivalente)."""
    with get_conn() as conn:
        rows = conn.execute("""
            SELECT hub, month, AVG(min_day) as avg_oneway, COUNT(*) as cnt
            FROM (
                SELECT hub, month, flight_date, MIN(base_price_eur) as min_day
                FROM price_logs
                GROUP BY hub, month, flight_date, direction
            )
            GROUP BY hub, month
        """).fetchall()
        for r in rows:
            conn.execute(
                """UPDATE seasonal_baseline
                   SET observed_avg_rt_eur = ?, samples_count = ?
                   WHERE hub = ? AND month = ?""",
                (round(r["avg_oneway"] * 2.0, 2), r["cnt"], r["hub"], r["month"]),
            )


def should_send_alert(deal_key: str, price: float) -> bool:
    with get_conn() as conn:
        r = conn.execute("SELECT last_price FROM alerts_sent WHERE deal_key=?", (deal_key,)).fetchone()
        if not r or price < r["last_price"] * 0.92:  # Avvisa se nuovo o sceso di un altro 8%
            conn.execute(
                """INSERT OR REPLACE INTO alerts_sent (deal_key, last_price, sent_at)
                   VALUES (?, ?, ?)""",
                (deal_key, price, datetime.utcnow().isoformat()),
            )
            return True
        return False


def save_combo_deal(deal: dict):
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO combo_deals
               (checked_at, out_date, ret_date, out_route, ret_route, train_info,
                train_cost_eur, total_base_eur, bag_10kg_est_eur, baseline_eur,
                discount_pct, booking_links)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                datetime.utcnow().isoformat(),
                deal["out_date"],
                deal["ret_date"],
                deal["out_route"],
                deal["ret_route"],
                deal.get("train_info", ""),
                deal.get("train_cost_eur", 0.0),
                deal["total_base_eur"],
                deal["bag_10kg_est_eur"],
                deal["baseline_eur"],
                deal["discount_pct"],
                deal["booking_links"],
            ),
        )