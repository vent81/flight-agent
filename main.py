import os
import yaml
import random
from datetime import date, datetime, timedelta
from database import init_db, log_flight, refresh_observed_baselines, should_send_alert
from flight_fetcher import search_oneway
from analyzer import evaluate_combinations
from dashboard_builder import build_encrypted_dashboard
from notifier import send_email, send_whatsapp, send_telegram


def pick_dates(min_days: int, max_days: int, count: int) -> list[str]:
    today = date.today()
    pool = [today + timedelta(days=d) for d in range(min_days, max_days + 1)]
    return [d.isoformat() for d in sorted(random.sample(pool, min(count, len(pool))))]


def main():
    with open("config.yaml", "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    init_db()
    origin = cfg["origin"]
    provider = cfg["search"]["provider"]
    sample_dates = pick_dates(
        cfg["search"]["min_days_ahead"],
        cfg["search"]["max_days_ahead"],
        cfg["search"]["sample_dates_per_run"],
    )

    all_deals = []
    for out_d_str in sample_dates:
        out_dt = date.fromisoformat(out_d_str)
        out_flights = []
        for hub_key, hub in cfg["hubs"].items():
            for ap in hub["airports"]:
                res = search_oneway(origin, ap, out_d_str, hub["max_stops"], hub["via_airports"], provider)
                if res:
                    res.update({"direction": "OUTBOUND", "hub": hub_key})
                    log_flight(res)
                    out_flights.append(res)

        for dur in cfg["search"]["trip_durations"]:
            ret_d_str = (out_dt + timedelta(days=dur)).isoformat()
            ret_flights = []
            for hub_key, hub in cfg["hubs"].items():
                for ap in hub["airports"]:
                    res = search_oneway(ap, origin, ret_d_str, hub["max_stops"], hub["via_airports"], provider)
                    if res:
                        res.update({"direction": "RETURN", "hub": hub_key})
                        log_flight(res)
                        ret_flights.append(res)

            if out_flights and ret_flights:
                all_deals.extend(evaluate_combinations(out_flights, ret_flights, cfg))

    refresh_observed_baselines()

    dash_secret = os.getenv("DASHBOARD_SECRET", "cambia-questa-chiave")
    build_encrypted_dashboard(dash_secret)

    dash_base_url = os.getenv("DASHBOARD_URL", "https://tuo-utente.pages.dev").rstrip("/")
    private_link = f"{dash_base_url}/#key={dash_secret}"
    wa_provider = cfg["notifications"]["whatsapp_provider"]

    hot_deals = [d for d in all_deals if d["is_hot_deal"]]
    for d in hot_deals[:3]:
        key = f"{d['out_date']}_{d['ret_date']}_{d['out_hub']}_{d['ret_hub']}"
        if should_send_alert(key, d["total_base_eur"]):
            msg = (
                f"🔥 OFFERTA VOLO -{d['discount_pct']}%!\n"
                f"📅 {d['out_date']} → {d['ret_date']}\n"
                f"🛫 {d['out_route']}\n"
                f"🛬 {d['ret_route']}\n"
                f"{'🚄 ' + d['train_info'] + chr(10) if d['train_info'] else ''}"
                f"💶 Totale base: {d['total_base_eur']}€ (con trolley ~{d['total_with_trolley_eur']}€)\n"
                f"📊 Grafici & Prenotazione:\n{private_link}"
            )
            send_telegram(msg)
            send_whatsapp(
                msg,
                provider=wa_provider,
                template_params=[f"{d['out_hub']}->{d['ret_hub']} ({d['out_date']})", str(d["total_base_eur"]), private_link],
            )
            send_email(
                f"🔥 Offerta -{d['discount_pct']}% LIS↔Italia a {d['total_base_eur']}€",
                f"<pre>{msg}</pre><p><a href='{d['out_url']}'>Prenota Andata</a> | <a href='{d['ret_url']}'>Prenota Ritorno</a></p>",
            )

    # Report periodico settimanale (Lunedì mattina) oppure riepilogo immediato se lanciato manualmente
    is_manual = os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch"
    is_weekly = (
        datetime.utcnow().weekday() == cfg["notifications"]["weekly_report_weekday"]
        and datetime.utcnow().hour < 12
    )

    if (is_weekly or (is_manual and not hot_deals)):
        if all_deals:
            best = all_deals[0]
            rep = (
                f"📊 {'Test Manuale' if is_manual else 'Report Settimanale'} LIS↔Italia\n"
                f"Miglior combinazione ora: {best['out_date']} → {best['ret_date']}\n"
                f"🛫 {best['out_route']}\n"
                f"🛬 {best['ret_route']}\n"
                f"{'🚄 ' + best['train_info'] + chr(10) if best['train_info'] else ''}"
                f"💶 {best['total_base_eur']}€ ({best['discount_pct']}% vs media)\n"
                f"📈 Grafici & Storico:\n{private_link}"
            )
        else:
            rep = (
                f"⚙️ Scansione completata (nessun volo restituito in questo giro).\n"
                f"Verifica di aver inserito SERPAPI_KEY nei Secrets se fast-flights viene limitato.\n"
                f"📈 Dashboard:\n{private_link}"
            )
        send_telegram(rep)
        send_whatsapp(rep, provider=wa_provider)
        send_email("📊 Stato Agente Voli LIS↔Italia", f"<pre>{rep}</pre>")


if __name__ == "__main__":
    main()