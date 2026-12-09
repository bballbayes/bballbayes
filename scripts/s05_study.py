"""Run bounded S05 reference and approximation panels on authorized local inputs."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
from pathlib import Path
from subprocess import run
from time import perf_counter

from . import s05_pilot as hmc
from . import run_development_point_models as archive
from .s05_probe import columns, structural

PANELS = ("synthetic", "early", "late", "wider")
FIXTURE_COUNT = 6
APPROXIMATIONS = ("laplace", "vi", "smc")


def panel_inputs(name, root):
    if name == "synthetic":
        panel = hmc.synthetic_panel(12, 240)
        fixtures = tuple((i, (i + 5) % panel.teams, i % 2) for i in range(FIXTURE_COUNT))
        return panel, fixtures
    count = 320 if name == "early" else 5000
    panel = hmc.empirical_panel(root, count)
    regime, = hmc.inner_input(root, hmc.EARLIER_SEASON)["regimes"]
    available = regime["history"][count - 1]["available"]
    roster = {team: index for index, team in enumerate(regime["roster"])}
    fixtures = []
    for target in regime["targets"]:
        cutoff = archive.s03.policy.utc_time(target["cutoff_utc"]).timestamp()
        if cutoff >= available and target["venue"] is not None:
            fixtures.append((roster[target["home_team_id"]], roster[target["away_team_id"]],
                             int(target["venue"] == "home")))
            if len(fixtures) == FIXTURE_COUNT:
                return panel, tuple(fixtures)
    raise ValueError("Insufficient post-history targets")


def monitored_state(row, context, fixtures):
    for name, scale in (("pace", context.league_pace_scale), ("rate", context.league_rate_scale)):
        yield row[f"league_{name}_raw"] * scale
    for h, a, _ in fixtures:
        for block, scale in enumerate((context.offense_scale, context.defense_scale,
                                       context.team_pace_scale)):
            yield scale * (row[f"team_{block}_{h}"] - row[f"team_{block}_{a}"])


def export_model(directory, panel, context, fixtures):
    with (directory / "context.tsv").open("w") as out:
        print(*(getattr(context, key) for key, _ in context._fields_), sep="\t", file=out)
    for filename, rows in (("games.tsv", panel.games), ("fixtures.tsv", fixtures)):
        with (directory / filename).open("w") as out:
            csv.writer(out, delimiter="\t").writerows(rows)


def reference(panel, context, fixtures, args):
    monitor = columns(panel.teams, fixtures)
    work = [(args.solver, panel, True, args.multiplier, args.warmup, args.samples, seed,
             monitor, args.metric) for seed in hmc.SEEDS]
    start = perf_counter()
    if args.jobs == 1:
        chains = list(map(hmc.chain, work))
    else:
        with ProcessPoolExecutor(max_workers=args.jobs) as executor:
            chains = list(executor.map(hmc.chain, work))
    seconds = perf_counter() - start
    parameters = []
    with (args.directory / "hmc.tsv").open("w") as out:
        for c, chain in enumerate(chains):
            draws = chain.pop("monitors")
            names = tuple(draws)
            quantities = []
            for values in zip(*draws.values()):
                row = dict(zip(names, values))
                state = tuple(monitored_state(row, context, fixtures))
                structural_params = [v for h, a, _ in fixtures for v in structural(context, row, h, a)]
                quantities.append(state)
                print(c, *state, *structural_params, sep="\t", file=out)
            parameters.append(quantities)
    quality = [hmc.chain_quality(chains) for chains in zip(*(zip(*p) for p in parameters))]
    return {"seconds": seconds, "chains": chains, "parameters": quality,
            "cpu_seconds": sum(c["cpu_seconds"] for c in chains),
            "qualified_parameters": good_quality(quality)
            and all(c["divergences"] == 0 for c in chains)}


def good_quality(quality):
    return all(row["rank_rhat"] is not None and row["rank_rhat"] < 1.01
               and min(row["bulk_ess"], row["tail_ess"]) >= 400 for row in quality)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("reference", "approximate", "numerical", "profile",
                                          "compare"))
    parser.add_argument("--panel", choices=PANELS, required=True)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--solver", type=Path, required=True)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--jobs", type=int, choices=(1, 4), default=4)
    parser.add_argument("--warmup", type=int, default=600)
    parser.add_argument("--samples", type=int, default=2400)
    parser.add_argument("--metric", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--julia", default="julia")
    args = parser.parse_args()
    args.directory = archive.private_directory(args.directory)
    args.solver = args.solver.resolve(strict=True)
    args.multiplier = 2 if args.panel == "wider" else 1
    if args.stage == "reference":
        panel, fixtures = panel_inputs(args.panel, args.archive)
        context = panel.conditional(True, args.multiplier)
        export_model(args.directory, panel, context, fixtures)
        result = reference(panel, context, fixtures, args)
        archive.private_json(args.directory / "hmc.json", result)
        print(args.panel, result["seconds"], result["qualified_parameters"], flush=True)
    elif args.stage in ("approximate", "numerical", "profile"):
        run([args.julia, "--startup-file=no", "--threads=1", "tools/s05_approximate.jl",
             str(args.directory), str(args.solver), args.stage], check=True)
    else:
        from .s05_agreement import compare
        compare(args.directory, args.solver)


if __name__ == "__main__":
    main()
