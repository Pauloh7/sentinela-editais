[← README](../README.pt-BR.md) · *Read in English: [pncp-coverage.md](pncp-coverage.md).*

# Quanto do que vai para o PNCP cada portal lista

A Lei 14.133/2021 obriga a publicação das contratações públicas no PNCP. O módulo de editais do site da prefeitura é onde este projeto lê os editais abertos. Esta página compara os dois na coleta de 21/12/2026 às 11h16 (horário de Brasília): 37 prefeituras e as 1.080 contratações publicadas no PNCP de 22/10 a 20/12/2026.

**Em 33 das 37 cidades, 391 das 402 contratações com disputa foram achadas no portal. Nas outras quatro, nenhuma das 52 foi.**

Toda contagem desta página sai deste comando, sobre o ramo [`dados`](https://github.com/Pauloh7/sentinela-editais/tree/dados) no commit da coleta, que tem os editais e os registros do PNCP usados nela:

```
git worktree add ../dados-run 1bcfedce23d123be9ce050c57154a87b130bde20
python scripts/recheck_pncp.py ../dados-run 20261221T111628
```

| cidade | portal | veredito | editais | contratações no PNCP | achadas | sem chave | não achadas | com disputa |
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

"Achadas" soma as formas de casar uma contratação com um edital ([como](pncp.pt-BR.md)); "sem chave" são contratações sem número legível ou com mais de um edital candidato; "com disputa" são, entre as não achadas, as das modalidades que exigem edital publicado (pregão, concorrência, leilão, concurso, diálogo).

## Quatro cidades em que o módulo de editais não tem nenhuma

Essas quatro têm 52 das 63 contratações com disputa não achadas. Situação dos sites em 21/12/2026:

| cidade | módulo de editais | com disputa no PNCP | enviadas por |
|---|---|---|---|
| Inocência (MS) | [1 edital](https://www.inocencia.ms.gov.br/portal/editais/1), postado em 10/03/2016 | 38 | AZ Informática (35), Licitar Digital (3) |
| Belford Roxo (RJ) | [0](https://www.belfordr.instartecnologia.com.br/portal/editais/1), com a mensagem "Nenhum edital foi encontrado" | 10 | Compras.gov.br (8), ECustomize (2) |
| Tacima (PB) | [3](https://www.pmtacima.pb.gov.br/licitacaolista), o mais novo publicado em 12/06/2026 | 3 | Bolsa Nacional de Compras (3) |
| Serraria (PB) | [0](https://www.serraria.pb.gov.br/licitacaolista) (`confirmed_empty`) | 1 | ECustomize (1) |

O veredito da coleta das quatro está certo, porque o módulo tem mesmo só isso. Só a coluna do PNCP mostra que a prefeitura está comprando do mesmo jeito.

**Não estar no módulo não quer dizer escondida.** As outras páginas de cada prefeitura foram abertas no mesmo dia:

- **Inocência** lista as licitações em outro site, o [portal da transparência](http://179.125.63.161:8079/transparencia/) (menu *Licitações e Contratos*). As 38 estão lá: mesmo número de processo, e o mesmo objeto em 35; nas outras 3 só muda a frase de abertura do texto. Para essa cidade, a resposta é outra fonte, não um edital que falta.
- **Belford Roxo** também tem uma seção *Licitações* no [portal da transparência](https://transparencia.prefeituradebelfordroxo.rj.gov.br/) (*Avisos e Editais*). A busca pede um reCAPTCHA, que este projeto não resolve, então se as 10 estão lá **não foi verificado**.
- **Tacima** e **Serraria**: as páginas de licitação do site ([Tacima](https://www.pmtacima.pb.gov.br/licitacao.php), [Serraria](https://www.serraria.pb.gov.br/licitacao.php)) levam à mesma lista. A de Serraria diz "Nenhuma licitação até o momento".

## As outras 11, lidas uma a uma

Lidas em 21/12/2026. A primeira coluna tem o link da contratação no PNCP, a segunda o do edital no portal.

| contratação | o que o portal tem |
|---|---|
| Iepê, pregão [33](https://pncp.gov.br/app/editais/49345911000140/2026/44) | Listado: [661](https://www.iepe.sp.gov.br/portal/editais/0/1/661/), "PREGÃO ELETR. 033/2026". O objeto está escrito com outras palavras. |
| Santa Ernestina, pregão [028/2026](https://pncp.gov.br/app/editais/45374469000129/2026/38) | Listado: [868](https://www.santaernestina.sp.gov.br/portal/editais/0/1/868/), número 28/2026 e o mesmo objeto, com a postagem digitada como 02/12/**2023** e o processo como 0/2023. |
| Carmo do Rio Claro, pregão [100043](https://pncp.gov.br/app/editais/18243287000146/2026/172) | Listado: [6425](https://www.carmodorioclaro.mg.gov.br/portal/editais/0/1/6425/), número 43/2026, "Adesão a Ata". O objeto no PNCP também cita o "Pregão Eletrônico 043/2026". |
| Valparaíso, pregão [33](https://pncp.gov.br/app/editais/72836588000129/2026/85) | O [811](https://www.valparaiso.sp.gov.br/portal/editais/0/1/811/) tem o mesmo tipo de objeto (medicamentos da relação municipal e de ordens judiciais) e a data e hora que o PNCP dá para o início das propostas (18/12, 13h), mas o número é 31/2026. |
| Taiobeiras, pregão [65](https://pncp.gov.br/app/editais/18017384000110/2026/405) | Listado depois desta coleta: [2770](https://www.taiobeiras.mg.gov.br/portal/editais/0/1/2770/), número 65/2026, processo 328/2026, "Postagem: 21/12/2026 às 11h35". |
| Juatuba, [10038](https://pncp.gov.br/app/editais/64487614000122/2026/207) e [10039](https://pncp.gov.br/app/editais/64487614000122/2026/197) | Não listados. O objeto no PNCP começa com "Adesao a Ata de Registro de Precos". |
| Andradina, pregão [65](https://pncp.gov.br/app/editais/44428506000171/2026/425) | Não listado. O objeto no PNCP diz "utilizando o pregão nº03/2026 do CIENSP". |
| Andradina, pregão [89](https://pncp.gov.br/app/editais/44428506000171/2026/519) | Não listado. O portal tem os pregões 88/2026 e 90/2026. |
| Carmo do Rio Claro, pregão [1032](https://pncp.gov.br/app/editais/18243287000146/2026/171) | Não listado: nenhum edital de 2026 tem o "roll on" nem o "6x4" do caminhão no objeto. |
| Canindé, pregão [12.004/2026](https://pncp.gov.br/app/editais/07963259000187/2026/149) | Não listado: a listagem tem o pregão 12.003/2026 e não o 12.004/2026. |

O motivo de as seis últimas não estarem listadas não foi verificado: nem o portal nem o registro do PNCP dizem.

## Contratações diretas

564 das 627 não achadas são diretas: dispensa (472), inexigibilidade (77) e credenciamento (15). Duas cidades têm mais da metade: Andradina (247) e Vera Cruz (112). A regra do edital publicado não vale para elas, e 62 contratações diretas foram achadas.

## Correção

O [resultado publicado com esta coleta](https://github.com/Pauloh7/sentinela-editais/blob/1bcfedce23d123be9ce050c57154a87b130bde20/runs/20261221T111628/result.json) e o painel dela dizem 305 achadas, 199 sem chave, 576 não achadas e 125 com disputa. Os números acima os substituem. A conferência das 125 nos portais mostrou editais que estavam lá com o número escrito de outro jeito, como:

- Salinas: a contratação [98](https://pncp.gov.br/app/editais/24359333000170/2026/181), processo 178/2026, é o edital [3462](https://www.salinas.mg.gov.br/portal/editais/0/1/3462/), número 178/2026, processo 98/2026;
- Juatuba: a contratação [32](https://pncp.gov.br/app/editais/64487614000122/2026/191), processo 249, é o edital [1262](https://www.juatuba.mg.gov.br/portal/editais/0/1/1262/), número 76/2026, processo 249/2026;
- Vera Cruz: a contratação [`PCE 87`](https://pncp.gov.br/app/editais/98661366000106/2026/619), processo 594/2026, é o edital [6719](https://www.veracruz.rs.gov.br/portal/editais/0/1/6719/), número 87/2026, processo 594/2026 (esta estava entre as sem chave).

Com as [regras corrigidas](pncp.pt-BR.md), 66 das 125 casam. Também foram corrigidos cinco casamentos que apontavam para o edital errado: Iepê 28 e 31, Costa Rica 201, Itápolis 52 e 54.

A versão anterior desta página (20/12/2026, 12 cidades) dizia que as contratações de Inocência não estavam no portal da prefeitura. Isso só vale para o módulo de editais, como mostrado acima.

## Limites

- Uma coleta, 37 cidades, 60 dias. As cidades não foram sorteadas: usam dois fornecedores de portal e passaram nas checagens deste projeto.
- A conta é de registros do PNCP, não de licitações: o pregão 139/2026 de Cachoeira do Sul foi enviado duas vezes, pela [ECustomize](https://pncp.gov.br/app/editais/87530978000143/2026/443) em 30/10 e pela [Governançabrasil](https://pncp.gov.br/app/editais/87530978000143/2026/446) em 03/11/2026.
- As contratações achadas não foram todas lidas por uma pessoa; quanto a regra mais fraca erra está [medido aqui](pncp.pt-BR.md).
- Macaubal, Águas de São Pedro e Tartarugalzinho não têm contratação na janela pelo CNPJ do `cities.yaml`.
