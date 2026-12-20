# sentinela-editais

[![CI](https://github.com/Pauloh7/sentinela-editais/actions/workflows/ci.yml/badge.svg)](https://github.com/Pauloh7/sentinela-editais/actions/workflows/ci.yml)
[![Daily collection](https://github.com/Pauloh7/sentinela-editais/actions/workflows/coleta.yml/badge.svg)](https://github.com/Pauloh7/sentinela-editais/actions/workflows/coleta.yml)

A scraper for public procurement notices from Brazilian city halls that only says "it worked" when it can prove it.

*Leia em português: [README.pt-BR.md](README.pt-BR.md).*

**Live, updated every day:** [panel](https://pauloh7.github.io/sentinela-editais/) (what changed since the last collection and the health of each city) · [every notice](https://pauloh7.github.io/sentinela-editais/editais.html), with filters · [CSV](https://pauloh7.github.io/sentinela-editais/editais.csv) · [feed of what changed](https://pauloh7.github.io/sentinela-editais/novidades.xml) (Atom).

<p>
<img src="docs/painel.png" width="49%" alt="Panel: what changed in each city since the last approved collection, then each city's verdict, totals and PNCP cross-check">
<img src="docs/lista.png" width="49%" alt="List of every notice, newest first, with search and filters by city, procurement type and status">
</p>

*Panel and notice list of the run of Dec 20, 2026 at 08:22 (Brasília time), generated on a local machine with the code of this repository. The pages are in Portuguese.*

Most scrapers fail silently: the site changes a CSS class, the pagination or the wording of a message, and the code keeps running, only returning less data, or none. This project collects the procurement notices (*editais de licitação*) of city halls that use the same portal vendor (Instar Tecnologia) and checks every run in three independent ways: the HTML listing, the CSV the portal itself exports, and the PNCP (Portal Nacional de Contratações Públicas, Brazil's national public procurement portal).

The code, the CLI messages and the HTML panel are in Portuguese, like the portals and the data they read.

## How it works

```
python -m venv .venv && .venv/Scripts/pip install -r requirements-dev.txt
.venv/Scripts/python -m sentinela.executar coletar cidades.yaml data       # every city
.venv/Scripts/python -m sentinela.executar coletar cidades.yaml data --cidade Andradina --sem-pncp
.venv/Scripts/python -m sentinela.executar reverificar data/execucoes/<timestamp> data   # current rules, no network
.venv/Scripts/python -m sentinela.executar lista cidades.yaml data site    # every notice (site/editais.html and .csv)
.venv/Scripts/python -m sentinela.executar feed data site                  # feed of what changed (site/novidades.xml)
.venv/Scripts/python -m sentinela.executar orgaos 3502101                  # a municipality's CNPJs on the PNCP
.venv/Scripts/python -m sentinela.executar candidatas cidades.yaml candidatas.yaml saida --limite 10   # tests new cities
.venv/Scripts/python -m pytest
```

Each run writes to `data/execucoes/<timestamp>/`:

- the compressed raw responses (`pagina_NNN.html.gz`, `csv_NNN.csv.gz` and `pncp.json.gz` per city), so any failure can be reproduced. `reverificar` applies the current rules to these files without touching the network;
- `editais.jsonl`, one notice per line;
- `resultado.json` and `painel.html`, with each city's verdict and findings.

The panel of the latest run is also copied to `data/painel.html`.

**What changed.** Each city is compared, by the notice's id on the portal, with its last approved collection: the panel opens with the new notices (linked to the notice's page), the changed ones (field, before and after) and the ones removed from the portal, and counts apart those whose only change is the portal's update date. That baseline lives in `data/editais/<city>.jsonl`, one file per city, and `data/editais_base.json` (city → run it came from); a city whose file is missing stops the run instead of showing every notice as new. Only a collection with verdict `ok` or `vazio_confirmado` is compared and becomes the city's new baseline: an `erro` or `suspeito` collection may have read only part of the listing, and every notice it missed would show up as removed. In that case the city shows as "não comparado" (not compared), with the reason, and keeps its previous baseline. [`novidades.xml`](https://pauloh7.github.io/sentinela-editais/novidades.xml) is an Atom feed with the new and changed notices of the last 30 runs, linked to the notice on the portal, to follow in a feed reader; a city that was not compared adds no entry.

## Scheduled collection

[`.github/workflows/coleta.yml`](.github/workflows/coleta.yml) runs the full collection every day at 06:17 (Brasília time) on GitHub Actions, off the start of the hour, when GitHub delays scheduled runs the most:

- the latest panel is published at **https://pauloh7.github.io/sentinela-editais/** (in Portuguese, like the rest of the output), along with [`editais.html`](https://pauloh7.github.io/sentinela-editais/editais.html): every notice of each city's last approved collection, newest first, filtered by city, procurement type, status and words in the number or description, and [`editais.csv`](https://pauloh7.github.io/sentinela-editais/editais.csv) with the same notices and the full description;
- each run's `resultado.json` and panel are committed to the [`dados`](https://github.com/Pauloh7/sentinela-editais/tree/dados) branch, which is where the next run reads the previous structure and totals from, along with the baseline for what changed (`editais/<city>.jsonl` and `editais_base.json`, only the current version; git keeps the history, and a city whose baseline did not change keeps the same file);
- the raw responses and `editais.jsonl` are kept as an artifact of the workflow run for 90 days;
- the run turns red when any city ends `erro` or `suspeito`, so GitHub notifies the owner; a PNCP failure is only a warning, since the PNCP does not count towards the verdict, until it fails in the same city for 3 runs in a row, when it also turns the run red;
- the run's summary page on GitHub Actions has a table with each city's verdict, totals, PNCP status and cost (requests, retries, seconds) and what changed.

Before scheduling, a probe on Dec 19, 2026 checked that a GitHub runner (in the United States) gets the same answers as a machine in Brazil: robots.txt, the first listing page and the CSV of all 11 portals.

## Verdicts

Each city ends with one of four results. None is given by default.

| Verdict | When |
|---|---|
| `ok` | every rule passed |
| `vazio_confirmado` (confirmed empty) | total 0, with the portal's own message ("Nenhum edital foi encontrado", "no notice was found") inside the result area, and no notice item or link anywhere on the page |
| `suspeito` (suspicious) | the collection adds up, but something changed or is unknown: a new status, a new label, a new structure compared with the previous run, a sharp drop in the total |
| `erro` (error) | some proof failed: total, pagination, count, CSV, contract, robots.txt, HTTP |

A note (severity `ok`) shows up in the report without lowering the verdict. There are two kinds. One is an empty title, a missing required field or a label with no value, when the CSV from the same session is also empty for that notice and the rest of the row matches: then it is the portal that does not provide the value, and without that confirmation it is an error. The other is a file that came on the second attempt: when the connection drops with no response from the portal (closed, refused or timed out), the collector waits the usual pause and tries once more. An HTTP status, a redirect or content in the wrong format gets no second attempt, and a second drop is an error.

## Rules

**Total and pagination.** The portal shows the total (`<span class="sw_qtde_resultados">952</span>`) and the number of pages. The scraper requires that:

- the total is readable and the same on every page;
- the number of pages is `ceil(total / 50)`;
- each page has exactly `min(50, total − 50 × (page − 1))` items;
- the distinct notices extracted add up to the total;
- no id repeats across pages.

**Two counts per page.** Items are counted by the selector (`div.ed_edital`) and, separately, by the detail links (`/portal/editais/0/1/<id>/`). The scraper also looks for notice items and links on the whole page, outside the listing area. If the counts disagree, the parsing is not trusted.

**Message.** The text next to the total must agree with it: "Nenhum edital foi encontrado" (0), "edital encontrado" (1) or "editais encontrados" (2 or more).

**Second reading: the portal's CSV.** The "CSV" button exports the last listing opened in the session. After each page, the scraper downloads the CSV in the same session and compares it row by row: title and description, bid, notice and process numbers, posting date, opening date, procurement type and status. The estimated and awarded values only exist in the CSV, and are copied to the notice only when the whole row matched. The portal's CSV has three traps, all seen in real data:

- it does not quote fields, and the title or the description may contain `;` (41 of the 50 rows on page 1 of Andradina);
- the description may contain a line break, which splits the record over several physical lines;
- the text comes with HTML entities (`kit&#39;s` instead of `kit's`).

So the 11 rightmost columns are read by position from the end, the record is rebuilt by joining lines until it has 13 columns with a date in the posting column, and the entities are decoded before comparing.

**Contract of each notice.**

- Title, posting date, procurement type and status are required.
- Dates only as `dd/mm/yyyy` or `dd/mm/yyyy às HHhMM`.
- A label present with no value is an error, unless the CSV confirms the portal left the field empty (then it becomes a note).
- The list of statuses is positive: only what was seen on the portal is in it. A status outside the list is not forced into any category and makes the city `suspeito`. `-` is the portal's own "no status".

**Structure.** Each run stores the `ed_*`/`sw_*` classes of the listing and the field labels. An element that did not exist in the previous run makes the city `suspeito`.

**robots.txt.** The collector reads each portal's robots.txt before starting and honours `Crawl-delay`. The listing pages live under `/portal/editais/`; what the portals disallow is `/editais/`, where the notice files are, which the scraper does not download.

**Load on the portals.** Up to four portals are collected at the same time, never two on the same server: portals that share a name (with or without `www.`) or an IP address are collected one after the other, because different Instar domains answer from the same IP (on Dec 20, 2026, Candeias, Itapuí and Inocência on 177.70.14.19). Within a portal there is a single session and one request at a time, with a 2-second pause between requests (or the `Crawl-delay`, if longer), so no server gets more traffic than in a sequential run. `--portais-simultaneos 1` collects one portal after the other.

**Load on the PNCP.** The PNCP does not depend on the portal, so it starts with the collection, one municipality at a time, with requests starting at least 2.5 s apart. The API sends no `Retry-After` and does not state its limit; measured on Dec 20, 2026: with 2 s between requests, 45 in a row with no HTTP 429; at about 1.5 s (the old 1-second pause plus the response time), 429 from the 8th request on. In a local run on Dec 20, 2026 with the old pause and three municipalities at a time, 220 of the 424 requests got a 429. A 429, a 5xx or a dropped connection gets up to six attempts in all, waiting 5 s and doubling up to 60 s; a query that still fails is recorded as a failure, never as zero purchases. The log and `pncp.json.gz` show the requests, the retries by reason and the seconds of each municipality.

## Third source: the PNCP

Law 14.133/2021 requires public purchases to be published on the PNCP, which has a public API. For each city hall with a CNPJ (Brazilian company registry number) in `cidades.yaml`, the scraper fetches the purchases of the last 60 days and looks for each one among the scraped notices.

- **Key:** a purchase matches when its number/year is the notice's `Nº Licitação` (bid number) **and** its process is the `Nº Processo`. The number alone is not enough, because it repeats across procurement types in the same year: Andradina has both a *pregão* (reverse auction) 83/2026 and a *dispensa* (direct purchase) 83/2026.
- **Process without the year:** some city halls publish the process on the PNCP without the year. For those purchases three patterns apply, all seen in real data and tried in this order: process without the year, numbers swapped between purchase and process, and process that repeats the purchase number. All require the same family of procurement type and a single candidate notice, and the purchases they match are counted separately.
- **Split:** the purchases not found are split into **competitive** (*pregão*, *concorrência*, *leilão*, *concurso*, *diálogo*), which require a published notice, and **direct** (*dispensa*, *inexigibilidade*, *credenciamento*…), which the portal usually does not list as notices.
- **No effect on the verdict:** the PNCP does not change the collection verdict, because it measures whether the portal publishes everything, not whether the scraper read it right. It has its own column in the panel.

API behaviour, checked on Dec 18, 2026:

- a query without a procurement type returns HTTP 403, so the search goes through the 20 types of `/api/pncp/v1/modalidades`;
- "no results" comes as HTTP 204 with an empty body;
- `tamanhoPagina` above 50 returns HTTP 400;
- too many requests return HTTP 429, and the client waits and retries;
- the same IBGE code (municipality code) returns the city hall, the city council, agencies, consortia and state bodies, so the filter is by the city hall's CNPJ.

## New cities

A new city comes in two steps:

1. **Find.** `GITHUB_TOKEN=$(gh auth token) python scripts/candidatas_querido_diario.py candidatas.yaml` lists the city halls whose official gazette Querido Diário scrapes from an Instar portal: the scrapers that inherit from `BaseInstarSpider` carry the IBGE code and the portal's address. GitHub's code search needs a token.
2. **Test.** `python -m sentinela.executar candidatas cidades.yaml candidatas.yaml saida` skips those already in `cidades.yaml` (same domain, with or without `www.`, or same IBGE code) and, one at a time, runs the full collection with the rules of the daily run. Only an `ok` verdict with some notice posted in the last 365 days approves: `vazio_confirmado` (module without any notice), `suspeito`, `erro` and a stalled module are left out with the reason. For an approved city, the CNPJ is the body "MUNICIPIO DE <NAME>" that published on the PNCP with the IBGE code in 180 days, or the CNPJ in the site's footer, accepted only if the PNCP's registry of bodies has that name. The command prints the lines for `cidades.yaml` and writes `saida/candidatas.json` with every evaluation and the raw responses of each portal. The lines are not added to the file automatically: that check is manual.

On Dec 20, 2026, with the first 4 Querido Diário candidates not in `cidades.yaml` (111 Instar scrapers on the `main` branch): Carmo da Cachoeira (485 notices, the latest posted on Dec 7, 2026) was approved, with the CNPJ from the PNCP, and went into `cidades.yaml`. Campo Belo (569) came out `ok`, but the portal's latest notice is from May 31, 2019, while the PNCP had 121 of its purchases in the previous 60 days, published by IPM Sistemas and Compras.gov.br: that is why the stalled-module rule exists. Betim (2,432) and Carmo do Rio Claro (1,367) came out `suspeito`, with a label ("Valor Estimado", in 14 notices) and a status ("Redesignado", in 2) the reader did not know. Collection took 0.7 to 3.6 minutes per city.

On the same day, the 99 candidates not in `cidades.yaml` (Campo Belo, Betim and Carmo do Rio Claro included) took 2 h 40 min, one at a time, and 46 were approved. "Valor Estimado" and "Valor Homologado" showed up in 14 of them, with the same value as the CSV in all 154 occurrences: both labels are now read and compared with the CSV. "Redesignado" and "Encerrada" joined the list of statuses. With the verification redone on the pages already downloaded, 17 more were approved; Betim is still `suspeito`, with the status "aberto" in lowercase in 1,527 notices. The other 36 were left out: 14 without the known listing area, 8 with a stalled module, 3 with a notice outside the listing area, 3 with a 404, 2 with rows that differ from the CSV and 6 for other reasons. Of the 63 approved, 20 went into `cidades.yaml` on the same day (6 in MG, 2 in RS, 1 in PR and 11 in SP, on different servers), after being collected again with the final code, all `ok`; the other 43 are left for the next stages.

## Mutation testing

`tests/test_mutacao.py` starts from real pages and CSVs and changes one thing at a time. No mutation may come out `ok` or `vazio_confirmado`. The table below comes from `python scripts/tabela_mutacoes.py --en`.

| Mutation | Verdict | Rules that caught it |
|---|---|---|
| first item removed | erro | CSV, items per page, total |
| a middle item removed | erro | CSV, items per page, total |
| last item removed | erro | CSV, items per page, total |
| item class renamed | erro | CSV, items per page, parsing, total |
| title class renamed | erro | CSV, contract, parsing |
| total removed from the page | erro | total |
| reported total lowered | erro | items per page, total |
| "no results" message with items on the page | erro | message |
| label "Situação" becomes "Status" in a middle item | erro | CSV, contract |
| empty "Nº Processo" in the last item | erro | CSV, contract |
| empty "Situação" in the first item | erro | CSV, contract |
| new posting date format in the first item | erro | CSV, contract |
| item duplicated over the next one | erro | CSV, total, uniqueness |
| two items swapped | erro | CSV |
| detail link points to another notice | erro | parsing |
| empty title in the last item | erro | CSV, contract |
| extra word in a middle item's title | erro | CSV |
| description changed in a middle item | erro | CSV |
| CSV missing its last row | erro | CSV |
| CSV with a changed title in the middle | erro | CSV |
| CSV with posting and opening dates swapped | erro | CSV |
| CSV cut in the middle of a record | erro | CSV |
| CSV with only the header | erro | CSV |
| CSV not downloaded | erro | CSV |
| empty page: "no results" message removed | erro | message |
| empty page: "unavailable" message instead | erro | message |
| empty page: total 0 with one item on the page | erro | parsing |
| empty page: "no results" phrase outside the result area | erro | message |
| empty page: listing area missing | erro | structure (0 listing areas on the page) |

Some mutations are only caught by the comparison with the CSV: swapped items, changed title or description, emptied title. Without the second reading, they would pass.

One of these tests exposed a hole in the scraper itself. A notice placed on the empty page right after the end of the listing area came out `vazio_confirmado`, because its absence was proved by the same selector that could not see the item. The rule that looks for notice items and links on the whole page came from that.

## Run of Dec 19, 2026

Run `20261219T001341`: 11 cities, 179 pages, 8,564 notices, collected from 00:13 to 00:45 on Dec 19, 2026 (Brasília time). The PNCP was queried for Oct 20 to Dec 19, 2026, with the records downloaded from 00:49 to 01:17 on the same day. The numbers below come from `python scripts/tabela_execucao.py data/execucoes/20261219T001341/resultado.json --en`, after `reverificar` with the current rules.

| City | Verdict | Total on the portal | Extracted | PNCP (60 days) |
|---|---|---|---|---|
| Andradina | `ok` | 952 | 952 | purchases: 260; matched by number and process: 11; not found, competitive (pregão, concorrência…): 2; not found, direct awards (dispensa, inexigibilidade…): 247 |
| Aparecida | `ok` | 1060 | 1060 | purchases: 46; matched by number and process: 19; same process, another number on the portal: 2; not found, direct awards (dispensa, inexigibilidade…): 25 |
| Macaubal | `ok` | 924 | 924 | not queried (no CNPJ) |
| Alto Alegre | `ok` | 406 | 406 | purchases: 4; matched with process lacking the year (process repeats the number): 4 |
| Arapeí | `ok` | 220 | 220 | purchases: 2; matched by number and process: 2 |
| Candeias | `ok` | 915 | 915 | purchases: 6; matched by number and process: 5; matched with process lacking the year (process without the year): 1 |
| Costa Rica | `ok` | 1888 | 1888 | purchases: 27; matched by number and process: 11; same process, another number on the portal: 1; no key to match: 1; not found, direct awards (dispensa, inexigibilidade…): 14 |
| Itapuí | `ok` | 1432 | 1432 | purchases: 11; matched by number and process: 10; not found, direct awards (dispensa, inexigibilidade…): 1 |
| Januária | `ok` | 766 | 766 | purchases: 22; matched with process lacking the year (numbers swapped): 5; matched with process lacking the year (process without the year): 14; not found, direct awards (dispensa, inexigibilidade…): 3 |
| Inocência | `ok` | 1 | 1 | purchases: 53; no key to match: 3; not found, competitive (pregão, concorrência…): 37; not found, direct awards (dispensa, inexigibilidade…): 13 |
| Belford Roxo | `vazio_confirmado` | 0 | 0 | purchases: 13; not found, competitive (pregão, concorrência…): 10; not found, direct awards (dispensa, inexigibilidade…): 3 |

### What the first pass caught

With the rules of the time, the same collection came out `ok` in 2 cities, `vazio_confirmado` in 1, `suspeito` in 1 and `erro` in 7. None of the errors was an extraction bug; all were differences between what the scraper expected and what the portals actually publish. Each one was checked in the raw files before the rule changed:

- **Non-breaking space next to the `;`** (12 rows in Arapeí, Candeias, Costa Rica, Itapuí and Januária): the description starts with `\xa0` or the title ends with it. The page trims each field and the CSV does not. Now the spaces around the `;` are removed on both sides before comparing.
- **Control character** (3 rows in Januária): `\x02` in the middle of the description, both in the raw HTML and in the CSV. lxml drops it when building the tree; the CSV keeps it. Normalisation now removes control characters on both sides.
- **Field empty on the portal** (opening date empty in 6 cities, posting date missing in 8, empty title in 2 *carta convite* notices in Macaubal): in the cases seen, the CSV from the same session is also empty and the row matches the page. This became a note, only when the CSV confirms it. Without the CSV, it is still an error.
- **New statuses** (Cancelada, Retificado, Adiado, Ratificada, in 6 cities): they came out `suspeito`, as the rule says. They were added to the list after being seen.

Before that pass, Andradina had already shown two failures of the CSV reader: a line break inside the description, which split the record on 3 of the 20 pages, and HTML entities in the text (`kit&#39;s`).

### What the PNCP showed

- **Andradina:** two *pregões* published on the PNCP are not in the portal listing collected on Dec 19, 2026: 65/2026 (process 82/2026, published on the PNCP on Nov 26, 2026) and 89/2026 (process 110/2026, published on Dec 15, 2026). The search was by number, by process and by the words of the purchase description.
- **Inocência and Belford Roxo:** the portal has 1 and 0 notices, while the PNCP has 37 and 10 competitive purchases in the period. The collection is right: that is what the portal shows, and Belford Roxo's empty result comes with the portal's message. What the cross-check shows is that these tenders are not in the Instar notice module of these city halls. The `usuarioNome` field of each PNCP purchase says which system sent it: in run `20261220T083545` (window Oct 21 to Dec 20, 2026), the 35 competitive purchases of Inocência missing from the portal were sent by AZ INFORMATICA LTDA (32, three of them linking to comprasbr.com.br) and by Licitar Digital (3); the 10 of Belford Roxo, by Compras.gov.br (8) and by ECustomize Consultoria em Software S.A, linking to portaldecompraspublicas.com.br (2). The panel shows this count above the list of competitive purchases not found.
- **Process without the year on the PNCP:** in 6 of the 10 city halls with a CNPJ, some purchase comes with the `processo` field lacking the year. Among those that matched (Januária, Alto Alegre and Candeias), it carries the process without the year ("172"), the numbers swapped (the PNCP says *pregão* 166/2026, process "43"; the portal says bid 43/2026, process 166/2026) or the purchase number itself ("5"). The three patterns only match a single candidate of the same family of procurement type, and are counted separately. Before that, Januária's 5 *pregões* with swapped numbers showed up as "not found", a false alarm.
- **Same process, another number** (2 in Aparecida, 1 in Costa Rica): in Aparecida, the PNCP publishes *inexigibilidade* 30/2026 with process 144/2026, which on the portal is *Chamamento Público* (public call) 8/2026; the case of 19/2026 (process 80/2026, *Chamamento* 5/2026) is the same. The Costa Rica case has not been looked at.
- **Direct purchases** (*dispensa*, *inexigibilidade*, *credenciamento*): most of the ones not found. The portal usually does not list them as notices, so they are kept apart.

### Same-day live re-run

Run `20261219T153309`, from 15:33 to 15:49 on Dec 19, 2026, with the code of commit `a1e632b`: the 11 cities got the same verdicts and totals as the run above, and the 8,564 notices were identical field by field (compared by city and portal id). The PNCP cross-check failed in the 10 cities with a CNPJ: `pncp.gov.br` was serving a certificate issued at 04:57 that day and valid only for `www.pncp.gov.br`, and all 20 queries of each city ended in `CERTIFICATE_VERIFY_FAILED`. The panel showed "falhou (20 consultas)" ("failed (20 queries)") for each city instead of zero purchases, and the verdicts did not change, since the PNCP does not count towards them.

On Dec 20, 2026 the collector was switched to `www.pncp.gov.br`. The PNCP records for this run were downloaded again for the same window (Oct 20 to Dec 19, 2026) with the `pncp` command, with no failed query, and `reverificar` redid the cross-check: in the 10 cities it came out identical to the run above.

## Known limits

- The sample of cities comes from the Instar portals that [Querido Diário](https://github.com/okfn-brasil/querido-diario) uses for official gazettes (111 on Dec 16, 2026). In a sample of 20 of them, checked on Dec 18, 2026, 17 had the notice module, Brejo Alegre and Porangaba returned a page without a list, and São Roque redirects to a 404 page. The total number of city halls using Instar was not surveyed.
- Only the listing is read. The detail page of each notice (files, contracts, winners, updates) is left for later.
- The terms of use read were Aparecida's: they allow reproducing the content "in part or in full" and forbid altered reproduction and commercial use. Each city hall publishes its own, and the other cities' terms were not read.
- Macaubal does not show up in the search for bodies by IBGE code (`orgaos`, 180 days). Its CNPJ comes from the footer of the city hall's site, and the PNCP registers it as "MUNICIPIO DE MACAUBAL". On Dec 20, 2026 the PNCP had 1 purchase from this CNPJ between Dec 21, 2024 and Dec 20, 2026 (*Concorrência Eletrônica* 90005, published on Feb 11, 2026 by Compras.gov.br), while the portal shows *pregões eletrônicos* 25 to 29/2026, posted from Oct 27 to Dec 9, 2026. The cross-check only looks for PNCP purchases on the portal, so this gap shows only as "compras: 0".

## License

The code is under the [MIT License](LICENSE). The pages and CSVs in `tests/fixtures/` were copied from the city halls' portals to test the parser; they are not covered by the MIT License and remain under each portal's terms of use.
