import requests
from datetime import datetime

# Codici stazione principali Trenitalia (LeFrecce BFF)
STATION_IDS = {
    "Roma Termini": 830008409,
    "Milano Centrale": 830001700,
    "Genova Piazza Principe": 830004700,
}


def get_train_price_eur(origin_station: str, dest_station: str, travel_date: str, fallback_price: float) -> tuple[float, str]:
    """
    Interroga l'API di sola lettura di LeFrecce per il giorno richiesto.
    Se non disponibile (es. data oltre il calendario ferroviario o blocco IP), usa la stima realistica.
    """
    orig_id = STATION_IDS.get(origin_station)
    dest_id = STATION_IDS.get(dest_station)
    if not orig_id or not dest_id:
        return fallback_price, f"Stima Italo/Frecciarossa ({origin_station} → {dest_station})"

    try:
        dep_dt = f"{travel_date}T09:00:00.000+01:00"
        url = "https://www.lefrecce.it/Channels.Website.BFF.WEB/website/ticket/solutions"
        payload = {
            "departureLocationId": orig_id,
            "arrivalLocationId": dest_id,
            "departureTime": dep_dt,
            "adults": 1,
            "children": 0,
            "criteria": {"frecceOnly": True, "regionalOnly": False, "noChanges": True, "order": "CHEAPEST", "limit": 10},
            "advancedSearchRequest": {"bestFare": False},
        }
        headers = {"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"}
        resp = requests.post(url, json=payload, headers=headers, timeout=8)
        if resp.status_code == 200:
            data = resp.json()
            prices = []
            for sol in data.get("solutions", []):
                s = sol.get("solution", {})
                p = s.get("price", {}).get("amount")
                if p and float(p) > 0:
                    prices.append(float(p))
            if prices:
                min_p = round(min(prices), 2)
                return min_p, f"Frecciarossa live ({origin_station} → {dest_station})"
    except Exception:
        pass

    return fallback_price, f"Stima Italo/Frecciarossa ({origin_station} → {dest_station})"