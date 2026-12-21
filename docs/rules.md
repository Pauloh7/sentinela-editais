[← README](../README.md) · *Leia em português: [rules.pt-BR.md](rules.pt-BR.md).*

# Rules

**Total and pagination.** The portal shows the total (`<span class="sw_qtde_resultados">952</span>`) and the number of pages. The scraper requires that:

- the total is readable and the same on every page;
- the number of pages is `ceil(total / 50)`;
- each page has exactly `min(50, total − 50 × (page − 1))` items;
- the distinct notices extracted add up to the total;
- no id repeats across pages.

**Two counts per page.** Items are counted by the selector (`div.ed_edital`) and, separately, by the detail links (`/portal/editais/0/1/<id>/`). The scraper also looks for notice items and links on the whole page, outside the listing area. If the counts disagree, the parsing is not trusted.

**Message.** The text next to the total must agree with it: "Nenhum edital foi encontrado" (0), "edital encontrado" (1) or "editais encontrados" (2 or more).

**Second reading: the portal's CSV.** The "CSV" button exports the last listing opened in the session. After each page, the scraper downloads the CSV in the same session and compares it row by row: title and description, bid, notice and process numbers, posting date, opening date, update date, procurement type and status. The estimated and awarded values only exist in the CSV, and are copied to the notice only when the whole row matched. The portal's CSV has three traps, all seen in real data:

- it does not quote fields, and the title or the description may contain `;` (41 of the 50 rows on page 1 of Andradina);
- the description may contain a line break, which splits the record over several physical lines;
- the text comes with HTML entities (`kit&#39;s` instead of `kit's`).

So the 11 rightmost columns are read by position from the end, the record is rebuilt by joining lines until it has 13 columns with a date in the posting column, and the entities are decoded before comparing.

**Contract of each notice.**

- Title, posting date, procurement type and status are required.
- Dates only as `dd/mm/yyyy` or `dd/mm/yyyy às HHhMM`.
- The update date is read only from a block that says "Atualizado em:". The portal gives the block of the notice's tags ("COVID-19", "SAÚDE") the same class, so a block is skipped only when it has the tags' own class; any other text is an error.
- A label present with no value is an error, unless the CSV confirms the portal left the field empty (then it becomes a note).
- The list of statuses is positive: only what was seen on the portal is in it. A status outside the list is not forced into any category and makes the city `suspicious`. `-` is the portal's own "no status".

**Structure.** Each run stores the `ed_*`/`sw_*` classes of the listing and the field labels. An element that did not exist in the previous run makes the city `suspicious`.

**robots.txt.** The collector reads each portal's robots.txt before starting and honours `Crawl-delay`. The listing pages live under `/portal/editais/`; what the portals disallow is `/editais/`, where the notice files are, which the scraper does not download.

**Load on the portals.** Up to four portals are collected at the same time, never two on the same server: portals that share a name (with or without `www.`) or an IP address are collected one after the other, because different Instar domains answer from the same IP (on Dec 20, 2026, Candeias, Itapuí and Inocência on 177.70.14.19). Within a portal there is a single session and one request at a time, with a 2-second pause between requests (or the `Crawl-delay`, if longer), so no server gets more traffic than in a sequential run. `--concurrent-portals 1` collects one portal after the other.

**Load on the PNCP.** The PNCP does not depend on the portal, so it starts with the collection, one municipality at a time, with requests starting at least 2.5 s apart. The API sends no `Retry-After` and does not state its limit; measured on Dec 20, 2026: with 2 s between requests, 45 in a row with no HTTP 429; at about 1.5 s (the old 1-second pause plus the response time), 429 from the 8th request on. In a local run on Dec 20, 2026 with the old pause and three municipalities at a time, 220 of the 424 requests got a 429. A 429, a 5xx or a dropped connection gets up to six attempts in all, waiting 5 s and doubling up to 60 s; a query that still fails is recorded as a failure, never as zero purchases. The log and `pncp.json.gz` show the requests, the retries by reason and the seconds of each municipality.
