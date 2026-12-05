import os
import time
import requests
from typing import Optional


def google_flights_link(origin: str, dest: str, date_str: str) -> str:
    return f"https://www.google.com/travel/flights?q=Flights%20from%20{origin}%20to%20{dest}%20on%20{date_str}%20oneway&curr=EUR&hl=it"


def fetch_with_serpapi(origin: str, dest: str, date_str: str, max_stops: int, via_airports: list[str]) -> list[dict]:
    api_key = os.getenv("SERPAPI_KEY", "").strip()
    if not api_key:
        return []

    # SerpApi: stops 1 = solo diretti, 2 = max 1 scalo, 0 = qualsiasi
    stops_param = "1" if max_stops == 0 else ("2" if max_stops == 1 else "0")
    params = {
        "engine": "google_flights",
        "departure_id": origin,
        "arrival_id": dest,
        "outbound_date": date_str,
        "type": "2",  # solo andata (per poter combinare Open-Jaw!)
        "currency": "EUR",
        "hl": "it",
        "stops": stops_param,
        "sort_by": "2",  # ordina per prezzo
        "api_key": api_key,
    }
    try:
        r = requests.get("https://serpapi.com/search.json", params=params, timeout=20)
        if r.status_code != 200:
            return []
        data = r.json()
        raw_flights = (data.get("best_flights") or []) + (data.get("other_flights") or [])
        results = []
        for item in raw_flights:
            price = item.get("price")
            legs = item.get("flights", [])
            if not price or not legs:
                continue
            stops = len(legs) - 1
            if via_airports and stops > 0:
                layover_airports = [lg.get("arrival_airport", {}).get("id") for lg in legs[:-1]]
                if not any(ap in via_airports for ap in layover_airports):
                    continue
            results.append({
                "origin": origin,
                "destination": dest,
                "flight_date": date_str,
                "airline": legs[0].get("airline", "N/A"),
                "stops": stops,
                "duration_min": item.get("total_duration"),
                "price": float(price),
                "url": google_flights_link(origin, dest, date_str),
            })
        return sorted(results, key=lambda x: x["price"])[:3]
    except Exception:
        return []


def fetch_with_fast_flights(origin: str, dest: str, date_str: str, max_stops: int, via_airports: list[str]) -> list[dict]:
    try:
        from fast_flights import FlightQuery, Passengers, create_query, get_flights

        fq_kwargs = {
            "date": date_str,
            "from_airport": origin,
            "to_airport": dest,
            "max_stops": max_stops,
        }
        if via_airports and max_stops > 0:
            fq_kwargs["connecting_airports"] = via_airports

        query = create_query(
            flights=[FlightQuery(**fq_kwargs)],
            seat="economy",
            trip="one-way",
            passengers=Passengers(adults=1),
            currency="EUR",
        )
        res = get_flights(query)
        results = []
        for fl in getattr(res, "flights", []) or []:
            raw_price = str(getattr(fl, "price", "")).replace("€", "").replace(",", "").strip()
            digits = "".join(c for c in raw_price if c.isdigit() or c == ".")
            if not digits:
                continue
            results.append({
                "origin": origin,
                "destination": dest,
                "flight_date": date_str,
                "airline": getattr(fl, "name", "N/A"),
                "stops": int(getattr(fl, "stops", 0) or 0),
                "duration_min": None,
                "price": float(digits),
                "url": google_flights_link(origin, dest, date_str),
            })
        time.sleep(1.5)  # pausa gentile per evitare rate-limit
        return sorted(results, key=lambda x: x["price"])[:3]
    except Exception:
        return []


def search_oneway(origin: str, dest: str, date_str: str, max_stops: int, via_airports: list[str], provider: str = "hybrid", force_serpapi: bool = False) -> Optional[dict]:
    if provider == "serpapi" or force_serpapi:
        res = fetch_with_serpapi(origin, dest, date_str, max_stops, via_airports)
        if res:
            return res[0]
        if provider == "serpapi":
            return None

    res = fetch_with_fast_flights(origin, dest, date_str, max_stops, via_airports)
    if res:
        return res[0]

    if provider == "hybrid":
        res = fetch_with_serpapi(origin, dest, date_str, max_stops, via_airports)
        if res:
            return res[0]
    return None