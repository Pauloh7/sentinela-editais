[← README](../README.md) · *Leia em português: [pncp.pt-BR.md](pncp.pt-BR.md).*

# Third source: the PNCP

Law 14.133/2021 requires public purchases to be published on the PNCP, which has a public API. For each city hall with a CNPJ (Brazilian company registry number) in `cities.yaml`, the scraper fetches the purchases of the last 60 days and looks for each one among the scraped notices.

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
