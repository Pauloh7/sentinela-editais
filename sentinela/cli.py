"""Command line: collects, verifies, cross-checks against the PNCP and builds the panel.

Usage::

    sentinela collect cities.yaml data
    sentinela collect cities.yaml data --city Andradina --no-pncp
    sentinela collect cities.yaml data --concurrent-portals 1
    sentinela reverify data/runs/20261219T001341 data
    sentinela pncp data/runs/20261219T001341 cities.yaml
    sentinela list cities.yaml data site
    sentinela dataset cities.yaml data site
    sentinela feed data site
    sentinela metrics data
    sentinela coverage data/runs/20261219T001341/result.json
    sentinela candidates cities.yaml candidates.yaml out --limit 10
    sentinela agencies 3502101

``python -m sentinela.cli`` works the same without installing the package. ``--log-format json`` (before the
command) writes one JSON object per line instead of text.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from typing import NamedTuple

from sentinela import coverage, log
from sentinela.candidates import report, run_candidates
from sentinela.dataset import build_dataset
from sentinela.feed import build_feed
from sentinela.listing import build_list
from sentinela.metrics import markdown_table, run_history
from sentinela.pncp import municipality_agencies
from sentinela.runner import (
    CONCURRENT_PORTALS,
    collect,
    download_pncp_for_run,
    reverify,
)


def _collect(args: argparse.Namespace) -> None:
    """Run ``collect`` and print the folder of the run."""
    folder = collect(args.cities, args.data, args.city, not args.without_pncp, args.concurrent_portals)
    print(f"result in {folder}")


def _reverify(args: argparse.Namespace) -> None:
    """Run ``reverify``."""
    reverify(args.run, args.data)


def _pncp(args: argparse.Namespace) -> None:
    """Run ``pncp``."""
    download_pncp_for_run(args.run, args.cities)


def _list(args: argparse.Namespace) -> None:
    """Run ``list`` and print the path of the page."""
    print(f"list in {build_list(args.cities, args.data, args.destination)}")


def _dataset(args: argparse.Namespace) -> None:
    """Run ``dataset`` and print the path of the Parquet file."""
    print(f"dataset in {build_dataset(args.cities, args.data, args.destination)}")


def _feed(args: argparse.Namespace) -> None:
    """Run ``feed`` and print the path of the feed."""
    print(f"feed in {build_feed(args.data, args.destination)}")


def _candidates(args: argparse.Namespace) -> None:
    """Run ``candidates`` and print the report."""
    print(report(run_candidates(args.cities, args.candidates, args.destination, args.limit)))


def _metrics(args: argparse.Namespace) -> None:
    """Print the cost of the stored runs, or of the last ones."""
    history = run_history(args.data)
    print(markdown_table(history[-args.last :] if args.last else history))


def _coverage(args: argparse.Namespace) -> None:
    """Print the PNCP coverage of a ``result.json``."""
    print(coverage.report(json.loads(args.result.read_text(encoding="utf-8"))))


def _agencies(args: argparse.Namespace) -> None:
    """Print the CNPJ and the name of each agency of a municipality."""
    today = date.today()
    agencies = municipality_agencies(args.ibge, today - timedelta(days=args.days), today)
    for cnpj, corporate_name in sorted(agencies.items()):
        print(cnpj, corporate_name)


class Command(NamedTuple):
    """A command of the program."""

    run: Callable[[argparse.Namespace], None]
    paths: tuple[str, ...]
    """Positional arguments that are paths, in order."""
    help: str


COMMANDS = {
    "collect": Command(_collect, ("cities", "data"), "collect, verify and build the panel"),
    "reverify": Command(_reverify, ("run", "data"), "apply the current rules to a stored run"),
    "pncp": Command(_pncp, ("run", "cities"), "download the PNCP for a stored run"),
    "list": Command(_list, ("cities", "data", "destination"), "build the page with every notice of the baseline"),
    "dataset": Command(
        _dataset,
        ("cities", "data", "destination"),
        "write notices.parquet (typed) and the JSON Schemas of the run files",
    ),
    "feed": Command(_feed, ("data", "destination"), "build the Atom feed with the changes of the latest runs"),
    "candidates": Command(
        _candidates, ("cities", "candidates", "destination"), "test candidate city halls for cities.yaml"
    ),
    "metrics": Command(_metrics, ("data",), "print what each stored run cost, as a Markdown table"),
    "coverage": Command(_coverage, ("result",), "print how many PNCP purchases each portal lists, as Markdown"),
    "agencies": Command(_agencies, (), "list the agencies of a municipality on the PNCP"),
}
"""Commands by name, in the order the help shows them."""


def _parser() -> argparse.ArgumentParser:
    """Build the parser: the paths of each command come from ``COMMANDS``, and its options are added here.

    Returns:
        The parser of the whole command line.
    """
    parser = argparse.ArgumentParser(
        prog="sentinela", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--log-format", choices=("text", "json"), default="text")
    subparsers = parser.add_subparsers(dest="command", required=True)
    commands = {name: subparsers.add_parser(name, help=command.help) for name, command in COMMANDS.items()}
    for name, command in COMMANDS.items():
        for path in command.paths:
            commands[name].add_argument(path, type=Path)
    commands["collect"].add_argument("--city")
    commands["collect"].add_argument("--no-pncp", dest="without_pncp", action="store_true")
    commands["collect"].add_argument("--concurrent-portals", type=int, default=CONCURRENT_PORTALS)
    commands["candidates"].add_argument("--limit", type=int, help="maximum number of candidates to test")
    commands["metrics"].add_argument("--last", type=int, help="only the most recent runs")
    commands["agencies"].add_argument("ibge")
    commands["agencies"].add_argument("--days", type=int, default=120)
    return parser


def main(argv: list[str] | None = None) -> None:
    """Entry point of the command line.

    Args:
        argv: Arguments without the program name; the process arguments by default.
    """
    args = _parser().parse_args(argv)
    log.configure(json_format=args.log_format == "json")
    COMMANDS[args.command].run(args)


if __name__ == "__main__":
    main()
