[← README](../README.md) · *Leia em português: [design.pt-BR.md](design.pt-BR.md).*

# Design

What the system is for, how a run flows, and the decisions behind it, with the alternatives that were weighed and what each choice costs. Numbers come from measured runs, with their date; estimates are marked as such.

## Problem and goals

City halls publish their procurement notices on portals bought from a handful of vendors. A scraper of those portals fails in the quiet way: the page changes and the code returns fewer notices, or none, and nobody notices because "no notices" is a valid answer.

Goals:

1. **Never report a result it cannot prove.** "No notices" needs the portal's own message; "all notices" needs independent counts that agree.
2. **Every failure can be reproduced** without going back to the portal, which may have changed by then.
3. **Be polite to small public servers**: robots.txt, a pause between requests, one request at a time per server.
4. **Run unattended and cost nothing**: a daily schedule, a public panel, an alert when a city fails.

Non-goals: reading the notice files (PDFs), real-time updates, and the full universe of city halls (the sample comes from portals [Querido Diário](https://github.com/okfn-brasil/querido-diario) already knows).

## Architecture

```mermaid
flowchart LR
    Y[cities.yaml] --> R[runner]
    R -->|one thread per server,<br/>4 servers at a time| C[collection<br/>Instar or Assesi]
    R -->|one thread, 2.5 s between requests| P[pncp_cache]
    C -->|raw pages, CSV or export| F[(data/runs/&lt;run&gt;/)]
    P -->|records per CNPJ, coverage| K[(data/pncp/)]
    F --> V[verification<br/>per portal]
    V --> X[changes<br/>vs last approved]
    K --> Q[cross-check<br/>PNCP vs portal]
    V --> O[result.json, notices.jsonl]
    X --> O
    Q --> O
    O --> W[panel, notice list, CSV, Atom feed]
    O --> G[(branch dados)]
    W --> H[GitHub Pages]
```

| Module | Role |
|---|---|
| `portals` | The portal software of each city (`portal:` in `cities.yaml`) and how it is collected, read back, verified, matched to the PNCP and linked to. |
| `collection` | HTTP: robots.txt, pause, one retry on a dropped connection, raw responses stored compressed. |
| `instar`, `assesi` | Parsers. They read and describe the page (total, items, links, labels); they never judge it. |
| `verification`, `assesi_verification` | The rules that turn what was read into a verdict and findings. |
| `pncp`, `pncp_cache`, `pncp_store` | The third source: queries, the incremental cache, and the snapshot and summary of each city. |
| `pncp_match` | How the PNCP purchases are matched to the notices, without the network. |
| `changes` | What changed since the last approved collection of each city. |
| `runner` | Orchestration: threads, order of output, metrics of the run, `reverify`. |
| `panel`, `listing`, `feed` | Static outputs. |
| `alerts` | Which failures need someone, and what to do with the issue of each one. |

## One run

1. The cities are grouped by server (host name with and without `www.`, and IP address: different Instar domains answer from the same IP). Up to four servers are collected at once, each by a single thread, so no server ever sees two requests at the same time.
2. At the same time a single PNCP thread refreshes the cache (below). Each city is released as soon as its PNCP part is ready, so the cross-check of the first city does not wait for the last.
3. Every response goes to disk before it is parsed. The parser describes the page; the verification decides.
4. Cities are verified and written in the order of `cities.yaml`, whatever order they finished in, so two runs of the same data give the same files.
5. A city that ends `ok` or `confirmed_empty` becomes its own baseline for the next run; any other keeps the previous one.
6. On GitHub Actions the run commits `result.json`, the baselines and the PNCP cache to the `dados` branch, publishes the panel, and turns red when a city ends `error` or `suspicious`. Each of those cities has a GitHub issue, opened by the first run that fails and closed by the one that proves the city again.

## Decisions

### Prove, don't assume

A verdict comes from positive evidence. Four results, none by default: `ok`, `confirmed_empty`, `suspicious`, `error`. Statuses and labels are positive lists of what was seen on the portal; anything else is `suspicious`, not forced into the nearest category. A total of 0 is an error unless the portal's own message is in the result area and there is no notice item or link anywhere on the page.

*Cost:* a new status on a single portal makes that city red until someone looks. That is the point: the alternative is to learn about it months later from missing data.

### Two readings from the portal, a third source outside the verdict

Each portal is read twice in ways that fail differently: on Instar the HTML listing and the CSV export of the same session, on Assesi the HTML listing and the JSON export of the whole list. Inside each page the items are also counted in independent ways (Instar: item selector and detail links; Assesi: rows, detail links and the TCE-PB microdata).

The PNCP is a different kind of evidence: it says what the city hall *published*, not whether the scraper *read* the portal right. A city hall that does not send a purchase to the PNCP is not a scraper bug. So the PNCP has its own column and only turns the run red after failing in the same city for 3 runs in a row.

*Alternative weighed:* using the PNCP as the reference for the verdict. Rejected: it lags, it misses purchases (Macaubal had 1 purchase on the PNCP from Dec 2024 to Dec 2026 while its portal listed five *pregões* posted from Oct 27 to Dec 9, 2026), and it would make the verdict depend on a third party's uptime.

### Store raw responses, verify again offline

Every page, CSV, export and PNCP answer is stored compressed. `reverify` applies the current rules to a past run without the network. That is how a new rule is tested on months of real pages before it reaches the daily run, and how a failure is debugged after the portal changed.

*Cost:* storage. The raw files are kept as an Actions artifact for 90 days, not in git; only the results and baselines go to the `dados` branch.

### A git branch as the database

`dados` holds each run's `result.json`, the baseline of each city and the PNCP cache. The history of a notice is `git log` of a file, and a change in a baseline is a readable diff.

*Alternatives weighed:* SQLite in the repository (binary diffs, merge conflicts), a hosted database (cost, credentials, and something else to keep alive). A branch is free, auditable, and the next run reads it with a checkout of the branch.

*Cost and limit:* the branch grows with every run. On Dec 20, 2026, with 6 runs of 11–12 cities in 8 commits, its pack was 1.3 MiB. The baselines keep only the current version (git keeps the history), which keeps the growth to what actually changed.

### Threads, not asyncio

The run is I/O bound, but its speed is set by politeness, not by the client: a pause of 2 s between requests on each server and 2.5 s between PNCP requests. With that pacing, concurrency only helps across servers, and four threads already cover it. Threads keep the collector a plain sequential function per city (easy to read, to test with a fake transport and to stop at the first failure) and the PNCP pacer is a lock.

*When to change:* with hundreds of servers in one run the thread count, not the pacing, would be the limit; then the collector per city stays the same and only the runner changes.

### PNCP: keep what was read, ask per state only for the new days

Before the cache, each run downloaded 60 days of each city again, by CNPJ, one query per procurement method: 204 PNCP requests for 11 cities and 244 for 12 (runs of Dec 20, 2026). Most of that was the same data as the day before.

Now records are kept per CNPJ with the period they cover. A city whose coverage reaches the end of the window asks nothing. The others are grouped into one query per state (`uf`) for the missing days, and a city without coverage is backfilled by CNPJ. The window ends the day before the run, so a day is read only once it is over.

The state query was checked against the CNPJ query on real data before the change: on Dec 18, 2026 for 6 cities of SP, and on Dec 15–17 for 17 of SP and 9 of MG (SP 3,529 records in 87 requests, MG 1,436 in 44). Every city had the same records both ways.

*Fail-closed:* each method must return as many distinct records as its `totalRegistros`; a partial method is never kept; a failed batch changes nothing that was kept.

*Trade-off:* a state query downloads the whole state to keep a few cities. It pays off because the cost grows with the number of states and days, not with the number of cities.

### One registry of portals

The second vendor came in as a module pair (parser and rules) and an entry in `portals.PORTALS`. The run, `reverify`, the PNCP cache, the changes, the panel and the feed do not know which vendor a city uses. The entry also has the address of a notice and the rule that matches PNCP purchases to notices, since each portal numbers its notices its own way. Each vendor keeps its own rules instead of a common lowest denominator: what counts as proof depends on what the portal offers.

### A static site

The panel, the notice list, the CSV and the Atom feed are files on GitHub Pages, rebuilt by each run. Nothing to keep running, nothing to attack, and the feed lets anyone follow a city without an account.

### Failures as issues

A red run says that something failed; an issue says what, since when, and whether it is over. One per city, so a failure that lasts a week is one issue and not seven notifications. The same rule as the verdicts applies to closing it: a city missing from a run, or a run without a result, proves nothing and leaves the issue open. `alerts` only decides, from the result and the open issues, and a small script applies the decisions with `gh`, so the rules are tested without GitHub.

*Cost:* the run has write access to the issues, and a run stopped by GitHub before its steps start leaves no issue, only the red run or none at all.

## Failure modes

| What happens | Result |
|---|---|
| The portal changes a class, a label or the pagination | the counts or the contract break: `error`; a new element alone: `suspicious` |
| The portal returns an empty list without its "no results" message | `error` |
| The connection drops | one retry after the pause, recorded as a note; a second drop is `error` |
| HTTP error, redirect, wrong content type, robots.txt forbids | `error`, no retry |
| The export disagrees with the listing, item by item | `error` |
| The total drops by more than half (from 20 or more) | `suspicious` |
| The PNCP fails or is slow | the city's PNCP column shows the failure; the verdict does not change; red, with an issue, after 3 runs in a row |
| A bug in the PNCP refresh | each city gets a PNCP failure; the run goes on |
| A bug in one city's collection | that city is `error`; the others go on |
| The run stops before writing its result | an issue about the run, with the step that failed |
| The baseline file of a city is missing | the run stops, instead of showing every notice as new |

## Scale

Measured on GitHub Actions on Dec 21, 2026, with the 37 cities (33,864 notices, 1,437 portal requests): the first run, which had to download 60 days of the PNCP for every city, took 64 minutes and 746 PNCP requests; the next one, the same day and with the records kept, took 15 minutes and none. A daily run also asks the PNCP for the day before, one query per state; that has not been measured yet.

*Estimate*, not measured: the time of a run is bounded by the largest server group (requests × 2 s) and by the PNCP queue (requests × 2.5 s). For a few hundred cities the next limits would be, in order: the 180-minute timeout of the workflow, the number of threads, and the size of the PNCP state batches of the first run (all backfilled by CNPJ). The natural split is by state, one workflow job per state, since the PNCP batches are already per state.

## Not done yet

- Reading the detail page of each notice (files, winners, contracts).
- Matching the Assesi notices whose number is in none of the known forms (on Dec 20, 2026, 10 of 411 in Canindé and 36 of 128 in Tartarugalzinho): a purchase of one of them shows as not found.
- A survey of how many city halls use each vendor.
