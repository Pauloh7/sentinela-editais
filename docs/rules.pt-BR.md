[← README](../README.pt-BR.md) · *Read in English: [rules.md](rules.md).*

# Regras

**Total e paginação.** O portal informa o total (`<span class="sw_qtde_resultados">952</span>`) e o número de páginas. O raspador exige que:

- o total seja legível e igual em todas as páginas;
- o número de páginas seja `ceil(total / 50)`;
- cada página tenha exatamente `min(50, total − 50 × (página − 1))` itens;
- os editais distintos extraídos somem o total;
- nenhum id se repita entre páginas.

**Duas contagens por página.** Os itens são contados pelo seletor (`div.ed_edital`) e, à parte, pelos links de detalhe (`/portal/editais/0/1/<id>/`). Também se procura item ou link de edital na página inteira, fora da área de listagem. Se as contagens divergirem, a leitura não é confiável.

**Mensagem.** O texto ao lado do total precisa combinar com ele: "Nenhum edital foi encontrado" (0), "edital encontrado" (1) ou "editais encontrados" (2 ou mais).

**Segunda leitura: o CSV do portal.** O botão "CSV" exporta a última listagem aberta na sessão. Depois de cada página, o raspador baixa o CSV na mesma sessão e compara linha a linha: título e descrição, nº da licitação, do edital e do processo, postagem, realização, atualização, modalidade e situação. Os valores estimado e homologado só existem no CSV, e só são copiados para o edital quando a linha inteira bateu. O CSV do portal tem três armadilhas, todas vistas em dados reais:

- não usa aspas, e o título ou a descrição podem conter `;` (41 das 50 linhas da página 1 de Andradina);
- a descrição pode conter quebra de linha, o que parte o registro em várias linhas físicas;
- o texto vem com entidades HTML (`kit&#39;s` no lugar de `kit's`).

Por isso as 11 colunas da direita são lidas pela posição a partir do fim, o registro é remontado juntando linhas até fechar as 13 colunas com uma data na coluna de postagem, e as entidades são desfeitas antes de comparar.

**Contrato de cada edital.**

- Título, postagem, modalidade e situação são obrigatórios.
- Datas só nos formatos `dd/mm/aaaa` ou `dd/mm/aaaa às HHhMM`.
- A data de atualização só é lida do bloco que diz "Atualizado em:". O portal dá a mesma classe ao bloco das etiquetas do edital ("COVID-19", "SAÚDE"), então um bloco só é pulado quando tem a classe própria das etiquetas; qualquer outro texto é erro.
- Rótulo presente sem valor é erro, salvo quando o CSV confirma que o portal deixou o campo vazio (vira nota).
- A lista de situações é positiva: só entra o que foi visto no portal. Situação fora dela não é encaixada em nenhuma categoria e vira `suspicious`. `-` é o "sem situação" do próprio portal.

**Estrutura.** Cada execução guarda as classes `ed_*`/`sw_*` da listagem e os rótulos dos campos. Um elemento que não existia na execução anterior torna a cidade `suspicious`.

**robots.txt.** A coleta lê o robots.txt de cada portal antes de começar e respeita o `Crawl-delay`. As páginas da listagem ficam em `/portal/editais/`; o que os portais bloqueiam é `/editais/`, onde estão os arquivos dos editais, que o raspador não baixa.

**Carga nos portais.** Até quatro portais são coletados ao mesmo tempo, nunca dois no mesmo servidor: portais com o mesmo nome (com ou sem `www.`) ou o mesmo IP são coletados um depois do outro, porque domínios diferentes da Instar respondem do mesmo IP (em 20/12/2026, Candeias, Itapuí e Inocência em 177.70.14.19). Dentro de um portal há uma única sessão e uma requisição por vez, com 2 segundos de pausa entre elas (ou o `Crawl-delay`, se for maior), então nenhum servidor recebe mais tráfego do que numa coleta em sequência. `--concurrent-portals 1` coleta um portal depois do outro.

**Carga no PNCP.** O PNCP não depende do portal, então começa junto com a coleta, um município por vez, com pelo menos 2,5 s entre o início de dois pedidos. A API não manda `Retry-After` nem informa o limite; medido em 20/12/2026: com 2 s entre os pedidos, 45 seguidos sem HTTP 429; com cerca de 1,5 s (a pausa antiga de 1 s mais a resposta), 429 a partir do 8º pedido. Numa coleta local de 20/12/2026 com a pausa antiga e três municípios ao mesmo tempo, 220 dos 424 pedidos levaram 429. 429, 5xx e queda de conexão têm até seis tentativas no total, esperando 5 s e dobrando até 60 s; a consulta que ainda falha fica como falha, nunca como zero compras. O log e o `pncp.json.gz` mostram os pedidos, as repetições por motivo e os segundos de cada município.
