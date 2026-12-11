"""Run the bundled study or analyze CSV sweeps from a VNA."""

import argparse
import os
from pathlib import Path
import sys
import tempfile

from .analysis import analyze
from .report import render_html


EXAMPLE_DIR = Path(__file__).resolve().parents[1] / "examples" / "synthetic-cable"
DEMO_SWEEPS = tuple(EXAMPLE_DIR / f"remate-{number:02d}.csv" for number in range(1, 5))
DEMO_DESCRIPTION = "Synthetic cable study with four simulated connector remates."


def _write_report(destination, html, inputs):
    if destination.suffix.lower() != ".html":
        raise ValueError("choose an HTML output filename ending in .html")
    if any(destination.resolve() == Path(source).resolve() for source in inputs):
        raise ValueError("choose an HTML output path separate from the sweep inputs")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", suffix=".tmp",
            dir=destination.parent, delete=False
        ) as stream:
            temporary = Path(stream.name)
            stream.write(html)
        os.replace(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="analyze four bundled synthetic remates")
    custom = commands.add_parser("analyze", help="analyze one CSV per connector remate")
    custom.add_argument("sweeps", nargs="+", type=Path, metavar="CSV")
    custom.add_argument("--limit-db", required=True, help="maximum insertion loss in dB")
    custom.add_argument("--allowance-db", required=True, help="symmetric per-reading allowance in dB")
    custom.add_argument("--description", default="", help="study description for the report")
    for command in (demo, custom):
        command.add_argument("--html", type=Path, metavar="FILE", help="write or replace an HTML report")
        command.add_argument("--check", action="store_true", help="exit with status 1 for REVIEW or FAIL")
    args = parser.parse_args(argv)
    if args.command == "demo":
        paths, limit, allowance = DEMO_SWEEPS, "0.80", "0.05"
        description = DEMO_DESCRIPTION
    else:
        paths, limit, allowance = args.sweeps, args.limit_db, args.allowance_db
        description = args.description
    try:
        study = analyze(paths, limit_db=limit, allowance_db=allowance)
        if args.html:
            _write_report(args.html, render_html(study, description=description), paths)
    except (ValueError, OSError) as error:
        parser.exit(2, f"{parser.prog}: {error}\n")

    if description:
        print(description)
    print(f"{study.verdict} | {len(study.runs)} sweeps | {len(study.points)} frequencies")
    counts = [f"{sum(p.verdict == label for p in study.points)} {label}"
              for label in ("PASS", "REVIEW", "FAIL")]
    print("Sampled frequencies: " + ", ".join(counts))
    widest = max(study.points, key=lambda point: point.spread_db)
    print(f"Largest remate spread: {widest.spread_db} dB at {widest.frequency_hz} Hz")
    if args.html:
        print(f"Report: {args.html.resolve()}")
    return int(args.check and study.verdict != "PASS")


if __name__ == "__main__":
    sys.exit(main())
