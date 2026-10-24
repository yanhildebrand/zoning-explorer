"""Command-line entry point: ``zx <stage>`` (or ``python -m zoning <stage>``)."""

from __future__ import annotations

import argparse
import logging
import shutil
import time

from . import config


def stage_aoi(args):
    from . import aoi

    aoi.build(force=args.force)


def stage_download(args):
    from . import aoi, sources

    meta = aoi.build()
    b = meta["context_bounds_ll"]
    bl = (b[0] - 0.01, b[1] - 0.01, b[2] + 0.01, b[3] + 0.01)
    sources.fetch_worldcover(bl)
    sources.fetch_hansen(bl)
    sources.fetch_biomass(bl)
    sources.fetch_dem(bl)
    sources.fetch_bii(bl)
    sources.fetch_osm(bl)
    sources.fetch_gbif(config.load("features")["species"])


def stage_check(args):
    from . import gbif_check

    gbif_check.run()


def stage_layers(args):
    from . import layers

    layers.build(force=args.force)


def stage_problem(args):
    from . import problem

    problem.build(force=args.force)


def stage_solve(args):
    from . import scenarios

    scenarios.run(force=args.force)


def stage_export(args):
    from . import export

    export.build(force=args.force)


def stage_figures(args):
    from . import figures

    figures.build(force=args.force)


def stage_methods(args):
    import typst

    pdf = config.ROOT / "docs" / "methods.pdf"
    typst.compile(str(config.ROOT / "docs" / "methods.typ"), output=str(pdf), root=str(config.ROOT))
    shutil.copyfile(pdf, config.ROOT / "app" / "methods.pdf")  # served next to the app


def stage_crosscheck(args):
    from . import crosscheck

    crosscheck.run()


STAGES = {
    "aoi": stage_aoi,
    "download": stage_download,
    "layers": stage_layers,
    "check": stage_check,
    "problem": stage_problem,
    "solve": stage_solve,
    "export": stage_export,
    "figures": stage_figures,
    "methods": stage_methods,
    "crosscheck": stage_crosscheck,
}
OPTIONAL = {"crosscheck"}  # needs R + prioritizr; not part of `zx all`


def main(argv=None):
    p = argparse.ArgumentParser(prog="zx", description=__doc__)
    p.add_argument("stage", choices=[*STAGES, "all"])
    p.add_argument("--force", action="store_true", help="rebuild even if outputs exist")
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )
    config.ensure_dirs()
    todo = [s for s in STAGES if s not in OPTIONAL] if args.stage == "all" else [args.stage]
    for name in todo:
        t = time.time()
        logging.getLogger("zx").info("== %s", name)
        STAGES[name](args)
        logging.getLogger("zx").info("== %s done in %.1fs", name, time.time() - t)


if __name__ == "__main__":
    main()
