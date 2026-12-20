# sentinela-editais

Raspador de editais de licitação de portais municipais que só diz "deu certo" quando consegue provar.

*Read in English: [README.md](README.md).*

**No ar, atualizado todo dia:** [painel](https://pauloh7.github.io/sentinela-editais/) (novidades desde a última coleta e saúde de cada cidade) · [todos os editais](https://pauloh7.github.io/sentinela-editais/editais.html), com filtros · [CSV](https://pauloh7.github.io/sentinela-editais/editais.csv) · [feed das novidades](https://pauloh7.github.io/sentinela-editais/novidades.xml) (Atom).

<p>
<img src="docs/painel.png" width="49%" alt="Painel: novidades de cada cidade desde a última coleta aprovada, depois o veredito, os totais e o cruzamento com o PNCP de cada cidade">
<img src="docs/lista.png" width="49%" alt="Lista de todos os editais, do mais recente ao mais antigo, com busca e filtros por cidade, modalidade e situação">
</p>

*Painel e lista de editais da execução de 20/12/2026 às 08h22 (horário de Brasília), gerados numa máquina local com o código deste repositório.*

Quase todo raspador falha em silêncio: o site muda uma classe CSS, a paginação ou o texto de uma mensagem, e o código continua rodando, só que devolve menos dados, ou nada. Este projeto coleta os editais de prefeituras que usam o mesmo portal (Instar Tecnologia) e confere cada execução por três caminhos independentes: a listagem em HTML, o CSV que o próprio portal exporta e o PNCP (Portal Nacional de Contratações Públicas).

## Como funciona

```
python -m venv .venv && .venv/Scripts/pip install -r requirements-dev.txt
.venv/Scripts/python -m sentinela.executar coletar cidades.yaml data       # todas as cidades
.venv/Scripts/python -m sentinela.executar coletar cidades.yaml data --cidade Andradina --sem-pncp
.venv/Scripts/python -m sentinela.executar reverificar data/execucoes/<data-hora> data   # regras atuais, sem rede
.venv/Scripts/python -m sentinela.executar lista cidades.yaml data site    # todos os editais (site/editais.html e .csv)
.venv/Scripts/python -m sentinela.executar feed data site                  # feed das novidades (site/novidades.xml)
.venv/Scripts/python -m sentinela.executar orgaos 3502101                  # CNPJs de um município no PNCP
.venv/Scripts/python -m sentinela.executar candidatas cidades.yaml candidatas.yaml saida --limite 10   # testa cidades novas
.venv/Scripts/python -m pytest
```

Cada execução grava em `data/execucoes/<data-hora>/`:

- as respostas brutas compactadas (`pagina_NNN.html.gz`, `csv_NNN.csv.gz` e `pncp.json.gz` por cidade), para reproduzir qualquer falha. `reverificar` aplica as regras atuais a esses arquivos sem acessar a rede;
- `editais.jsonl`, um edital por linha;
- `resultado.json` e `painel.html`, com o veredito e as constatações de cada cidade.

O painel da última execução também fica em `data/painel.html`.

**Novidades.** Cada cidade é comparada, pelo id do edital no portal, com a sua última coleta aprovada: o painel abre com os editais novos (com link para a página do edital), os alterados (campo, antes e depois) e os removidos do portal, e conta à parte os que só mudaram a data de atualização. Essa base fica em `data/editais/<cidade>.jsonl`, um arquivo por cidade, e `data/editais_base.json` (cidade → execução de origem); cidade sem o arquivo dela para a execução, em vez de mostrar todos os editais como novos. Só coleta com veredito `ok` ou `vazio_confirmado` é comparada e vira a nova base da cidade: uma coleta com `erro` ou `suspeito` pode ter lido só parte da listagem, e cada edital que faltasse sairia como removido. Nesse caso a cidade aparece como "não comparado", com o motivo, e mantém a base anterior. O [`novidades.xml`](https://pauloh7.github.io/sentinela-editais/novidades.xml) é um feed Atom com os editais novos e alterados das últimas 30 execuções, com link para o edital no portal, para acompanhar num leitor de feeds; cidade não comparada não gera entrada.

## Coleta agendada

O [`.github/workflows/coleta.yml`](.github/workflows/coleta.yml) roda a coleta completa todo dia às 06h17 (horário de Brasília) no GitHub Actions, fora do início da hora, quando o GitHub mais atrasa os agendamentos:

- o painel da última execução fica publicado em **https://pauloh7.github.io/sentinela-editais/**, junto com a [`editais.html`](https://pauloh7.github.io/sentinela-editais/editais.html): todos os editais da última coleta aprovada de cada cidade, do mais recente ao mais antigo, com filtro por cidade, modalidade, situação e palavras do número ou do objeto, e o [`editais.csv`](https://pauloh7.github.io/sentinela-editais/editais.csv) com os mesmos editais e o objeto inteiro;
- o `resultado.json` e o painel de cada execução vão para o branch [`dados`](https://github.com/Pauloh7/sentinela-editais/tree/dados), de onde a execução seguinte lê a estrutura e os totais anteriores, junto com a base das novidades (`editais/<cidade>.jsonl` e `editais_base.json`, só a versão atual; o histórico fica no git, e cidade com a base igual mantém o mesmo arquivo);
- as respostas brutas e o `editais.jsonl` ficam como artefato da execução no Actions por 90 dias;
- a execução fica vermelha quando alguma cidade termina `erro` ou `suspeito`, e o GitHub avisa o dono do repositório; falha do PNCP é só aviso, porque o PNCP não entra no veredito, até falhar na mesma cidade em 3 execuções seguidas, quando também deixa a execução vermelha;
- a página de resumo da execução no GitHub Actions traz uma tabela com o veredito, os totais, o status e o custo do PNCP (pedidos, repetições, segundos) e as novidades de cada cidade.

Antes de agendar, uma sonda em 19/12/2026 conferiu que uma máquina do GitHub (nos Estados Unidos) recebe as mesmas respostas que uma máquina no Brasil: robots.txt, primeira página da listagem e CSV dos 11 portais.

## Vereditos

Cada cidade termina com um de quatro resultados. Nenhum é dado por omissão.

| Veredito | Quando |
|---|---|
| `ok` | todas as regras passaram |
| `vazio_confirmado` | total 0, com a mensagem do próprio portal ("Nenhum edital foi encontrado") dentro da área de resultado, e nenhum item ou link de edital em lugar nenhum da página |
| `suspeito` | a coleta bate, mas algo mudou ou não é conhecido: situação nova, rótulo novo, estrutura nova em relação à execução anterior, queda brusca do total |
| `erro` | alguma prova falhou: total, paginação, contagem, CSV, contrato, robots.txt, HTTP |

Uma nota (gravidade `ok`) aparece no relatório sem piorar o veredito. Existem dois tipos. Um é título vazio, campo obrigatório ausente ou rótulo sem valor, quando o CSV da mesma sessão também vem vazio para aquele edital e o resto da linha bate: aí é o portal que não informa, e sem essa confirmação é erro. O outro é arquivo que veio na 2ª tentativa: quando a conexão cai sem resposta do portal (fechada, recusada ou tempo esgotado), o coletor espera a pausa de sempre e tenta mais uma vez. Status HTTP, redirecionamento e conteúdo fora do formato não ganham nova tentativa, e uma segunda queda é erro.

## Regras

**Total e paginação.** O portal informa o total (`<span class="sw_qtde_resultados">952</span>`) e o número de páginas. O raspador exige que:

- o total seja legível e igual em todas as páginas;
- o número de páginas seja `ceil(total / 50)`;
- cada página tenha exatamente `min(50, total − 50 × (página − 1))` itens;
- os editais distintos extraídos somem o total;
- nenhum id se repita entre páginas.

**Duas contagens por página.** Os itens são contados pelo seletor (`div.ed_edital`) e, à parte, pelos links de detalhe (`/portal/editais/0/1/<id>/`). Também se procura item ou link de edital na página inteira, fora da área de listagem. Se as contagens divergirem, a leitura não é confiável.

**Mensagem.** O texto ao lado do total precisa combinar com ele: "Nenhum edital foi encontrado" (0), "edital encontrado" (1) ou "editais encontrados" (2 ou mais).

**Segunda leitura: o CSV do portal.** O botão "CSV" exporta a última listagem aberta na sessão. Depois de cada página, o raspador baixa o CSV na mesma sessão e compara linha a linha: título e descrição, nº da licitação, do edital e do processo, postagem, realização, modalidade e situação. Os valores estimado e homologado só existem no CSV, e só são copiados para o edital quando a linha inteira bateu. O CSV do portal tem três armadilhas, todas vistas em dados reais:

- não usa aspas, e o título ou a descrição podem conter `;` (41 das 50 linhas da página 1 de Andradina);
- a descrição pode conter quebra de linha, o que parte o registro em várias linhas físicas;
- o texto vem com entidades HTML (`kit&#39;s` no lugar de `kit's`).

Por isso as 11 colunas da direita são lidas pela posição a partir do fim, o registro é remontado juntando linhas até fechar as 13 colunas com uma data na coluna de postagem, e as entidades são desfeitas antes de comparar.

**Contrato de cada edital.**

- Título, postagem, modalidade e situação são obrigatórios.
- Datas só nos formatos `dd/mm/aaaa` ou `dd/mm/aaaa às HHhMM`.
- Rótulo presente sem valor é erro, salvo quando o CSV confirma que o portal deixou o campo vazio (vira nota).
- A lista de situações é positiva: só entra o que foi visto no portal. Situação fora dela não é encaixada em nenhuma categoria e vira `suspeito`. `-` é o "sem situação" do próprio portal.

**Estrutura.** Cada execução guarda as classes `ed_*`/`sw_*` da listagem e os rótulos dos campos. Um elemento que não existia na execução anterior torna a cidade `suspeito`.

**robots.txt.** A coleta lê o robots.txt de cada portal antes de começar e respeita o `Crawl-delay`. As páginas da listagem ficam em `/portal/editais/`; o que os portais bloqueiam é `/editais/`, onde estão os arquivos dos editais, que o raspador não baixa.

**Carga nos portais.** Até quatro portais são coletados ao mesmo tempo, nunca dois no mesmo servidor: portais com o mesmo nome (com ou sem `www.`) ou o mesmo IP são coletados um depois do outro, porque domínios diferentes da Instar respondem do mesmo IP (em 20/12/2026, Candeias, Itapuí e Inocência em 177.70.14.19). Dentro de um portal há uma única sessão e uma requisição por vez, com 2 segundos de pausa entre elas (ou o `Crawl-delay`, se for maior), então nenhum servidor recebe mais tráfego do que numa coleta em sequência. `--portais-simultaneos 1` coleta um portal depois do outro.

**Carga no PNCP.** O PNCP não depende do portal, então começa junto com a coleta, um município por vez, com pelo menos 2,5 s entre o início de dois pedidos. A API não manda `Retry-After` nem informa o limite; medido em 20/12/2026: com 2 s entre os pedidos, 45 seguidos sem HTTP 429; com cerca de 1,5 s (a pausa antiga de 1 s mais a resposta), 429 a partir do 8º pedido. Numa coleta local de 20/12/2026 com a pausa antiga e três municípios ao mesmo tempo, 220 dos 424 pedidos levaram 429. 429, 5xx e queda de conexão têm até seis tentativas no total, esperando 5 s e dobrando até 60 s; a consulta que ainda falha fica como falha, nunca como zero compras. O log e o `pncp.json.gz` mostram os pedidos, as repetições por motivo e os segundos de cada município.

## Terceira fonte: o PNCP

A Lei 14.133/2021 obriga a publicação das contratações no PNCP, que tem API pública. Para cada prefeitura com CNPJ em `cidades.yaml`, o raspador busca as contratações dos últimos 60 dias e procura cada uma entre os editais raspados.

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

## Cidades novas

Uma cidade nova entra em dois passos:

1. **Achar.** `GITHUB_TOKEN=$(gh auth token) python scripts/candidatas_querido_diario.py candidatas.yaml` lista as prefeituras cujo diário oficial o Querido Diário raspa num portal Instar: os raspadores que herdam de `BaseInstarSpider` trazem o código IBGE e o endereço do portal. A busca de código do GitHub exige token.
2. **Testar.** `python -m sentinela.executar candidatas cidades.yaml candidatas.yaml saida` pula as que já estão em `cidades.yaml` (mesmo domínio, com ou sem `www.`, ou mesmo código IBGE) e, uma de cada vez, roda a coleta completa com as regras da coleta diária. Só aprova o veredito `ok` com algum edital postado nos últimos 365 dias: `vazio_confirmado` (módulo sem nenhum edital), `suspeito`, `erro` e módulo parado ficam de fora com o motivo. Para a aprovada, o CNPJ é o órgão "MUNICIPIO DE <NOME>" que publicou no PNCP com o código IBGE em 180 dias, ou o CNPJ do rodapé do site, aceito só se o cadastro de órgãos do PNCP tiver essa razão social. O comando imprime as linhas para `cidades.yaml` e grava `saida/candidatas.json` com todas as avaliações e as respostas brutas de cada portal. As linhas não entram sozinhas no arquivo: a conferência é manual.

Em 20/12/2026, com as 4 primeiras candidatas do Querido Diário fora de `cidades.yaml` (111 raspadores Instar no ramo `main`): Carmo da Cachoeira (485 editais, o último postado em 07/12/2026) foi aprovada, com o CNPJ do PNCP, e entrou em `cidades.yaml`. Campo Belo (569) saiu `ok`, mas o último edital do portal é de 31/05/2019, enquanto o PNCP tinha 121 compras dela nos 60 dias anteriores, publicadas pela IPM Sistemas e pelo Compras.gov.br: é por isso que a regra do módulo parado existe. Betim (2.432) e Carmo do Rio Claro (1.367) saíram `suspeito`, com um rótulo ("Valor Estimado", em 14 editais) e uma situação ("Redesignado", em 2) que o leitor não conhecia. A coleta levou de 0,7 a 3,6 minutos por cidade.

No mesmo dia, as 99 candidatas fora de `cidades.yaml` (Campo Belo, Betim e Carmo do Rio Claro inclusive) levaram 2h40, uma de cada vez, e 46 foram aprovadas. "Valor Estimado" e "Valor Homologado" apareceram em 14 delas, com o mesmo valor do CSV nas 154 ocorrências: os dois rótulos passaram a ser lidos e comparados com o CSV. "Redesignado" e "Encerrada" entraram na lista de situações. Refeita a verificação com as páginas já baixadas, mais 17 saíram aprovadas; Betim continua `suspeito`, com a situação "aberto" em minúscula em 1.527 editais. As outras 36 ficaram de fora: 14 sem a área de listagem conhecida, 8 com o módulo parado, 3 com edital fora da área de listagem, 3 com 404, 2 com linhas diferentes do CSV e 6 por outros motivos. Das 63 aprovadas, 20 entraram em `cidades.yaml` no mesmo dia (6 de MG, 2 do RS, 1 do PR e 11 de SP, em servidores diferentes), depois de coletadas de novo com o código final, todas `ok`; as outras 43 ficam para as próximas etapas.

## Teste de mutação

`tests/test_mutacao.py` parte de páginas e CSVs reais e muda uma coisa de cada vez. Nenhuma mutação pode sair `ok` nem `vazio_confirmado`. A tabela abaixo sai de `python scripts/tabela_mutacoes.py`.

| Mutação | Veredito | Regras que acusaram |
|---|---|---|
| sem o primeiro item | erro | CSV, itens por página, total |
| sem um item do meio | erro | CSV, itens por página, total |
| sem o último item | erro | CSV, itens por página, total |
| classe dos itens trocada | erro | CSV, itens por página, leitura, total |
| classe do título trocada | erro | CSV, contrato, leitura |
| total some da página | erro | total |
| total informado menor | erro | itens por página, total |
| mensagem de vazio com itens na página | erro | mensagem |
| rótulo Situação vira Status no item do meio | erro | CSV, contrato |
| Nº Processo vazio no último item | erro | CSV, contrato |
| Situação vazia no primeiro item | erro | CSV, contrato |
| postagem em formato novo no primeiro item | erro | CSV, contrato |
| item repetido no lugar do seguinte | erro | CSV, total, unicidade |
| dois itens trocados de lugar | erro | CSV |
| link de detalhe aponta para outro edital | erro | leitura |
| título vazio no último item | erro | CSV, contrato |
| título do item do meio ganha uma palavra | erro | CSV |
| descrição alterada no item do meio | erro | CSV |
| CSV sem a última linha | erro | CSV |
| CSV com título trocado no meio | erro | CSV |
| CSV com postagem e realização trocadas | erro | CSV |
| CSV cortado no meio de um registro | erro | CSV |
| CSV só com o cabeçalho | erro | CSV |
| CSV não baixado | erro | CSV |
| página vazia: sem a mensagem de vazio | erro | mensagem |
| página vazia: mensagem de indisponibilidade no lugar | erro | mensagem |
| página vazia: total 0 com um item na página | erro | leitura |
| página vazia: frase de vazio solta fora da área de resultado | erro | mensagem |
| página vazia: área de listagem ausente | erro | estrutura (0 áreas de listagem na página) |

Algumas mutações só são pegas pela comparação com o CSV: itens trocados de lugar, título ou descrição alterados, título esvaziado. Sem a segunda leitura, elas passariam.

Um caso desses testes revelou um furo no próprio raspador. Um edital posto na página vazia logo depois do fim da área de listagem saía `vazio_confirmado`, porque a ausência era provada pelo mesmo seletor que não enxergava o item. A regra de procurar item e link de edital na página inteira veio daí.

## Execução de 19/12/2026

Execução `20261219T001341`: 11 cidades, 179 páginas, 8.564 editais, coletados de 00h13 a 00h45 de 19/12/2026 (horário de Brasília). O PNCP foi consultado na janela de 20/10 a 19/12/2026, com os registros baixados de 00h49 a 01h17 do mesmo dia. Os números abaixo saem de `python scripts/tabela_execucao.py data/execucoes/20261219T001341/resultado.json`, depois de `reverificar` com as regras atuais.

| Cidade | Veredito | Total no portal | Extraídos | PNCP (60 dias) |
|---|---|---|---|---|
| Andradina | `ok` | 952 | 952 | compras: 260; achadas pelo número e processo: 11; não achadas com disputa (pregão, concorrência…): 2; não achadas diretas (dispensa, inexigibilidade…): 247 |
| Aparecida | `ok` | 1060 | 1060 | compras: 46; achadas pelo número e processo: 19; mesmo processo, outro número no portal: 2; não achadas diretas (dispensa, inexigibilidade…): 25 |
| Macaubal | `ok` | 924 | 924 | não consultado (sem CNPJ) |
| Alto Alegre | `ok` | 406 | 406 | compras: 4; achadas com processo sem ano (processo repete o número): 4 |
| Arapeí | `ok` | 220 | 220 | compras: 2; achadas pelo número e processo: 2 |
| Candeias | `ok` | 915 | 915 | compras: 6; achadas pelo número e processo: 5; achadas com processo sem ano (processo sem ano): 1 |
| Costa Rica | `ok` | 1888 | 1888 | compras: 27; achadas pelo número e processo: 11; mesmo processo, outro número no portal: 1; sem chave para casar: 1; não achadas diretas (dispensa, inexigibilidade…): 14 |
| Itapuí | `ok` | 1432 | 1432 | compras: 11; achadas pelo número e processo: 10; não achadas diretas (dispensa, inexigibilidade…): 1 |
| Januária | `ok` | 766 | 766 | compras: 22; achadas com processo sem ano (números trocados): 5; achadas com processo sem ano (processo sem ano): 14; não achadas diretas (dispensa, inexigibilidade…): 3 |
| Inocência | `ok` | 1 | 1 | compras: 53; sem chave para casar: 3; não achadas com disputa (pregão, concorrência…): 37; não achadas diretas (dispensa, inexigibilidade…): 13 |
| Belford Roxo | `vazio_confirmado` | 0 | 0 | compras: 13; não achadas com disputa (pregão, concorrência…): 10; não achadas diretas (dispensa, inexigibilidade…): 3 |

### O que a primeira passada pegou

Com as regras de então, a mesma coleta saiu `ok` em 2 cidades, `vazio_confirmado` em 1, `suspeito` em 1 e `erro` em 7. Nenhum dos erros era de extração; todos eram diferenças entre o que o raspador esperava e o que os portais de fato publicam. Cada uma foi conferida nos arquivos brutos antes de mudar a regra:

- **Espaço não separável junto ao `;`** (12 linhas em Arapeí, Candeias, Costa Rica, Itapuí e Januária): a descrição começa com `\xa0` ou o título termina com ele. A página apara cada campo e o CSV não. Agora os espaços em volta do `;` saem dos dois lados antes de comparar.
- **Caractere de controle** (3 linhas em Januária): `\x02` no meio da descrição, no HTML bruto e no CSV. O lxml o descarta ao montar a árvore; o CSV o mantém. A normalização agora tira caracteres de controle dos dois lados.
- **Campo vazio no portal** (Realização vazia em 6 cidades, Postagem ausente em 8, título vazio em 2 cartas convite de Macaubal): nos casos vistos, o CSV da mesma sessão também vem vazio e a linha bate com a página. Isso passou a ser nota, só quando o CSV confirma. Sem o CSV, continua erro.
- **Situações novas** (Cancelada, Retificado, Adiado, Ratificada, em 6 cidades): deram `suspeito`, como a regra manda. Entraram na lista depois de vistas.

Antes dessa passada, Andradina já tinha mostrado duas falhas do leitor do CSV: quebra de linha dentro da descrição, que partia o registro em 3 das 20 páginas, e entidades HTML no texto (`kit&#39;s`).

### O que o PNCP mostrou

- **Andradina:** dois pregões publicados no PNCP não estão na listagem do portal coletada em 19/12/2026: o 65/2026 (processo 82/2026, publicado no PNCP em 26/11/2026) e o 89/2026 (processo 110/2026, publicado em 15/12/2026). A busca foi feita pelo número, pelo processo e pelas palavras do objeto.
- **Inocência e Belford Roxo:** o portal tem 1 e 0 editais, enquanto o PNCP traz 37 e 10 contratações com disputa no período. A coleta está certa: o portal mostra isso mesmo, e o vazio de Belford Roxo vem com a mensagem do portal. O que o cruzamento mostra é que essas licitações não estão no módulo de editais da Instar dessas prefeituras. O campo `usuarioNome` de cada compra no PNCP diz qual sistema a enviou: na execução `20261220T083545` (janela de 21/10 a 20/12/2026), as 35 compras com disputa de Inocência que não estão no portal foram enviadas pela AZ INFORMATICA LTDA (32, três delas com link para o comprasbr.com.br) e pela Licitar Digital (3); as 10 de Belford Roxo, pelo Compras.gov.br (8) e pela ECustomize Consultoria em Software S.A, com link para o portaldecompraspublicas.com.br (2). O painel mostra essa contagem acima da lista das compras com disputa não achadas.
- **Processo sem ano no PNCP:** em 6 das 10 prefeituras com CNPJ, alguma compra vem com o campo `processo` sem ano. Nas que casaram (Januária, Alto Alegre e Candeias), ele traz o processo sem o ano ("172"), os números trocados (o PNCP diz pregão 166/2026, processo "43"; o portal diz licitação 43/2026, processo 166/2026) ou o próprio número da compra ("5"). Os três padrões casam só com um único candidato da mesma família de modalidade, e são contados à parte. Antes disso, os 5 pregões com números trocados de Januária apareciam como "não achados", e eram falso alarme.
- **Mesmo processo, outro número** (2 em Aparecida, 1 em Costa Rica): em Aparecida, o PNCP publica a inexigibilidade 30/2026 com o processo 144/2026, que no portal é o Chamamento Público 8/2026; o caso da 19/2026 (processo 80/2026, Chamamento 5/2026) é igual. O caso de Costa Rica não foi olhado.
- **Contratações diretas** (dispensa, inexigibilidade, credenciamento): a maior parte das não achadas. O portal normalmente não as lista como edital, por isso ficam separadas.

### Reexecução ao vivo no mesmo dia

Execução `20261219T153309`, de 15h33 a 15h49 de 19/12/2026, com o código do commit `a1e632b`: as 11 cidades tiveram os mesmos vereditos e totais da execução acima, e os 8.564 editais saíram idênticos campo a campo (comparados por cidade e id do portal). O cruzamento com o PNCP falhou nas 10 cidades com CNPJ: `pncp.gov.br` estava servindo um certificado emitido às 04h57 desse dia e válido só para `www.pncp.gov.br`, e as 20 consultas de cada cidade terminaram em `CERTIFICATE_VERIFY_FAILED`. O painel mostrou "falhou (20 consultas)" em cada cidade, e não zero compras, e os vereditos não mudaram, porque o PNCP não entra neles.

Em 20/12/2026 a coleta passou a usar `www.pncp.gov.br`. Os registros do PNCP desta execução foram baixados de novo na mesma janela (20/10 a 19/12/2026) com o comando `pncp`, sem nenhuma consulta falhando, e o `reverificar` refez o cruzamento: nas 10 cidades ele saiu idêntico ao da execução acima.

## Limites conhecidos

- A amostra de cidades vem dos portais Instar que o [Querido Diário](https://github.com/okfn-brasil/querido-diario) usa para diários oficiais (111 em 16/12/2026). Numa amostra de 20 delas, conferida em 18/12/2026, 17 tinham o módulo de editais, Brejo Alegre e Porangaba devolveram página sem lista e São Roque redireciona para uma página 404. O total de prefeituras que usam a Instar não foi levantado.
- Só a listagem é lida. A página de detalhe de cada edital (arquivos, contratos, vencedores, movimentações) fica para depois.
- Os termos de uso lidos foram os de Aparecida: permitem reproduzir o conteúdo "em parte ou na íntegra" e vedam a reprodução alterada e para fins comerciais. Cada prefeitura publica os seus, e os das outras cidades não foram lidos.
- Macaubal não aparece na busca de órgãos pelo código IBGE (`orgaos`, 180 dias). O CNPJ dela veio do rodapé do site da prefeitura, e o PNCP o cadastra como "MUNICIPIO DE MACAUBAL". Em 20/12/2026 o PNCP tinha 1 compra desse CNPJ de 21/12/2024 a 20/12/2026 (a Concorrência Eletrônica 90005, publicada em 11/02/2026 pelo Compras.gov.br), enquanto o portal mostra os pregões eletrônicos 25 a 29/2026, postados de 27/10 a 09/12/2026. O cruzamento só procura no portal as compras do PNCP, então essa diferença aparece só como "compras: 0".

## Licença

O código está sob a [licença MIT](LICENSE). As páginas e os CSVs de `tests/fixtures/` foram copiados dos portais das prefeituras para testar a leitura; não estão cobertos pela licença MIT e seguem os termos de uso de cada portal.
