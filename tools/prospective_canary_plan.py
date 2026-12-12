"""Build the private S07.P03 dispatcher configuration without provider or ledger access."""

import argparse
from datetime import date
import json
from pathlib import Path
import pwd
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.prospective.configuration import CANARY_ROUTES, Configuration, canary_requests, code_sha256
from scripts.prospective.contracts import Manifest, SEASON_END, SEASON_START, parse_stamp, stamp

CONTROL = "/etc/bballbayes-prospective"
DATA = "/var/lib/bballbayes-prospective"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--utc-day", type=date.fromisoformat, required=True)
    parser.add_argument("--game", nargs=3, metavar=("GAME_ID", "HOME_ID", "AWAY_ID"), type=int,
                        action="append", required=True)
    parser.add_argument("--active-start", type=parse_stamp, required=True)
    parser.add_argument("--active-stop", type=parse_stamp, required=True)
    parser.add_argument("--contract-sha256", required=True)
    args = parser.parse_args()
    try:
        manifest = Manifest(SEASON_START, SEASON_END, args.contract_sha256, code_sha256(ROOT),
                            "s07-p03-canary-v1", CANARY_ROUTES, split_depth=0, schema_version="cbbd-v1")
        roles = {role: pwd.getpwnam(f"bballbayes-{user}").pw_uid
                 for role, user in (("planner", "planner"), ("broker", "dispatch"), ("canary", "canary"))}
        requests = canary_requests(args.utc_day, args.game)
        document = {
            "manifest": manifest.document(), "ledger": f"{DATA}/ledger", "state": f"{DATA}/2027",
            "approval": f"{CONTROL}/approval.json", "active_start": stamp(args.active_start),
            "active_stop": stamp(args.active_stop), "canary_games": args.game,
            "canary_requests": [json.loads(request.encoded()) for request in requests],
            **{f"{role}_uid": uid for role, uid in roles.items()},
        }
        rendered = json.dumps(document, indent=2, sort_keys=True)
        config = Configuration.from_document(json.loads(rendered))
    except (KeyError, ValueError, OSError) as error:
        parser.error(str(error))
    print(f"configuration_sha256={config.pin}", file=sys.stderr)
    print(rendered)


if __name__ == "__main__":
    main()
