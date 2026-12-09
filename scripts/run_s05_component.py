"""Run the approved S05.04 implementation checks through ending year 2023."""

import argparse
from pathlib import Path
from time import perf_counter

from . import run_development_point_models as s04
from .s05_component import Kernel
from .s05_component_benchmark import benchmark
from .s05_component_inputs import build_inputs
from .s05_component_preflight import diagnostics, forecast_targets, pilot, reference


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("inputs", "forecasts", "reference", "pilot", "diagnostics", "benchmark"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--sensitivity", type=Path)
    parser.add_argument("--cache", type=Path, default=s04.s03.normalizer.DEFAULT_CACHE)
    parser.add_argument("--library", type=Path)
    parser.add_argument("--julia", type=Path)
    args = parser.parse_args()
    output = s04.private_directory(args.output)
    if args.stage == "inputs":
        if args.archive is None or args.sensitivity is None:
            parser.error("inputs requires the pinned S04 and sensitivity archives")
        start = perf_counter()
        build_inputs(args.archive, args.sensitivity, args.cache, output)
        print(f"Earlier input verification and normalization: {perf_counter()-start:.2f}s")
        return
    if args.library is None:
        parser.error("forecast and acceptance stages require --library")
    kernel = Kernel(args.library)
    if args.stage == "forecasts":
        forecast_targets(kernel, output)
    elif args.stage == "reference":
        if args.julia is None:
            parser.error("reference requires --julia")
        reference(kernel, output, args.julia)
    elif args.stage == "pilot":
        report = pilot(kernel, output, args.library)
        if report["selected"] is None or not report["simulation_pass"]:
            raise SystemExit("The approved simulation or draw-count gate did not pass")
    elif args.stage == "diagnostics":
        count = s04.read_json(output / "pilot.json")["selected"]
        diagnostics(kernel, output, count)
    else:
        benchmark(output, args.library)


if __name__ == "__main__":
    main()
