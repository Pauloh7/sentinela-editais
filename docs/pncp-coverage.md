[← README](../README.md) · *Leia em português: [pncp-coverage.pt-BR.md](pncp-coverage.pt-BR.md).*

# How much of what goes to the PNCP each portal lists

Law 14.133/2021 requires public purchases to be published on the PNCP. The notice module of the city hall's site is where this project reads open notices. This page compares the two for the run of Dec 21, 2026 at 11:16 (Brasília time): 37 city halls and the 1,080 PNCP purchases published from Oct 22 to Dec 20, 2026.

**In 33 of the 37 cities, 391 of the 402 competitive purchases were found on the portal. In the other four, none of the 52 was.**

Every count on this page comes from this command, over the [`dados`](https://github.com/Pauloh7/sentinela-editais/tree/dados) branch at the commit of the run, which has the notices and the PNCP records it used:

```
git worktree add ../dados-run 1bcfedce23d123be9ce050c57154a87b130bde20
python scripts/recheck_pncp.py ../dados-run 20261221T111628
```

| city | portal | verdict | notices | PNCP purchases | found | no key | not found | of which competitive |
|---|---|---|---|---|---|---|---|---|
| Andradina | instar | ok | 952 | 259 | 10 | 0 | 249 | 2 |
| Aparecida | instar | ok | 1061 | 43 | 21 | 0 | 22 | 0 |
| Macaubal | instar | ok | 924 | 0 | 0 | 0 | 0 | 0 |
| Alto Alegre | instar | ok | 406 | 3 | 3 | 0 | 0 | 0 |
| Arapeí | instar | ok | 220 | 1 | 1 | 0 | 0 | 0 |
| Candeias | instar | ok | 915 | 6 | 6 | 0 | 0 | 0 |
| Costa Rica | instar | ok | 1888 | 25 | 12 | 0 | 13 | 0 |
| Itapuí | instar | ok | 1432 | 11 | 10 | 0 | 1 | 0 |
| Januária | instar | ok | 766 | 21 | 18 | 0 | 3 | 0 |
| Inocência | instar | ok | 1 | 51 | 0 | 0 | 51 | 38 |
| Belford Roxo | instar | confirmed_empty | 0 | 13 | 0 | 0 | 13 | 10 |
| Carmo da Cachoeira | instar | ok | 485 | 4 | 4 | 0 | 0 | 0 |
| Onça de Pitangui | instar | ok | 518 | 2 | 2 | 0 | 0 | 0 |
| Salinas | instar | ok | 1756 | 29 | 19 | 0 | 10 | 0 |
| Várzea da Palma | instar | ok | 1007 | 35 | 18 | 0 | 17 | 0 |
| Taiobeiras | instar | ok | 2368 | 76 | 45 | 0 | 31 | 1 |
| Juatuba | instar | ok | 655 | 29 | 14 | 0 | 15 | 2 |
| Carmo do Rio Claro | instar | ok | 1367 | 29 | 17 | 0 | 12 | 2 |
| Cachoeira do Sul | instar | ok | 2761 | 69 | 63 | 0 | 6 | 0 |
| Vera Cruz | instar | ok | 3278 | 131 | 19 | 0 | 112 | 0 |
| Santo Antônio do Paraíso | instar | ok | 884 | 29 | 29 | 0 | 0 | 0 |
| Itápolis | instar | ok | 2557 | 14 | 9 | 0 | 5 | 0 |
| Avanhandava | instar | ok | 929 | 51 | 45 | 0 | 6 | 0 |
| Águas de São Pedro | instar | ok | 190 | 0 | 0 | 0 | 0 | 0 |
| Eldorado | instar | ok | 629 | 13 | 12 | 0 | 1 | 0 |
| Iepê | instar | ok | 522 | 9 | 7 | 0 | 2 | 1 |
| Glicério | instar | ok | 680 | 5 | 5 | 0 | 0 | 0 |
| Valparaíso | instar | ok | 618 | 18 | 10 | 0 | 8 | 1 |
| Tapiraí | instar | ok | 180 | 24 | 10 | 0 | 14 | 0 |
| João Ramalho | instar | ok | 382 | 2 | 2 | 0 | 0 | 0 |
| Santa Ernestina | instar | ok | 817 | 10 | 9 | 0 | 1 | 1 |
| Votorantim | instar | ok | 1888 | 40 | 16 | 0 | 24 | 0 |
| Tartarugalzinho | assesi | ok | 128 | 0 | 0 | 0 | 0 | 0 |
| Tacima | assesi | ok | 3 | 7 | 0 | 0 | 7 | 3 |
| Serraria | assesi | confirmed_empty | 0 | 2 | 0 | 0 | 2 | 1 |
| Riachão | assesi | ok | 286 | 4 | 4 | 0 | 0 | 0 |
| Canindé | assesi | ok | 411 | 15 | 13 | 0 | 2 | 1 |
| **total** |  |  | 33864 | 1080 | 453 | 0 | 627 | 63 |

"Found" adds the ways a purchase is matched to a notice ([how](pncp.md)); "no key" are purchases without a readable number, or with more than one candidate notice; "competitive" are the methods that require a published notice (*pregão*, *concorrência*, *leilão*, *concurso*, *diálogo*).

## Four cities whose notice module has none of them

These four have 52 of the 63 competitive purchases not found. State of the sites on Dec 21, 2026:

| city | notice module | competitive purchases on the PNCP | sent by |
|---|---|---|---|
| Inocência (MS) | [1 notice](https://www.inocencia.ms.gov.br/portal/editais/1), posted on Mar 10, 2016 | 38 | AZ Informática (35), Licitar Digital (3) |
| Belford Roxo (RJ) | [0](https://www.belfordr.instartecnologia.com.br/portal/editais/1), with the message "Nenhum edital foi encontrado" | 10 | Compras.gov.br (8), ECustomize (2) |
| Tacima (PB) | [3](https://www.pmtacima.pb.gov.br/licitacaolista), the newest published on Jun 12, 2026 | 3 | Bolsa Nacional de Compras (3) |
| Serraria (PB) | [0](https://www.serraria.pb.gov.br/licitacaolista) (`confirmed_empty`) | 1 | ECustomize (1) |

The collection verdict of the four is right, because the module really has that little. Only the PNCP column shows that the city hall is buying all the same.

**Not in the module does not mean hidden.** Each city hall's other pages were opened on the same day:

- **Inocência** lists its procurements on another site, the [transparency portal](http://179.125.63.161:8079/transparencia/) (menu *Licitações e Contratos*). All 38 are there: same process number, and the same subject in 35; in the other 3 only the opening formula of the text differs. For this city the answer is another source, not a missing notice.
- **Belford Roxo** also has a *Licitações* section in its [transparency portal](https://transparencia.prefeituradebelfordroxo.rj.gov.br/) (*Avisos e Editais*). Its search asks for a reCAPTCHA, which this project does not solve, so whether the 10 are there is **not verified**.
- **Tacima** and **Serraria**: the bid pages of the site ([Tacima](https://www.pmtacima.pb.gov.br/licitacao.php), [Serraria](https://www.serraria.pb.gov.br/licitacao.php)) lead to the same list. Serraria's says "Nenhuma licitação até o momento".

## The other 11, read one by one

Read on Dec 21, 2026. The first column links to the purchase on the PNCP, the second to the notice on the portal.

| purchase | what the portal has |
|---|---|
| Iepê, *pregão* [33](https://pncp.gov.br/app/editais/49345911000140/2026/44) | Listed: [661](https://www.iepe.sp.gov.br/portal/editais/0/1/661/), "PREGÃO ELETR. 033/2026". The subject is written with other words. |
| Santa Ernestina, *pregão* [028/2026](https://pncp.gov.br/app/editais/45374469000129/2026/38) | Listed: [868](https://www.santaernestina.sp.gov.br/portal/editais/0/1/868/), number 28/2026 and the same subject, with the posting typed as 02/12/**2023** and the process as 0/2023. |
| Carmo do Rio Claro, *pregão* [100043](https://pncp.gov.br/app/editais/18243287000146/2026/172) | Listed: [6425](https://www.carmodorioclaro.mg.gov.br/portal/editais/0/1/6425/), number 43/2026, "Adesão a Ata". The PNCP subject also cites "Pregão Eletrônico 043/2026". |
| Valparaíso, *pregão* [33](https://pncp.gov.br/app/editais/72836588000129/2026/85) | [811](https://www.valparaiso.sp.gov.br/portal/editais/0/1/811/) has the same kind of subject (medicines of the municipal list and of court orders) and the date and time the PNCP gives for the start of proposals (Dec 18, 13:00), but its number is 31/2026. |
| Taiobeiras, *pregão* [65](https://pncp.gov.br/app/editais/18017384000110/2026/405) | Listed after this run: [2770](https://www.taiobeiras.mg.gov.br/portal/editais/0/1/2770/), number 65/2026, process 328/2026, "Postagem: 21/12/2026 às 11h35". |
| Juatuba, [10038](https://pncp.gov.br/app/editais/64487614000122/2026/207) and [10039](https://pncp.gov.br/app/editais/64487614000122/2026/197) | Not listed. The PNCP subjects start with "Adesao a Ata de Registro de Precos". |
| Andradina, *pregão* [65](https://pncp.gov.br/app/editais/44428506000171/2026/425) | Not listed. The PNCP subject says "utilizando o pregão nº03/2026 do CIENSP". |
| Andradina, *pregão* [89](https://pncp.gov.br/app/editais/44428506000171/2026/519) | Not listed. The portal has *pregões* 88/2026 and 90/2026. |
| Carmo do Rio Claro, *pregão* [1032](https://pncp.gov.br/app/editais/18243287000146/2026/171) | Not listed: no notice of 2026 has the "roll on" or the "6x4" of the truck in the subject. |
| Canindé, *pregão* [12.004/2026](https://pncp.gov.br/app/editais/07963259000187/2026/149) | Not listed: the listing has *pregão* 12.003/2026 and not 12.004/2026. |

The reason the last six are not listed is not verified: neither the portal nor the PNCP record says it.

## Direct purchases

564 of the 627 purchases not found are direct: *dispensa* (472), *inexigibilidade* (77) and *credenciamento* (15). Two cities have more than half: Andradina (247) and Vera Cruz (112). The rule for a published notice does not cover them, and 62 direct purchases were found.

## Correction

The [result published with this run](https://github.com/Pauloh7/sentinela-editais/blob/1bcfedce23d123be9ce050c57154a87b130bde20/runs/20261221T111628/result.json) and its panel say 305 found, 199 without a key, 576 not found and 125 competitive. The numbers above replace them. Checking the 125 against the portals showed notices that were there under numbers written in another way, such as:

- Salinas: purchase [98](https://pncp.gov.br/app/editais/24359333000170/2026/181), process 178/2026, is notice [3462](https://www.salinas.mg.gov.br/portal/editais/0/1/3462/), number 178/2026, process 98/2026;
- Juatuba: purchase [32](https://pncp.gov.br/app/editais/64487614000122/2026/191), process 249, is notice [1262](https://www.juatuba.mg.gov.br/portal/editais/0/1/1262/), number 76/2026, process 249/2026;
- Vera Cruz: purchase [`PCE 87`](https://pncp.gov.br/app/editais/98661366000106/2026/619), process 594/2026, is notice [6719](https://www.veracruz.rs.gov.br/portal/editais/0/1/6719/), number 87/2026, process 594/2026 (this one was among those without a key).

With the [corrected rules](pncp.md), 66 of the 125 are matched. Five matches that pointed to the wrong notice were also fixed: Iepê 28 and 31, Costa Rica 201, Itápolis 52 and 54.

The previous version of this page (Dec 20, 2026, 12 cities) said that the purchases of Inocência were not on the city hall's portal. That holds for the notice module only, as shown above.

## Limits

- One run, 37 cities, 60 days. The cities were not chosen at random: they use two portal vendors, and passed this project's checks.
- The count is of PNCP records, not of procurements: *pregão* 139/2026 of Cachoeira do Sul was sent twice, by [ECustomize](https://pncp.gov.br/app/editais/87530978000143/2026/443) on Oct 30 and by [Governançabrasil](https://pncp.gov.br/app/editais/87530978000143/2026/446) on Nov 3, 2026.
- The purchases found were not all read by a person; how often the weakest rule errs is [measured here](pncp.md).
- Macaubal, Águas de São Pedro and Tartarugalzinho have no purchase in the window under the CNPJ in `cities.yaml`.
