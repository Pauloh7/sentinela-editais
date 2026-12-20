# sentinela-editais: collection history

This branch holds the history of the daily collection run by [`.github/workflows/collect.yml`](https://github.com/Pauloh7/sentinela-editais/blob/main/.github/workflows/collect.yml) on the `main` branch. The code and its documentation are on [`main`](https://github.com/Pauloh7/sentinela-editais).

- `runs/<timestamp>/result.json`: each city's verdict, findings, page structure and PNCP cross-check. The next run reads the latest one to compare structure and totals.
- `runs/<timestamp>/panel.html`: the panel of that run.
- `panel.html`: the panel of the latest run, also published on GitHub Pages.
- `notices/<city>.jsonl` and `baseline.json`: the notices of each city's last approved collection (verdict `ok` or `confirmed_empty`), one file per city, and the run they came from. The next run compares each city with them to show what changed, and the published list of notices is built from them. Only the current version is here; git keeps the history.

The raw responses (pages, CSVs, PNCP records) and each run's own `notices.jsonl` are kept as an artifact of the workflow run for 90 days, not here.

The two runs of Dec 19, 2026 were collected on a development machine before the schedule existed.

## Layout history

- Until Dec 20, 2026 the notices were all in a single `editais.jsonl`; the run `20261220T182711` split it into one file per city.
- On Dec 20, 2026 the code moved to English, and this branch with it: `execucoes/` became `runs/`, `resultado.json` became `result.json`, `painel.html` became `panel.html`, `editais/` became `notices/` and `editais_base.json` became `baseline.json`. The JSON keys and the verdict, severity and rule values were renamed (for example `veredito` → `verdict`, `vazio_confirmado` → `confirmed_empty`, `estrutura` → `structure`). The text written by the earlier runs (finding details, reasons) and the panels they produced stay in Portuguese, as they were generated.
