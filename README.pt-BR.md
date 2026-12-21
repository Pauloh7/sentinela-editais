<div align="center">

# sentinela-editais

**Raspador de editais de licitação de portais municipais que só diz “deu certo” quando consegue provar.**

[![CI](https://github.com/Pauloh7/sentinela-editais/actions/workflows/ci.yml/badge.svg)](https://github.com/Pauloh7/sentinela-editais/actions/workflows/ci.yml)
[![Coleta diária](https://github.com/Pauloh7/sentinela-editais/actions/workflows/collect.yml/badge.svg)](https://github.com/Pauloh7/sentinela-editais/actions/workflows/collect.yml)

<a href="https://pauloh7.github.io/sentinela-editais/"><img src="https://img.shields.io/badge/no%20ar-painel-0b5d63?style=for-the-badge" alt="no ar: painel"></a>
<a href="https://pauloh7.github.io/sentinela-editais/notices.html"><img src="https://img.shields.io/badge/ver-todos%20os%20editais-0b5d63?style=for-the-badge" alt="ver: todos os editais"></a>
<a href="https://pauloh7.github.io/sentinela-editais/notices.csv"><img src="https://img.shields.io/badge/dados-CSV-55606a?style=for-the-badge" alt="dados: CSV"></a>
<a href="https://pauloh7.github.io/sentinela-editais/notices.parquet"><img src="https://img.shields.io/badge/dados-Parquet-55606a?style=for-the-badge" alt="dados: Parquet"></a>
<a href="https://pauloh7.github.io/sentinela-editais/feed.xml"><img src="https://img.shields.io/badge/feed-Atom-55606a?style=for-the-badge" alt="feed: Atom"></a>

*Read in English: [README.md](README.md)*

<a href="https://pauloh7.github.io/sentinela-editais/"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/panel-dark.png"><img src="docs/panel.png" width="100%" alt="Painel: quantas cidades passaram em todas as checagens, um bloco por cidade, os totais da coleta e o que mudou desde a última coleta aprovada"></picture></a>

</div>

**Publicado depois de cada coleta:** o [painel](https://pauloh7.github.io/sentinela-editais/) (o que mudou e a saúde de cada cidade), [todos os editais](https://pauloh7.github.io/sentinela-editais/notices.html) com busca e filtros, um [CSV](https://pauloh7.github.io/sentinela-editais/notices.csv), um [Parquet](https://pauloh7.github.io/sentinela-editais/notices.parquet) com tipos e [JSON Schemas](https://pauloh7.github.io/sentinela-editais/schemas/result.schema.json), e um [feed das novidades](https://pauloh7.github.io/sentinela-editais/feed.xml) (Atom).

<details>
<summary>Ver a lista de editais</summary>

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/list-dark.png"><img src="docs/list.png" alt="Lista de todos os editais, do mais recente ao mais antigo, com busca e filtros por cidade, modalidade e situação"></picture>

</details>

*As imagens são as páginas montadas com a execução `20261221T132843` (21/12/2026 às 13h28, horário de Brasília) pelo código deste repositório: 37 cidades e 33.865 editais.*

Quase todo raspador falha em silêncio: o site muda uma classe CSS, a paginação ou o texto de uma mensagem, e o código continua rodando, só que devolve menos dados, ou nada. Este projeto coleta os editais de prefeituras que usam dois fornecedores de portal (Instar Tecnologia e Assesi) e confere cada execução por três caminhos independentes: a listagem em HTML, a exportação que o próprio portal oferece (um CSV por página na Instar, um JSON da lista inteira na Assesi) e o PNCP (Portal Nacional de Contratações Públicas).

A execução diária cobre 37 prefeituras: 32 na Instar (17 em SP, 9 em MG, 2 em MS, 2 no RS, 1 no PR e 1 no RJ) e 5 na Assesi (3 na PB, 1 no AP e 1 no CE). Por que ele é construído assim, e quanto custa cada escolha, está nas [notas de design](docs/design.pt-BR.md). O código, a linha de comando e o painel estão em inglês; os editais, e os rótulos do portal que a leitura procura, em português.

## Como funciona

```
python -m venv .venv && .venv/Scripts/pip install -r requirements-dev.txt -e .
sentinela collect cities.yaml data                     # todas as cidades
sentinela collect cities.yaml data --city Andradina --no-pncp
sentinela reverify data/runs/<data-hora> data          # regras atuais, sem rede
sentinela list cities.yaml data site                   # todos os editais (site/notices.html, .js e .csv)
sentinela dataset cities.yaml data site                # site/notices.parquet e os JSON Schemas
sentinela feed data site                               # feed das novidades (site/feed.xml)
sentinela coverage data/runs/<data-hora>/result.json   # contratações do PNCP achadas em cada portal
sentinela metrics data --last 10                       # quanto custou cada execução
sentinela agencies 3502101                             # CNPJs de um município no PNCP
sentinela candidates cities.yaml candidates.yaml out --limit 10   # testa cidades novas
sentinela --log-format json collect cities.yaml data   # um objeto JSON por linha de log
pytest
docker build -t sentinela-editais . && docker run --rm sentinela-editais --help
```

Cada cidade do `cities.yaml` diz qual é o seu portal (`portal: assesi`; Instar quando não diz). `python -m sentinela.cli` funciona igual sem instalar o pacote.

Cada execução grava em `data/runs/<data-hora>/`:

- as respostas brutas compactadas (`page_NNN.html.gz`, depois `csv_NNN.csv.gz` na Instar ou `export.json.gz` na Assesi, e `pncp.json.gz` por cidade), para reproduzir qualquer falha. `reverify` aplica as regras atuais a esses arquivos sem acessar a rede;
- `notices.jsonl`, um edital por linha;
- `result.json` e `panel.html`, com o veredito, as constatações e o cruzamento com o PNCP de cada cidade, e o custo da execução (requisições e segundos por cidade, nos portais e no PNCP). O `result.json` segue [um JSON Schema](sentinela/schemas/result.schema.json), e cada linha do `notices.jsonl` também.

O painel da última execução também fica em `data/panel.html`. Os registros do PNCP ficam guardados entre execuções em `data/pncp/` (um arquivo por CNPJ e o período que cada um cobre), então uma execução só pede ao PNCP os dias que ainda não tem, numa consulta por estado ([como](docs/pncp.pt-BR.md)).

**Novidades.** Cada cidade é comparada, pelo id do edital no portal, com a sua última coleta aprovada: o painel abre com os editais novos (com link para a página do edital), os alterados (campo, antes e depois) e os removidos do portal, e conta à parte os que só mudaram a data de atualização. Essa base fica em `data/notices/<cidade>.jsonl`, um arquivo por cidade, e `data/baseline.json` (cidade → execução de origem); cidade sem o arquivo dela para a execução, em vez de mostrar todos os editais como novos. Só coleta com veredito `ok` ou `confirmed_empty` é comparada e vira a nova base da cidade: uma coleta com `error` ou `suspicious` pode ter lido só parte da listagem, e cada edital que faltasse sairia como removido. Nesse caso a cidade aparece como "not compared" (não comparada), com o motivo, e mantém a base anterior. O [`feed.xml`](https://pauloh7.github.io/sentinela-editais/feed.xml) é um feed Atom com os editais novos e alterados das últimas 30 execuções, com link para o edital no portal, para acompanhar num leitor de feeds; cidade não comparada não gera entrada.

## Coleta agendada

O [`.github/workflows/collect.yml`](.github/workflows/collect.yml) roda a coleta completa todo dia às 06h17 (horário de Brasília) no GitHub Actions, fora do início da hora, quando o GitHub mais atrasa os agendamentos:

- o painel da última execução fica publicado em **https://pauloh7.github.io/sentinela-editais/**, junto com a [`notices.html`](https://pauloh7.github.io/sentinela-editais/notices.html): todos os editais da última coleta aprovada de cada cidade, do mais recente ao mais antigo, com filtro por cidade, modalidade, situação e palavras do número ou do objeto, o [`notices.csv`](https://pauloh7.github.io/sentinela-editais/notices.csv) com os mesmos editais e o objeto inteiro, e o [`notices.parquet`](https://pauloh7.github.io/sentinela-editais/notices.parquet) com eles tipados (datas como timestamp, valores como decimal);
- o `result.json` e o painel de cada execução vão para o branch [`dados`](https://github.com/Pauloh7/sentinela-editais/tree/dados), de onde a execução seguinte lê a estrutura e os totais anteriores, junto com a base das novidades (`notices/<cidade>.jsonl` e `baseline.json`, só a versão atual; o histórico fica no git, e cidade com a base igual mantém o mesmo arquivo) e os registros do PNCP (`pncp/`);
- as respostas brutas e o `notices.jsonl` ficam como artefato da execução no Actions por 90 dias;
- a execução fica vermelha quando alguma cidade termina `error` ou `suspicious`, e abre uma issue para ela, atribuída ao dono do repositório, com as regras que falharam e o link da execução. É uma issue por cidade, motivo novo vira comentário, e só uma execução que comprova a cidade de novo a fecha. Uma execução que para no meio tem a própria issue. Falha do PNCP é só aviso, porque o PNCP não entra no veredito, até falhar na mesma cidade em 3 execuções seguidas, quando também deixa a execução vermelha e abre a issue;
- a página de resumo da execução no GitHub Actions traz uma tabela com o veredito, os totais, o status e o custo do PNCP (pedidos, repetições, segundos) e as novidades de cada cidade, e depois o custo das últimas 10 execuções.

Antes de agendar, uma sonda em 19/12/2026 conferiu que uma máquina do GitHub (nos Estados Unidos) recebe as mesmas respostas que uma máquina no Brasil: robots.txt, primeira página da listagem e CSV dos 11 portais da época.

## Vereditos

Cada cidade termina com um de quatro resultados. Nenhum é dado por omissão.

| Veredito | Quando |
|---|---|
| `ok` | todas as regras passaram |
| `confirmed_empty` (vazio confirmado) | total 0, com a mensagem do próprio portal dentro da área de resultado (Instar: "Nenhum edital foi encontrado"; Assesi: "Não existe nenhuma LICITAÇÃO cadastrada", e a exportação vazia), e nenhum item ou link de edital em lugar nenhum da página |
| `suspicious` (suspeito) | a coleta bate, mas algo mudou ou não é conhecido: situação nova, rótulo novo, estrutura nova em relação à execução anterior, queda brusca do total |
| `error` (erro) | alguma prova falhou: total, paginação, contagem, CSV ou exportação, contrato, robots.txt, HTTP |

Uma nota (gravidade `ok`) aparece no relatório sem piorar o veredito. Existem dois tipos. Um é título vazio, campo obrigatório ausente ou rótulo sem valor, quando o CSV da mesma sessão também vem vazio para aquele edital e o resto da linha bate: aí é o portal que não informa, e sem essa confirmação é erro. O outro é arquivo que veio na 2ª tentativa: quando a conexão cai sem resposta do portal (fechada, recusada ou tempo esgotado), o coletor espera a pausa de sempre e tenta mais uma vez. Status HTTP, redirecionamento e conteúdo fora do formato não ganham nova tentativa, e uma segunda queda é erro.

## Mais detalhes

- [Design](docs/design.pt-BR.md): objetivos, arquitetura, as decisões e o custo de cada uma, modos de falha e escala.
- [Regras](docs/rules.pt-BR.md): total e paginação, as duas contagens por página, o CSV como segunda leitura, o contrato de cada edital, estrutura, robots.txt e a carga nos portais e no PNCP.
- [O PNCP como terceira fonte](docs/pncp.pt-BR.md): como as compras são casadas com os editais em cada portal, os registros guardados entre execuções e como a API se comporta.
- [Quanto do PNCP cada portal lista](docs/pncp-coverage.pt-BR.md): 37 cidades em 21/12/2026, e o que os portais têm de cada contratação com disputa não achada.
- [Teste de mutação](docs/mutation-testing.pt-BR.md): o que pega cada mudança numa página ou CSV real (a tabela é conferida pelo CI).
- [Cidades novas](docs/new-cities.pt-BR.md): como achar portais Instar pelo Querido Diário e testá-los, com os resultados de 20/12/2026.
- [Execução de 19/12/2026](docs/run-2026-12-19.pt-BR.md): a primeira execução completa, o que ela pegou e o que o PNCP mostrou.

## Limites conhecidos

- A amostra de cidades vem dos portais Instar que o [Querido Diário](https://github.com/okfn-brasil/querido-diario) usa para diários oficiais (111 em 16/12/2026). Numa amostra de 20 delas, conferida em 18/12/2026, 17 tinham o módulo de editais, Brejo Alegre e Porangaba devolveram página sem lista e São Roque redireciona para uma página 404. O total de prefeituras que usam a Instar não foi levantado.
- Os 5 sites Assesi foram escolhidos entre os sites de prefeitura da Assesi achados em 20/12/2026; quantas prefeituras usam a Assesi não foi levantado.
- Só a listagem é lida. A página de detalhe de cada edital (arquivos, contratos, vencedores, movimentações) fica para depois.
- Os termos de uso lidos foram os de Aparecida: permitem reproduzir o conteúdo "em parte ou na íntegra" e vedam a reprodução alterada e para fins comerciais. Cada prefeitura publica os seus, e os das outras cidades não foram lidos.
- Macaubal não aparece na busca de órgãos pelo código IBGE (`agencies`, 180 dias). O CNPJ dela veio do rodapé do site da prefeitura, e o PNCP o cadastra como "MUNICIPIO DE MACAUBAL". Em 20/12/2026 o PNCP tinha 1 compra desse CNPJ de 21/12/2024 a 20/12/2026 (a Concorrência Eletrônica 90005, publicada em 11/02/2026 pelo Compras.gov.br), enquanto o portal mostra os pregões eletrônicos 25 a 29/2026, postados de 27/10 a 09/12/2026. O cruzamento só procura no portal as compras do PNCP, então essa diferença aparece só como "purchases: 0".

## Desenvolvimento

- `ruff check` (lint, e nenhuma função acima de 10 de complexidade ciclomática) e `ruff format`, `mypy` em modo estrito no pacote, nos scripts e nos testes, e `pytest` com cobertura de ramos de pelo menos 85%: tudo roda no CI, junto com a conferência das tabelas de mutação e a construção da imagem Docker.
- `pre-commit install` roda as mesmas verificações antes de cada commit.
- Os leitores são testados em páginas e exportações salvas de portais reais, com mutações delas (uma linha a menos na primeira, numa do meio e na última página, um rótulo renomeado, a exportação cortada); o leitor de CSV também em arquivos gerados pelo [Hypothesis](https://hypothesis.readthedocs.io/). Nenhum teste acessa a rede: uma fixture faz qualquer requisição HTTP real falhar.

## Licença

O código está sob a [licença MIT](LICENSE). As páginas, os CSVs e as exportações de `tests/fixtures/` foram copiados dos portais das prefeituras para testar a leitura; não estão cobertos pela licença MIT e seguem os termos de uso de cada portal.
