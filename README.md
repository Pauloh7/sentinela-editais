<div align="center">

# sentinela-editais

**A scraper for public procurement notices from Brazilian city halls that only says “it worked” when it can prove it.**

[![CI](https://github.com/Pauloh7/sentinela-editais/actions/workflows/ci.yml/badge.svg)](https://github.com/Pauloh7/sentinela-editais/actions/workflows/ci.yml)
[![Daily collection](https://github.com/Pauloh7/sentinela-editais/actions/workflows/collect.yml/badge.svg)](https://github.com/Pauloh7/sentinela-editais/actions/workflows/collect.yml)

<a href="https://pauloh7.github.io/sentinela-editais/"><img src="https://img.shields.io/badge/live-panel-0b5d63?style=for-the-badge" alt="live: panel"></a>
<a href="https://pauloh7.github.io/sentinela-editais/notices.html"><img src="https://img.shields.io/badge/browse-all%20notices-0b5d63?style=for-the-badge" alt="browse: all notices"></a>
<a href="https://pauloh7.github.io/sentinela-editais/notices.csv"><img src="https://img.shields.io/badge/data-CSV-55606a?style=for-the-badge" alt="data: CSV"></a>
<a href="https://pauloh7.github.io/sentinela-editais/notices.parquet"><img src="https://img.shields.io/badge/data-Parquet-55606a?style=for-the-badge" alt="data: Parquet"></a>
<a href="https://pauloh7.github.io/sentinela-editais/feed.xml"><img src="https://img.shields.io/badge/feed-Atom-55606a?style=for-the-badge" alt="feed: Atom"></a>

*Leia em português: [README.pt-BR.md](README.pt-BR.md)*

<a href="https://pauloh7.github.io/sentinela-editais/"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/panel-dark.png"><img src="docs/panel.png" width="100%" alt="Panel: how many cities passed every check, one block per city, the totals of the run and what changed since the last approved collection"></picture></a>

</div>

**Published after each collection:** the [panel](https://pauloh7.github.io/sentinela-editais/) (what changed and the health of each city), [every notice](https://pauloh7.github.io/sentinela-editais/notices.html) with search and filters, a [CSV](https://pauloh7.github.io/sentinela-editais/notices.csv), a typed [Parquet file](https://pauloh7.github.io/sentinela-editais/notices.parquet) with [JSON Schemas](https://pauloh7.github.io/sentinela-editais/schemas/result.schema.json), and a [feed of what changed](https://pauloh7.github.io/sentinela-editais/feed.xml) (Atom).

<details>
<summary>See the notice list</summary>

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/list-dark.png"><img src="docs/list.png" alt="List of every notice, newest first, with search and filters by city, procurement method and status"></picture>

</details>

*The images are the pages built from run `20261221T132843` (Dec 21, 2026 at 13:28, Brasília time) by the code of this repository: 37 cities and 33,865 notices.*

Most scrapers fail silently: the site changes a CSS class, the pagination or the wording of a message, and the code keeps running, only returning less data, or none. This project collects the procurement notices (*editais de licitação*) of city halls that use two portal vendors (Instar Tecnologia and Assesi) and checks every run in three independent ways: the HTML listing, the export the portal itself offers (a CSV per page on Instar, a JSON of the whole list on Assesi), and the PNCP (Portal Nacional de Contratações Públicas, Brazil's national public procurement portal).

The daily run covers 37 city halls: 32 on Instar (17 in SP, 9 in MG, 2 in MS, 2 in RS, 1 in PR and 1 in RJ) and 5 on Assesi (3 in PB, 1 in AP and 1 in CE). Why it is built this way, and what each choice costs, is in the [design notes](docs/design.md). The code, the CLI and the panel are in English; the notices, and the portal labels the parser matches, are in Portuguese.

## How it works

```
python -m venv .venv && .venv/Scripts/pip install -r requirements-dev.txt -e .
sentinela collect cities.yaml data                     # every city
sentinela collect cities.yaml data --city Andradina --no-pncp
sentinela reverify data/runs/<timestamp> data          # current rules, no network
sentinela list cities.yaml data site                   # every notice (site/notices.html, .js and .csv)
sentinela dataset cities.yaml data site                # site/notices.parquet and the JSON Schemas
sentinela feed data site                               # feed of what changed (site/feed.xml)
sentinela coverage data/runs/<timestamp>/result.json   # PNCP purchases found on each portal
sentinela metrics data --last 10                       # what each run cost
sentinela agencies 3502101                             # a municipality's CNPJs on the PNCP
sentinela candidates cities.yaml candidates.yaml out --limit 10   # tests new cities
sentinela --log-format json collect cities.yaml data   # one JSON object per log line
pytest
docker build -t sentinela-editais . && docker run --rm sentinela-editais --help
```

Each city in `cities.yaml` names its portal (`portal: assesi`; Instar when absent). `python -m sentinela.cli` works the same without installing the package.

Each run writes to `data/runs/<timestamp>/`:

- the compressed raw responses (`page_NNN.html.gz`, then `csv_NNN.csv.gz` on Instar or `export.json.gz` on Assesi, and `pncp.json.gz` per city), so any failure can be reproduced. `reverify` applies the current rules to these files without touching the network;
- `notices.jsonl`, one notice per line;
- `result.json` and `panel.html`, with each city's verdict, findings and PNCP cross-check, and what the run cost (requests and seconds per city, for the portals and the PNCP). `result.json` follows [a JSON Schema](sentinela/schemas/result.schema.json), and so does each line of `notices.jsonl`.

The panel of the latest run is also copied to `data/panel.html`. The PNCP records are kept between runs in `data/pncp/` (one file per CNPJ and the period each covers), so a run only asks the PNCP for the days it does not have yet, in one query per state ([how](docs/pncp.md)).

**What changed.** Each city is compared, by the notice's id on the portal, with its last approved collection: the panel opens with the new notices (linked to the notice's page), the changed ones (field, before and after) and the ones removed from the portal, and counts apart those whose only change is the portal's update date. That baseline lives in `data/notices/<city>.jsonl`, one file per city, and `data/baseline.json` (city → run it came from); a city whose file is missing stops the run instead of showing every notice as new. Only a collection with verdict `ok` or `confirmed_empty` is compared and becomes the city's new baseline: an `error` or `suspicious` collection may have read only part of the listing, and every notice it missed would show up as removed. In that case the city shows as "not compared", with the reason, and keeps its previous baseline. [`feed.xml`](https://pauloh7.github.io/sentinela-editais/feed.xml) is an Atom feed with the new and changed notices of the last 30 runs, linked to the notice on the portal, to follow in a feed reader; a city that was not compared adds no entry.

## Scheduled collection

[`.github/workflows/collect.yml`](.github/workflows/collect.yml) runs the full collection every day at 06:17 (Brasília time) on GitHub Actions, off the start of the hour, when GitHub delays scheduled runs the most:

- the latest panel is published at **https://pauloh7.github.io/sentinela-editais/**, along with [`notices.html`](https://pauloh7.github.io/sentinela-editais/notices.html): every notice of each city's last approved collection, newest first, filtered by city, procurement method, status and words in the number or description, [`notices.csv`](https://pauloh7.github.io/sentinela-editais/notices.csv) with the same notices and the full description, and [`notices.parquet`](https://pauloh7.github.io/sentinela-editais/notices.parquet) with them typed (dates as timestamps, amounts as decimals);
- each run's `result.json` and panel are committed to the [`dados`](https://github.com/Pauloh7/sentinela-editais/tree/dados) branch, which is where the next run reads the previous structure and totals from, along with the baseline for what changed (`notices/<city>.jsonl` and `baseline.json`, only the current version; git keeps the history, and a city whose baseline did not change keeps the same file) and the PNCP records (`pncp/`);
- the raw responses and `notices.jsonl` are kept as an artifact of the workflow run for 90 days;
- the run turns red when any city ends `error` or `suspicious`, and opens an issue for it, assigned to the owner, with the rules that failed and the link of the run. There is one issue per city, a new reason becomes a comment, and only a run that proves the city again closes it. A run that stops halfway has an issue of its own. A PNCP failure is only a warning, since the PNCP does not count towards the verdict, until it fails in the same city for 3 runs in a row, when it also turns the run red and opens the issue;
- the run's summary page on GitHub Actions has a table with each city's verdict, totals, PNCP status and cost (requests, retries, seconds) and what changed, then the cost of the last 10 runs.

Before scheduling, a probe on Dec 19, 2026 checked that a GitHub runner (in the United States) gets the same answers as a machine in Brazil: robots.txt, the first listing page and the CSV of all 11 portals of the time.

## Verdicts

Each city ends with one of four results. None is given by default.

| Verdict | When |
|---|---|
| `ok` | every rule passed |
| `confirmed_empty` | total 0, with the portal's own message inside the result area (Instar: "Nenhum edital foi encontrado"; Assesi: "Não existe nenhuma LICITAÇÃO cadastrada", and an empty export), and no notice item or link anywhere on the page |
| `suspicious` | the collection adds up, but something changed or is unknown: a new status, a new label, a new structure compared with the previous run, a sharp drop in the total |
| `error` | some proof failed: total, pagination, count, CSV or export, contract, robots.txt, HTTP |

A note (severity `ok`) shows up in the report without lowering the verdict. There are two kinds. One is an empty title, a missing required field or a label with no value, when the CSV from the same session is also empty for that notice and the rest of the row matches: then it is the portal that does not provide the value, and without that confirmation it is an error. The other is a file that came on the second attempt: when the connection drops with no response from the portal (closed, refused or timed out), the collector waits the usual pause and tries once more. An HTTP status, a redirect or content in the wrong format gets no second attempt, and a second drop is an error.

## More detail

- [Design](docs/design.md): goals, architecture, the decisions and their trade-offs, failure modes and scale.
- [Rules](docs/rules.md): total and pagination, the two counts per page, the CSV as a second reading, the contract of each notice, structure, robots.txt and the load on the portals and the PNCP.
- [The PNCP as a third source](docs/pncp.md): how purchases are matched to notices on each portal, the records kept between runs, and how the API behaves.
- [How much of the PNCP each portal lists](docs/pncp-coverage.md): 37 cities on Dec 21, 2026, and what the portals have for each competitive purchase not found.
- [Mutation testing](docs/mutation-testing.md): what each change to a real page or CSV is caught by (the table is checked by CI).
- [New cities](docs/new-cities.md): finding Instar portals through Querido Diário and testing them, with the results of Dec 20, 2026.
- [Run of Dec 19, 2026](docs/run-2026-12-19.md): the first full run, what it caught and what the PNCP showed.

## Known limits

- The sample of cities comes from the Instar portals that [Querido Diário](https://github.com/okfn-brasil/querido-diario) uses for official gazettes (111 on Dec 16, 2026). In a sample of 20 of them, checked on Dec 18, 2026, 17 had the notice module, Brejo Alegre and Porangaba returned a page without a list, and São Roque redirects to a 404 page. The total number of city halls using Instar was not surveyed.
- The 5 Assesi sites were picked among the Assesi city-hall sites found on Dec 20, 2026; how many city halls use Assesi was not surveyed.
- Only the listing is read. The detail page of each notice (files, contracts, winners, updates) is left for later.
- The terms of use read were Aparecida's: they allow reproducing the content "in part or in full" and forbid altered reproduction and commercial use. Each city hall publishes its own, and the other cities' terms were not read.
- Macaubal does not show up in the search for bodies by IBGE code (`agencies`, 180 days). Its CNPJ comes from the footer of the city hall's site, and the PNCP registers it as "MUNICIPIO DE MACAUBAL". On Dec 20, 2026 the PNCP had 1 purchase from this CNPJ between Dec 21, 2024 and Dec 20, 2026 (*Concorrência Eletrônica* 90005, published on Feb 11, 2026 by Compras.gov.br), while the portal shows *pregões eletrônicos* 25 to 29/2026, posted from Oct 27 to Dec 9, 2026. The cross-check only looks for PNCP purchases on the portal, so this gap shows only as "purchases: 0".

## Development

- `ruff check` (lint, and no function above a cyclomatic complexity of 10) and `ruff format`, `mypy` in strict mode on the package, the scripts and the tests, and `pytest` with branch coverage of at least 85%: all run in CI, along with the check of the mutation tables and a build of the Docker image.
- `pre-commit install` runs the same checks before each commit.
- The parsers are tested on pages and exports saved from real portals, with mutations of them (a row removed from the first, a middle and the last page, a label renamed, the export cut); the CSV reader also on files generated by [Hypothesis](https://hypothesis.readthedocs.io/). No test touches the network: a fixture makes any real HTTP request fail.

## License

The code is under the [MIT License](LICENSE). The pages, CSVs and exports in `tests/fixtures/` were copied from the city halls' portals to test the parser; they are not covered by the MIT License and remain under each portal's terms of use.
