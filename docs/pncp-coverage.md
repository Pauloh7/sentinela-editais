[← README](../README.md) · *Leia em português: [pncp-coverage.pt-BR.md](pncp-coverage.pt-BR.md).*

# How much of what goes to the PNCP each portal lists

Law 14.133/2021 requires every public purchase to be published on the PNCP. The city hall's own portal is where people look for open notices. This page compares the two for the run of Dec 20, 2026 at 18:27 (Brasília time), the last one published before this page was written: 12 city halls, PNCP purchases published from Oct 21 to Dec 20, 2026.

Reproduce it from the [`dados`](https://github.com/Pauloh7/sentinela-editais/tree/dados) branch:

```
sentinela coverage data/runs/20261220T182711/result.json
```

| city | verdict | notices on the portal | PNCP purchases | found on the portal | no key | not found | of which competitive |
|---|---|---|---|---|---|---|---|
| Andradina | ok | 952 | 259 | 10 | 0 | 249 | 2 |
| Aparecida | ok | 1060 | 44 | 21 | 0 | 23 | 0 |
| Macaubal | ok | 924 | 0 | 0 | 0 | 0 | 0 |
| Alto Alegre | ok | 406 | 3 | 3 | 0 | 0 | 0 |
| Arapeí | ok | 220 | 1 | 1 | 0 | 0 | 0 |
| Candeias | ok | 915 | 6 | 6 | 0 | 0 | 0 |
| Costa Rica | ok | 1888 | 26 | 11 | 1 | 14 | 0 |
| Itapuí | ok | 1432 | 11 | 10 | 0 | 1 | 0 |
| Januária | ok | 766 | 22 | 19 | 0 | 3 | 0 |
| Inocência | ok | 1 | 51 | 0 | 3 | 48 | 35 |
| Belford Roxo | confirmed_empty | 0 | 13 | 0 | 0 | 13 | 10 |
| Carmo da Cachoeira | ok | 485 | 5 | 5 | 0 | 0 | 0 |
| **total** | | 9049 | 441 | 86 | 4 | 351 | 47 |

"Found" adds the three ways a purchase is matched to a notice ([how](pncp.md)); "no key" are purchases without a readable number or with more than one candidate notice; "competitive" are the methods that require a published notice (*pregão*, *concorrência*, *leilão*, *concurso*, *diálogo*).

## What it shows

**Most purchases not found are direct.** Of the 351 not found, 304 are *dispensa* (274), *inexigibilidade* (25) and *credenciamento* (5): direct purchases, which these portals list only sometimes. Andradina alone has 247 of them, and all 249 of its purchases not found were sent to the PNCP by the same system (NOVOSERV); its portal lists notices, not every direct purchase.

**Almost all competitive purchases not found are in two cities.** 45 of the 47:

- **Inocência** (MS): the portal lists 1 notice, and the city hall sent 35 competitive purchases to the PNCP in the window, 32 through AZ Informática and 3 through Licitar Digital, two procurement systems.
- **Belford Roxo** (RJ): the portal's notice module is empty (the run proves it: `confirmed_empty`), and the city hall sent 10 competitive purchases, 8 through Compras.gov.br and 2 through ECustomize.

In both, the competitive purchases the city hall sent to the PNCP are not on its portal, and that is the point of a third source: the collection verdict is right (the portal really lists 1 and 0 notices), and only the PNCP column shows that the city hall is buying all the same. A scraper that trusted the portal alone would report these two as quiet cities.

**The other two are in Andradina.** One *pregão* (published on the PNCP on Nov 26, 2026) says in its subject that it uses *pregão* 03/2026 of a consortium (CIENSP), which would not be a notice of the city hall itself. Why the other one (a Christmas food-basket purchase, published on Dec 15, 2026) is not on the portal was not checked.

## Limits

- One run, 12 cities, 60 days. The cities were not chosen at random: they are Instar portals that [Querido Diário](https://github.com/okfn-brasil/querido-diario) already reads.
- "Not found on the portal" does not mean "not published": the system column of each purchase says where the city hall published it.
- A purchase is looked for only among the notices of the same run, and a notice with a number in an unknown form cannot be matched (see [the PNCP](pncp.md)).
- Macaubal sent nothing in the window from the CNPJ in `cities.yaml`; see the known limits in the README.
