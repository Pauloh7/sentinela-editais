[← README](../README.pt-BR.md) · *Read in English: [pncp.md](pncp.md).*

# Terceira fonte: o PNCP

A Lei 14.133/2021 obriga a publicação das contratações no PNCP, que tem API pública. Para cada prefeitura com CNPJ em `cities.yaml`, o raspador busca as contratações dos últimos 60 dias e procura cada uma entre os editais raspados.

- **Chave:** casa quando o número/ano da compra é o `Nº Licitação` do edital **e** o processo é o `Nº Processo`. O número sozinho não basta, porque se repete entre modalidades no mesmo ano: em Andradina existem o pregão 83/2026 e uma dispensa 83/2026.
- **Processo sem ano:** algumas prefeituras publicam no PNCP o processo sem o ano. Para essas compras valem três padrões, vistos em dados reais e testados nessa ordem: processo sem ano, números trocados entre compra e processo, e processo que repete o número da compra. Todos exigem a mesma família de modalidade e um único edital candidato, e as casadas por eles são contadas à parte.
- **Separação:** as contratações não achadas são divididas entre **com disputa** (pregão, concorrência, leilão, concurso, diálogo), que pedem edital publicado, e **diretas** (dispensa, inexigibilidade, credenciamento…), que o portal normalmente não lista como edital.
- **Sem efeito no veredito:** o PNCP não muda o veredito da coleta, porque mede se o portal publica tudo, não se o raspador leu certo. Ele aparece numa coluna própria do painel.

Comportamento da API, conferido em 18/12/2026:

- consulta sem modalidade dá HTTP 403, então a busca percorre as 20 modalidades de `/api/pncp/v1/modalidades`;
- "sem resultado" vem como HTTP 204 com corpo vazio;
- `tamanhoPagina` acima de 50 dá HTTP 400;
- excesso de requisições dá HTTP 429, e o cliente espera e repete;
- o mesmo código IBGE traz prefeitura, câmara, autarquias, consórcios e órgãos estaduais, por isso o filtro é pelo CNPJ da prefeitura.
