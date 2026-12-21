"""Rebuild a separate, positive nonfinal schedule from pinned development captures."""

from hashlib import sha256

from scripts.prospective.contracts import Rejected, decode_json, digest, integer, parse_stamp, stamp
from scripts.prospective.historical_plan import WINDOW_ROUTES, YEARS, read_plan


def reference_rows(db, reference, route):
    for year in YEARS:
        for pin in reference["seasons"][str(year)]["captures"]:
            if pin["endpoint"] != route or not pin["used_for_reference"]:
                continue
            if decode_json(pin["params_json"]).get("season") != year:
                raise Rejected("Reference query season mismatch.")
            row = db.execute(
                "SELECT p.body FROM captures c JOIN payloads p ON p.sha256=c.payload_sha256 "
                "WHERE c.id=? AND c.method='GET' AND c.endpoint=? AND c.params_json=? AND c.payload_sha256=?",
                (pin["id"], route, pin["params_json"], pin["sha256"]),
            ).fetchone()
            if not row or sha256(row[0]).hexdigest() != pin["sha256"]:
                raise Rejected("Historical reference capture failed verification.")
            rows = decode_json(row[0])
            if any(type(r.get("season")) is not int or r["season"] != year for r in rows):
                raise Rejected("Historical reference season mismatch.")
            yield from rows


def nonfinal_schedule(db, reference_bytes, scope, plan):
    if (digest(scope) != plan["scope_sha256"]
            or sha256(reference_bytes).hexdigest() != scope["historical_plan_sha256"]):
        raise Rejected("Historical schedule source pins differ.")
    reference = decode_json(reference_bytes)
    dates = {(q.season, q.start[:10]) for q in read_plan(plan)[0] if q.route in WINDOW_ROUTES}
    finals = {str(year): {} for year in YEARS}
    extra = {}
    for game in reference_rows(db, reference, "/games"):
        season, game_id = game["season"], game["id"]
        tip = parse_stamp(game["startDate"])
        day = tip.date().isoformat()
        if game["status"] == "final":
            finals[str(season)][str(game_id)] = day
        elif (season, day) in dates:
            home, away = game["homeTeamId"], game["awayTeamId"]
            if (game["status"] not in ("scheduled", "postponed", "cancelled")
                    or not all(map(integer, (game_id, home, away))) or home == away):
                raise Rejected("Ambiguous nonfinal schedule evidence.")
            key = f"{season}/{game_id}"
            entry = [stamp(tip), home, away, game["status"]]
            if extra.setdefault(key, entry) != entry:
                raise Rejected("Conflicting nonfinal reference revisions.")
    if (any(games != scope["season_inventory"][year]["provider_proxy_final_dates"]
            for year, games in finals.items())
            or any(key.split("/")[1] in finals[key.split("/")[0]] for key in extra)):
        raise Rejected("Schedule does not reproduce the frozen final population.")
    return {"plan_sha256": digest(plan), "nonfinal": extra}
