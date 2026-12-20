[← README](../README.pt-BR.md) · *Read in English: [pncp-coverage.md](pncp-coverage.md).*

# Quanto do que vai para o PNCP cada portal lista

A Lei 14.133/2021 obriga toda contratação pública a ser publicada no PNCP. O portal da própria prefeitura é onde as pessoas procuram os editais abertos. Esta página compara os dois na coleta de 20/12/2026 às 18h27 (horário de Brasília), a última publicada antes desta página: 12 prefeituras, contratações publicadas no PNCP de 21/10 a 20/12/2026.

Para reproduzir a partir do ramo [`dados`](https://github.com/Pauloh7/sentinela-editais/tree/dados):

```
sentinela coverage data/runs/20261220T182711/result.json
```

| cidade | veredito | editais no portal | contratações no PNCP | achadas no portal | sem chave | não achadas | com disputa |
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

"Achadas" soma as três formas de casar uma contratação com um edital ([como](pncp.pt-BR.md)); "sem chave" são contratações sem número legível ou com mais de um edital candidato; "com disputa" são as modalidades que exigem edital publicado (pregão, concorrência, leilão, concurso, diálogo).

## O que aparece

**A maior parte das não achadas é direta.** Das 351 não achadas, 304 são dispensa (274), inexigibilidade (25) e credenciamento (5): contratações diretas, que esses portais só listam às vezes. Só Andradina tem 247 delas, e as 249 contratações dela não achadas foram todas enviadas ao PNCP pelo mesmo sistema (NOVOSERV); o portal dela lista editais, não toda contratação direta.

**Quase todas as contratações com disputa não achadas estão em duas cidades.** 45 das 47:

- **Inocência** (MS): o portal lista 1 edital, e a prefeitura enviou 35 contratações com disputa ao PNCP na janela, 32 pela AZ Informática e 3 pela Licitar Digital, dois sistemas de licitação.
- **Belford Roxo** (RJ): o módulo de editais do portal está vazio (a coleta prova: `confirmed_empty`), e a prefeitura enviou 10 contratações com disputa, 8 pelo Compras.gov.br e 2 pela ECustomize.

Nas duas, as contratações com disputa que a prefeitura enviou ao PNCP não estão no portal dela, e é para isso que serve uma terceira fonte: o veredito da coleta está certo (o portal lista mesmo 1 e 0 editais), e só a coluna do PNCP mostra que a prefeitura está comprando do mesmo jeito. Um raspador que confiasse só no portal mostraria essas duas como cidades paradas.

**As outras duas são de Andradina.** Um pregão (publicado no PNCP em 26/11/2026) diz no objeto que usa o pregão 03/2026 de um consórcio (CIENSP), que não seria edital da própria prefeitura. Por que o outro (cesta básica de Natal, publicado em 15/12/2026) não está no portal não foi verificado.

## Limites

- Uma coleta, 12 cidades, 60 dias. As cidades não foram sorteadas: são portais Instar que o [Querido Diário](https://github.com/okfn-brasil/querido-diario) já lê.
- "Não achada no portal" não quer dizer "não publicada": a coluna de sistema de cada contratação diz onde a prefeitura publicou.
- Uma contratação só é procurada entre os editais da mesma coleta, e um edital com número num formato desconhecido não pode ser casado (ver [o PNCP](pncp.pt-BR.md)).
- Macaubal não enviou nada na janela pelo CNPJ do `cities.yaml`; ver os limites conhecidos no README.
