"""Offline Batch 1 validation replay. Only aggregate diagnostics go to stdout."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
import importlib.util
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.prospective.configuration import code_sha256
from scripts.prospective.contracts import Rejected, ScopeViolation, decode_json, digest
from scripts.prospective.filesystem import immutable_write, private_bytes, private_root
from scripts.prospective.historical_engine import FAILED_QUERY, ORIGINAL_CODE
from scripts.prospective.historical_plan import (
    CLASS_ROUTES, ROSTER, ROUTES, WINDOW_ROUTES, YEARS, Query, read_plan, validate_response,
)
from scripts.prospective.historical_schedule import nonfinal_schedule, reference_rows
from scripts.prospective.schemas import check_rows
from tools.historical_acquisition import canonical_json, confirmed_plan, read_only_db

INSTALLED = Path("/opt/bballbayes-historical/app")


def installed_validator():
    if code_sha256(INSTALLED) != ORIGINAL_CODE:
        raise Rejected("Expected the original reviewed Batch 1 installation.")
    for name in ("contracts.py", "schemas.py"):
        path = Path("scripts/prospective") / name
        if (INSTALLED / path).read_bytes() != (ROOT / path).read_bytes():
            raise Rejected("Shared validator dependency changed.")
    spec = importlib.util.spec_from_file_location("original_plan", INSTALLED / "scripts/prospective/historical_plan.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.validate_response


def replay(args):
    original = installed_validator()
    scope, plan = (decode_json(private_bytes(path)) for path in (args.inventory, args.plan))
    contract = private_bytes(args.contract)
    confirmed_plan(plan, scope, contract)
    paths = decode_json(contract)["paths"]
    queries, sentinels = read_plan(plan)
    if queries[sentinels[3]] != FAILED_QUERY:
        raise Rejected("Unexpected fourth sentinel.")
    windows = {(q.route, q.season, q.start[:10]): q for q in queries if q.route in WINDOW_ROUTES}
    reference = private_bytes(args.historical / "historical-plan.json")
    grouped = defaultdict(list)
    report = {route: Counter() for route in ROUTES}
    for route in ROUTES:
        schema = paths[route]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
        report[route]["contract"] = schema.get("items", schema)["$ref"].split("/")[-1]

    def collect(route, rows):
        check_rows(route, rows)
        for row in rows:
            season = row["year" if route in CLASS_ROUTES else "season"]
            if type(season) is not int or season not in YEARS:
                raise Rejected("Unapproved replay season.")
            report[route]["cached_rows"] += 1
            if route in WINDOW_ROUTES:
                key = route, season, row["startDate"][:10]
                if key in windows:
                    grouped[windows[key]].append(row)
            else:
                original(Query(route, season), [row], scope)
                validate_response(Query(route, season), [row], scope)

    with closing(read_only_db(args.cache.resolve())) as db:
        supplement = nonfinal_schedule(db, reference, scope, plan)
        for row in reference_rows(db, decode_json(reference), "/games/teams"):
            collect("/games/teams", [row])
    files = sorted((args.historical / "raw").glob("[0-9]*.json"))
    if len(files) != 373 or sum(f.lstat().st_size for f in files) != 1_325_541_794:
        raise Rejected("Incomplete historical raw evidence.")
    for path in files:
        rows = decode_json(private_bytes(path))
        if rows:
            route = "/games/players" if "gameId" in rows[0] else ROSTER
            if route == ROSTER or len(rows) < 1000:
                collect(route, rows)
    pilot = private_bytes(args.pilot / "acquisition.json")
    if sha256(pilot).hexdigest() != decode_json(reference)["pilot_manifest_sha256"]:
        raise Rejected("Pilot manifest mismatch.")
    for pin in decode_json(pilot)["captures"]:
        if pin["endpoint"] != "/recruiting/players":
            continue
        path = args.pilot / pin["path"]
        if path.parent != args.pilot / "raw" or pin["params"]["year"] not in YEARS:
            raise Rejected("Unexpected recruiting source.")
        body = private_bytes(path)
        if sha256(body).hexdigest() != pin["sha256"]:
            raise Rejected("Recruiting capture mismatch.")
        collect(pin["endpoint"], decode_json(body))

    incident = None
    for query, rows in grouped.items():
        stats = report[query.route]
        stats["dates"] += 1
        stats["window_rows"] += len(rows)
        finals, capped = validate_response(query, rows, scope, nonfinal=supplement["nonfinal"])
        if capped:
            raise Rejected("Unexpected saturation in reconstructed day.")
        try:
            original(query, rows, scope)
        except ScopeViolation:
            stats["rejected_dates"] += 1
        original(query, finals, scope)
        stats["excluded_sides"] += len(rows) - len(finals)
        if query == queries[sentinels[3]]:
            outside = [r for r in rows if r not in finals]
            for row in outside:
                try:
                    original(query, [row], scope)
                except ScopeViolation:
                    continue
                raise Rejected("Expected isolated scope failure.")
            incident = {"rows": len(rows), "final_sides": len(finals), "excluded_sides": len(outside),
                        "excluded_games": len({r["gameId"] for r in outside}),
                        "empty_postponed_sides": sum(not r["players"] and
                            supplement["nonfinal"][f"{query.season}/{r['gameId']}"][3] == "postponed"
                            for r in outside)}
    if len(grouped) != len(windows) or not incident or not incident["excluded_sides"]:
        raise Rejected("Incident did not reproduce.")
    immutable_write(private_root(args.workspace) / "schedule.json", canonical_json(supplement).encode())
    return {"routes": report, "fourth_sentinel": incident, "nonfinal_games": len(supplement["nonfinal"]),
            "schedule_sha256": digest(supplement)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("inventory", "plan", "contract", "cache", "historical", "pilot", "workspace"):
        parser.add_argument("--" + name, type=Path, required=True)
    try:
        print(canonical_json(replay(parser.parse_args())))
    except (ValueError, TypeError, KeyError, OSError):
        parser.exit(1, "Historical replay stopped. Check private inputs and frozen pins.\n")
