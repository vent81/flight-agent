from database import get_monthly_baseline_rt, save_combo_deal
from train_service import get_train_price_eur


def estimate_bag_addon(airline_name: str, bag_table: dict) -> dict:
    up = airline_name.upper()
    for key, vals in bag_table.items():
        if key != "DEFAULT" and key.replace("_", " ") in up:
            return vals
    return bag_table["DEFAULT"]


def evaluate_combinations(out_flights: list[dict], ret_flights: list[dict], cfg: dict) -> list[dict]:
    """
    Combina tutti i voli di andata (LIS -> Italia) con tutti i ritorni (Italia -> LIS)
    della stessa coppia di date, includendo A/R diretti e Open-Jaw + Treno.
    """
    train_pairs = {(p["from_hub"], p["to_hub"]): p for p in cfg["trains"]["pairs"]}
    bag_table = cfg["baggage_estimates_per_leg_eur"]
    threshold = cfg["search"]["discount_threshold"]
    deals = []

    for out_f in out_flights:
        for ret_f in ret_flights:
            out_hub = out_f["hub"]
            ret_hub = ret_f["hub"]
            month = int(out_f["flight_date"].split("-")[1])

            train_cost = 0.0
            train_info = ""
            if out_hub != ret_hub:
                pair = train_pairs.get((out_hub, ret_hub))
                if not pair:
                    continue  # evita combinazioni geografiche scomode non configurate
                rail_ticket, rail_label = get_train_price_eur(
                    pair["origin_station"],
                    pair["dest_station"],
                    out_f["flight_date"],
                    pair["fallback_price_eur"],
                )
                train_cost = round(rail_ticket + pair.get("airport_transfer_eur", 0.0), 2)
                train_info = f"{rail_label} + transfert (~{train_cost:.0f}€)"

            total_base = round(out_f["price"] + ret_f["price"] + train_cost, 2)
            baseline = get_monthly_baseline_rt(out_hub, month)
            discount = round((baseline - total_base) / baseline, 4) if baseline > 0 else 0.0

            bag_out = estimate_bag_addon(out_f["airline"], bag_table)
            bag_ret = estimate_bag_addon(ret_f["airline"], bag_table)
            bag_10kg_est = round(bag_out["cabin_10kg"] + bag_ret["cabin_10kg"], 2)

            deal = {
                "out_date": out_f["flight_date"],
                "ret_date": ret_f["flight_date"],
                "out_hub": out_hub,
                "ret_hub": ret_hub,
                "out_route": f"{out_f['origin']}→{out_f['destination']} ({out_f['airline']}, {out_f['price']:.0f}€)",
                "ret_route": f"{ret_f['origin']}→{ret_f['destination']} ({ret_f['airline']}, {ret_f['price']:.0f}€)",
                "train_info": train_info,
                "train_cost_eur": train_cost,
                "total_base_eur": total_base,
                "bag_10kg_est_eur": bag_10kg_est,
                "total_with_trolley_eur": round(total_base + bag_10kg_est, 2),
                "baseline_eur": baseline,
                "discount_pct": round(discount * 100, 1),
                "is_hot_deal": discount >= threshold,
                "booking_links": f"{out_f['url']} | {ret_f['url']}",
                "out_url": out_f["url"],
                "ret_url": ret_f["url"],
            }
            save_combo_deal(deal)
            deals.append(deal)

    deals.sort(key=lambda d: (-d["discount_pct"], d["total_base_eur"]))
    return deals