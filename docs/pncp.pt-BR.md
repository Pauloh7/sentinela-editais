[← README](../README.pt-BR.md) · *Read in English: [pncp.md](pncp.md).*

# Terceira fonte: o PNCP

A Lei 14.133/2021 obriga a publicação das contratações no PNCP, que tem API pública. Para cada prefeitura com CNPJ em `cities.yaml`, o raspador pega as contratações dos 60 dias que terminam na véspera da coleta e procura cada uma entre os editais raspados.

- **Chave (Instar):** casa quando o número/ano da compra é o `Nº Licitação` do edital **e** o processo é o `Nº Processo`. O número sozinho não basta, porque se repete entre modalidades no mesmo ano: em Andradina existem o pregão 83/2026 e uma dispensa 83/2026.
- **Processo sem ano:** algumas prefeituras publicam no PNCP o processo sem o ano. Para essas compras valem três padrões, vistos em dados reais e testados nessa ordem: processo sem ano, números trocados entre compra e processo, e processo que repete o número da compra. Todos exigem a mesma família de modalidade e um único edital candidato, e as casadas por eles são contadas à parte.
- **Chave (Assesi):** a listagem da Assesi não tem número de licitação separado, só o `Nº Processo` e o ano (`Exercício`). Uma compra casa com o único edital da mesma família de modalidade cujo `Nº Processo` tem o número/ano do processo da compra ou do número da compra. Número e ano sozinhos não bastam: Canindé tinha ao mesmo tempo um pregão, uma dispensa e uma inexigibilidade 12.003/2026. Os sites escrevem o número de vários jeitos: `07.009/2026-DL` (Canindé), `12.004.2026-CE` (Canindé, ponto antes do ano), `003/2026/SEMSA/PMT` (Tartarugalzinho) e `00030` com o ano à parte (Riachão). Em 20/12/2026, 10 dos 411 editais de Canindé e 36 dos 128 de Tartarugalzinho tinham o número em outro formato; uma compra de um deles aparece como não achada. Contra as compras de 21/10 a 19/12/2026, 14 das 16 de Canindé e as 4 de Riachão casaram com um edital cada; a chave da Instar não teria casado nenhuma. Das duas de Canindé não achadas, uma é credenciamento e a outra o pregão 12.004/2026 (publicado no PNCP em 16/12), que o portal não listava em 20/12, nem na listagem nem na exportação.
- **Separação:** as contratações não achadas são divididas entre **com disputa** (pregão, concorrência, leilão, concurso, diálogo), que pedem edital publicado, e **diretas** (dispensa, inexigibilidade, credenciamento…), que o portal normalmente não lista como edital.
- **Sem efeito no veredito:** o PNCP não muda o veredito da coleta, porque mede se o portal publica tudo, não se o raspador leu certo. Ele aparece numa coluna própria do painel.

**Registros guardados entre coletas.** Os registros do PNCP de cada prefeitura ficam em `data/pncp/<cnpj>.jsonl`, com o período que cobrem em `data/pncp/coverage.json`, no ramo `dados`. Uma cidade cujo período guardado chega ao fim da janela não faz nenhuma requisição. As outras são agrupadas numa consulta por estado (`uf`) para os dias depois da cobertura, e uma cidade sem cobertura, ou com buraco no início da janela, é completada por CNPJ. Antes disso, cada coleta baixava de novo os 60 dias de cada cidade: 204 requisições para 11 cidades e 244 para 12 (coletas de 20/12/2026). A consulta por estado foi comparada antes com a consulta por CNPJ em dados reais: em 18/12/2026 para 6 cidades de SP e de 15 a 17/12 para 17 de SP e 9 de MG (SP 3.529 registros em 87 requisições, MG 1.436 em 44), com os mesmos registros para todas as cidades pelos dois caminhos. Cada modalidade tem que devolver tantos registros distintos quanto o `totalRegistros`, resposta incompleta nunca é guardada, e uma consulta que falhou não muda nada do que estava guardado.

Comportamento da API, conferido em 18/12/2026:

- consulta sem modalidade dá HTTP 403, então a busca percorre as 20 modalidades de `/api/pncp/v1/modalidades`;
- "sem resultado" vem como HTTP 204 com corpo vazio;
- `tamanhoPagina` acima de 50 dá HTTP 400;
- excesso de requisições dá HTTP 429, e o cliente espera e repete;
- o mesmo código IBGE traz prefeitura, câmara, autarquias, consórcios e órgãos estaduais, por isso o filtro é pelo CNPJ da prefeitura.
