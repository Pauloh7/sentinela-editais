[← README](../README.md) · *Leia em português: [mutation-testing.pt-BR.md](mutation-testing.pt-BR.md).*

# Mutation testing

`tests/test_mutation.py` starts from real pages and CSVs and changes one thing at a time. No mutation may come out `ok` or `confirmed_empty`. The table below comes from `python scripts/mutation_table.py`.

| Mutation | Verdict | Rules that caught it |
|---|---|---|
| first item removed | error | CSV, items per page, total |
| a middle item removed | error | CSV, items per page, total |
| last item removed | error | CSV, items per page, total |
| item class renamed | error | CSV, items per page, parsing, total |
| title class renamed | error | CSV, contract, parsing |
| total removed from the page | error | total |
| reported total lowered | error | items per page, total |
| "no results" message with items on the page | error | message |
| label "Situação" becomes "Status" in a middle item | error | CSV, contract |
| empty "Nº Processo" in the last item | error | CSV, contract |
| empty "Situação" in the first item | error | CSV, contract |
| new posting date format in the first item | error | CSV, contract |
| item duplicated over the next one | error | CSV, total, uniqueness |
| two items swapped | error | CSV |
| detail link points to another notice | error | parsing |
| empty title in the last item | error | CSV, contract |
| extra word in a middle item's title | error | CSV |
| description changed in a middle item | error | CSV |
| CSV missing its last row | error | CSV |
| CSV with a changed title in the middle | error | CSV |
| CSV with posting and opening dates swapped | error | CSV |
| CSV cut in the middle of a record | error | CSV |
| CSV with only the header | error | CSV |
| CSV not downloaded | error | CSV |
| empty page: "no results" message removed | error | message |
| empty page: "unavailable" message instead | error | message |
| empty page: total 0 with one item on the page | error | parsing |
| empty page: "no results" phrase outside the result area | error | message |
| empty page: listing area missing | error | structure (0 listing areas on the page) |

Some mutations are only caught by the comparison with the CSV: swapped items, changed title or description, emptied title. Without the second reading, they would pass.

One of these tests exposed a hole in the scraper itself. A notice placed on the empty page right after the end of the listing area came out `confirmed_empty`, because its absence was proved by the same selector that could not see the item. The rule that looks for notice items and links on the whole page came from that.
