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
from datetime import date, timedelta
from pathlib import Path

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


def main(argv: list[str] | None = None) -> None:
    """Entry point of the command line.

    Args:
        argv: Arguments without the program name; the process arguments by default.
    """
    parser = argparse.ArgumentParser(
        prog="sentinela", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--log-format", choices=("text", "json"), default="text")
    sub = parser.add_subparsers(dest="command", required=True)
    p_collect = sub.add_parser("collect", help="collect, verify and build the panel")
    p_collect.add_argument("cities", type=Path)
    p_collect.add_argument("data", type=Path)
    p_collect.add_argument("--city")
    p_collect.add_argument("--no-pncp", dest="without_pncp", action="store_true")
    p_collect.add_argument("--concurrent-portals", type=int, default=CONCURRENT_PORTALS)
    p_reverify = sub.add_parser("reverify", help="apply the current rules to a stored run")
    p_reverify.add_argument("run", type=Path)
    p_reverify.add_argument("data", type=Path)
    p_pncp = sub.add_parser("pncp", help="download the PNCP for a stored run")
    p_pncp.add_argument("run", type=Path)
    p_pncp.add_argument("cities", type=Path)
    p_list = sub.add_parser("list", help="build the page with every notice of the baseline")
    p_list.add_argument("cities", type=Path)
    p_list.add_argument("data", type=Path)
    p_list.add_argument("destination", type=Path)
    p_dataset = sub.add_parser("dataset", help="write notices.parquet (typed) and the JSON Schemas of the run files")
    p_dataset.add_argument("cities", type=Path)
    p_dataset.add_argument("data", type=Path)
    p_dataset.add_argument("destination", type=Path)
    p_feed = sub.add_parser("feed", help="build the Atom feed with the changes of the latest runs")
    p_feed.add_argument("data", type=Path)
    p_feed.add_argument("destination", type=Path)
    p_candidates = sub.add_parser("candidates", help="test candidate city halls for cities.yaml")
    p_candidates.add_argument("cities", type=Path)
    p_candidates.add_argument("candidates", type=Path)
    p_candidates.add_argument("destination", type=Path)
    p_candidates.add_argument("--limit", type=int, help="maximum number of candidates to test")
    p_metrics = sub.add_parser("metrics", help="print what each stored run cost, as a Markdown table")
    p_metrics.add_argument("data", type=Path)
    p_metrics.add_argument("--last", type=int, help="only the most recent runs")
    p_coverage = sub.add_parser("coverage", help="print how many PNCP purchases each portal lists, as Markdown")
    p_coverage.add_argument("result", type=Path)
    p_agencies = sub.add_parser("agencies", help="list the agencies of a municipality on the PNCP")
    p_agencies.add_argument("ibge")
    p_agencies.add_argument("--days", type=int, default=120)
    args = parser.parse_args(argv)
    log.configure(json_format=args.log_format == "json")

    if args.command == "collect":
        folder = collect(args.cities, args.data, args.city, not args.without_pncp, args.concurrent_portals)
        print(f"result in {folder}")
    elif args.command == "reverify":
        reverify(args.run, args.data)
    elif args.command == "pncp":
        download_pncp_for_run(args.run, args.cities)
    elif args.command == "list":
        print(f"list in {build_list(args.cities, args.data, args.destination)}")
    elif args.command == "dataset":
        print(f"dataset in {build_dataset(args.cities, args.data, args.destination)}")
    elif args.command == "candidates":
        print(report(run_candidates(args.cities, args.candidates, args.destination, args.limit)))
    elif args.command == "feed":
        print(f"feed in {build_feed(args.data, args.destination)}")
    elif args.command == "coverage":
        print(coverage.report(json.loads(args.result.read_text(encoding="utf-8"))))
    elif args.command == "metrics":
        history = run_history(args.data)
        print(markdown_table(history[-args.last :] if args.last else history))
    else:
        today = date.today()
        agencies = municipality_agencies(args.ibge, today - timedelta(days=args.days), today)
        for cnpj, corporate_name in sorted(agencies.items()):
            print(cnpj, corporate_name)


if __name__ == "__main__":
    main()
