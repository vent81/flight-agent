import os
import json
import base64
import hashlib
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from database import get_conn

OUT_HTML = Path("docs/index.html")


def build_encrypted_dashboard(secret_key: str):
    OUT_HTML.parent.mkdir(parents=True, exist_ok=True)
    with get_conn() as conn:
        baselines = [dict(r) for r in conn.execute("SELECT * FROM seasonal_baseline ORDER BY hub, month").fetchall()]
        latest_deals = [dict(r) for r in conn.execute(
            "SELECT * FROM combo_deals ORDER BY id DESC LIMIT 40"
        ).fetchall()]
        min_by_month = [dict(r) for r in conn.execute(
            """SELECT hub, month, ROUND(MIN(base_price_eur), 2) as min_oneway
               FROM price_logs WHERE direction='OUTBOUND'
               GROUP BY hub, month ORDER BY month"""
        ).fetchall()]

    payload = json.dumps({
        "generated_at": latest_deals[0]["checked_at"] if latest_deals else "",
        "baselines": baselines,
        "min_by_month": min_by_month,
        "deals": latest_deals,
    }, ensure_ascii=False).encode("utf-8")

    # Cifratura AES-256-GCM compatibile direttamente con Web Crypto API del browser
    key = hashlib.sha256(secret_key.encode("utf-8")).digest()
    nonce = os.urandom(12)
    ct = AESGCM(key).encrypt(nonce, payload, None)

    nonce_b64 = base64.b64encode(nonce).decode("ascii")
    ct_b64 = base64.b64encode(ct).decode("ascii")

    html = f"""<!DOCTYPE html>
<html lang="it">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Flight Hunter PT↔IT | Area Privata</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.3/dist/chart.umd.min.js"></script>
<style>
  body {{ font-family: system-ui, -apple-system, sans-serif; background:#0f172a; color:#e2e8f0; margin:0; padding:16px; }}
  .card {{ background:#1e293b; border-radius:12px; padding:16px; margin-bottom:16px; box-shadow:0 4px 12px rgba(0,0,0,.3); }}
  .badge {{ display:inline-block; padding:3px 8px; border-radius:999px; font-size:12px; font-weight:700; }}
  .hot {{ background:#16a34a; color:#fff; }}
  .normal {{ background:#334155; color:#cbd5e1; }}
  table {{ width:100%; border-collapse:collapse; font-size:14px; }}
  th, td {{ padding:10px 8px; border-bottom:1px solid #334155; text-align:left; }}
  a {{ color:#38bdf8; text-decoration:none; }}
  input, button {{ padding:10px 14px; border-radius:8px; border:none; font-size:15px; }}
  button {{ background:#2563eb; color:#fff; cursor:pointer; font-weight:600; }}
</style>
</head>
<body>
<div id="lock-screen" class="card" style="max-width:420px;margin:60px auto;text-align:center;">
  <h2>🔒 Dashboard Voli Privata</h2>
  <p style="color:#94a3b8;font-size:14px;">Inserisci la chiave o apri il link inviato su WhatsApp.</p>
  <input id="pwd" type="password" placeholder="Chiave segreta..." style="width:80%;margin-bottom:10px;">
  <br><button onclick="unlock(document.getElementById('pwd').value)">Sblocca</button>
  <p id="err" style="color:#f87171;font-size:13px;"></p>
</div>

<div id="app" style="display:none;max-width:1100px;margin:0 auto;">
  <div class="card">
    <h1 style="margin:0 0 6px;">✈️ Lisbona ↔ Italia — Monitor Prezzi & Storico</h1>
    <div id="meta" style="color:#94a3b8;font-size:13px;"></div>
  </div>
  <div class="card">
    <h3>📊 Prezzo Medio Annuale vs Minimi Rilevati (Milano / Roma / Genova)</h3>
    <canvas id="yearChart" height="110"></canvas>
  </div>
  <div class="card" style="overflow-x:auto;">
    <h3>🔥 Ultime Combinazioni (Voli A/R & Open-Jaw + Treno)</h3>
    <table id="dealsTable">
      <thead>
        <tr>
          <th>Date</th><th>Andata</th><th>Ritorno</th><th>Treno</th>
          <th>Totale Base</th><th>+Trolley 10kg</th><th>Sconto vs Media</th><th>Link</th>
        </tr>
      </thead>
      <tbody></tbody>
    </table>
  </div>
</div>

<script>
const NONCE_B64 = "{nonce_b64}";
const CT_B64 = "{ct_b64}";

function b64ToBytes(b64) {{
  const bin = atob(b64);
  return Uint8Array.from(bin, c => c.charCodeAt(0));
}}

async function unlock(secret) {{
  try {{
    const keyHash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(secret));
    const key = await crypto.subtle.importKey("raw", keyHash, "AES-GCM", false, ["decrypt"]);
    const dec = await crypto.subtle.decrypt({{ name: "AES-GCM", iv: b64ToBytes(NONCE_B64) }}, key, b64ToBytes(CT_B64));
    const data = JSON.parse(new TextDecoder().decode(dec));
    document.getElementById("lock-screen").style.display = "none";
    document.getElementById("app").style.display = "block";
    renderDashboard(data);
  }} catch (e) {{
    document.getElementById("err").innerText = "Chiave non valida.";
  }}
}}

function renderDashboard(data) {{
  document.getElementById("meta").innerText = "Ultimo aggiornamento UTC: " + (data.generated_at || "N/D");
  const months = ["Gen","Feb","Mar","Apr","Mag","Giu","Lug","Ago","Set","Ott","Nov","Dic"];
  const series = (hub) => Array.from({{length:12}}, (_, i) => {{
    const r = data.baselines.find(b => b.hub === hub && b.month === i + 1);
    return r ? (r.observed_avg_rt_eur || r.seed_avg_rt_eur) : null;
  }});

  new Chart(document.getElementById("yearChart"), {{
    type: "line",
    data: {{
      labels: months,
      datasets: [
        {{ label: "Milano (Media A/R €)", data: series("milan"), borderColor: "#38bdf8", tension: 0.3 }},
        {{ label: "Roma (Media A/R €)", data: series("rome"), borderColor: "#fbbf24", tension: 0.3 }},
        {{ label: "Genova (Media A/R €)", data: series("genoa"), borderColor: "#c084fc", tension: 0.3 }}
      ]
    }},
    options: {{ plugins: {{ legend: {{ labels: {{ color: "#e2e8f0" }} }} }}, scales: {{ x: {{ ticks: {{ color: "#94a3b8" }} }}, y: {{ ticks: {{ color: "#94a3b8" }} }} }} }}
  }});

  const tbody = document.querySelector("#dealsTable tbody");
  data.deals.forEach(d => {{
    const links = (d.booking_links || "").split(" | ");
    const badge = d.discount_pct >= 50 ? `<span class="badge hot">-${{d.discount_pct}}%</span>` : `<span class="badge normal">${{d.discount_pct}}%</span>`;
    tbody.innerHTML += `<tr>
      <td>${{d.out_date}}<br>${{d.ret_date}}</td>
      <td>${{d.out_route}}</td>
      <td>${{d.ret_route}}</td>
      <td>${{d.train_info || "—"}}</td>
      <td><b>${{d.total_base_eur}} €</b></td>
      <td>${{(d.total_base_eur + d.bag_10kg_est_eur).toFixed(0)}} €</td>
      <td>${{badge}}</td>
      <td><a href="${{links[0] || '#'}}" target="_blank">Andata</a> · <a href="${{links[1] || '#'}}" target="_blank">Ritorno</a></td>
    </tr>`;
  }});
}}

// Auto-sblocco tramite #key=... inviato da WhatsApp
if (location.hash.startsWith("#key=")) {{
  unlock(decodeURIComponent(location.hash.slice(5)));
}}
</script>
</body>
</html>"""
    OUT_HTML.write_text(html, encoding="utf-8")