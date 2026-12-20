# sentinela-editais: collection history

This branch holds the history of the daily collection run by [`.github/workflows/coleta.yml`](https://github.com/Pauloh7/sentinela-editais/blob/main/.github/workflows/coleta.yml) on the `main` branch. The code and its documentation are on [`main`](https://github.com/Pauloh7/sentinela-editais).

- `execucoes/<timestamp>/resultado.json`: each city's verdict, findings, page structure and PNCP cross-check. The next run reads the latest one to compare structure and totals.
- `execucoes/<timestamp>/painel.html`: the panel of that run.
- `painel.html`: the panel of the latest run, also published on GitHub Pages.
- `editais/<city>.jsonl` and `editais_base.json`: the notices of each city's last approved collection (verdict `ok` or `vazio_confirmado`), one file per city, and the run they came from. Until Dec 20, 2026 the notices were all in a single `editais.jsonl`; the run `20261220T182711` split it into one file per city. The next run compares each city with them to show what changed, and the published list of notices is built from them. Only the current version is here; git keeps the history.

The raw responses (pages, CSVs, PNCP records) and each run's own `editais.jsonl` are kept as an artifact of the workflow run for 90 days, not here.

The two runs of Dec 19, 2026 were collected on a development machine before the schedule existed.
