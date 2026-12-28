# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [semantic versioning](https://semver.org/). The command line, the files a run writes (`result.json`, `notices.jsonl`, the baselines) and their [JSON Schemas](sentinela/schemas/) are the public interface.

## [Unreleased]

### Added

- One GitHub issue per city that ends `error` or `suspicious`, or whose PNCP query fails for 3 runs in a row, and one for a run that does not finish. A run that proves the city again closes it.

### Fixed

- `notices.parquet`: the dates no longer have a time zone, because the portals' dates come without one. They all had -03:00, which is the wrong instant under daylight saving time (it ended in 2019) and for local times in Mato Grosso do Sul (UTC-4). The day and the time are the same as before.
- `sentinela coverage` counted the PNCP purchases of a city whose collection ended `error` or `suspicious` as not found on its portal. Those cities no longer enter any count, and the report names every city left out, with the reason.

## [0.3.0] - 2026-12-21

### Changed

- The panel gives one line, which opens, to all the cities with no change, instead of one line each.
- New layout for the panel and the notice list: a navigation bar with every published file, the result of the run in one sentence, one block per city, a bar with the PNCP purchases found, light and dark colors, and rows that fit a phone. The pages still make no outside request.
- The notice list opens with the 100 newest notices, 48 KB instead of 11.8 MB. The full list is in `notices.js`, next to the page (1.4 MB compressed), and is asked for on the first search, filter or "Show more". If it does not load, or is from another collection, the page says so instead of showing no result.
- No function above a cyclomatic complexity of 10, checked in CI.
- The panel says "matched by a looser key" instead of "matched with process lacking the year": the looser keys are no longer only about the year.
- [The coverage report](docs/pncp-coverage.md) is now about the 37 cities, on Dec 21, 2026.

### Added

- `scripts/recheck_pncp.py`: applies the current PNCP rules to a run already published, without the network, and measures the subject pattern (`--measure`).

### Fixed

- PNCP cross-check of Instar cities: purchase numbers in other forms (`PCE 87`, `139 | Processo 8271`, `045/26`), numbers swapped with the year, and a single number in common backed by the subject and the date. On run `20261221T111628`, purchases found go from 305 to 453, and competitive ones not found from 125 to 63 ([report](docs/pncp-coverage.md)).
- A process that only repeats the purchase number no longer matches an old notice about something else (Iepê, purchases 28 and 31), nor does the process alone (Costa Rica, purchase 201; Itápolis, 52 and 54).

## [0.2.0] - 2026-12-21

### Added

- Second portal vendor: the Assesi municipal sites (`portal: assesi` in `cities.yaml`). Three independent counts per page (rows, detail links, TCE-PB microdata), the JSON export of the whole list as the second reading, matched item by item, and `confirmed_empty` only with the site's own message and an empty export. Five city halls in the daily run (Tartarugalzinho, Tacima, Serraria, Riachão and Canindé).
- PNCP records kept between runs in `data/pncp/`, with one query per state for the missing days instead of 60 days per city again. Checked against the per-CNPJ query on real data for 17 cities of SP and 9 of MG before the change.
- The PNCP cross-check of Assesi cities, by number/year and method family.
- `sentinela dataset`: `notices.parquet` with typed columns (timestamps, `decimal(15, 2)`), published on the site.
- JSON Schemas of `result.json` and of each line of `notices.jsonl`, shipped with the package.
- `sentinela coverage`: how many of the purchases each city hall sent to the PNCP its portal lists, and [the report of Dec 20, 2026](docs/pncp-coverage.md).
- `sentinela metrics` and the cost of each run in `result.json` (requests and seconds per city, for the portals and the PNCP).
- `--log-format json`, one JSON object per log line.
- The `sentinela` command (`pip install .`), a Dockerfile and pre-commit hooks.
- [Design notes](docs/design.md): the decisions, their trade-offs, failure modes and scale.

### Changed

- The PNCP window ends the day before the run, so a day is read only once it is over.
- A PNCP answer without `totalRegistros`, or with fewer distinct records than it states, is a failure.
- The CSV reader checks the shape of each column, so a cut file can no longer be read with shifted columns (found by a Hypothesis property test).
- ruff replaces flake8; CI also checks formatting, coverage (at least 85%) and the Docker image.

### Fixed

- `reverify` listed the "no page read" finding twice.
- The update date of a tagged Instar notice was read from its tag ("COVID-19"): 56 notices of Salinas and Itápolis in the run of Dec 21, 2026. The date is now also checked against the CSV.
- A date the portal shows with zeros ("00/00/2013") or with a year outside 1990–2100 ("31/12/9999") becomes no date in the Parquet file, and a failed export no longer keeps the panel and the list from being published.

## [0.1.0] - 2026-12-20

The first version: Instar portals, verified by the HTML listing, the CSV of each page and the PNCP.

- Four verdicts from positive evidence (`ok`, `confirmed_empty`, `suspicious`, `error`), with raw responses stored for `reverify`.
- A collection workflow on GitHub Actions for 32 city halls, a public panel, a list of every notice with filters, a CSV and an Atom feed of what changed.
- What changed since each city's last approved collection, with baselines on the `dados` branch.
- Up to four portals at a time, never two on the same server; robots.txt and a pause between requests.
- `candidates` to find and test new cities from Querido Diário.

[Unreleased]: https://github.com/Pauloh7/sentinela-editais/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/Pauloh7/sentinela-editais/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/Pauloh7/sentinela-editais/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Pauloh7/sentinela-editais/releases/tag/v0.1.0
