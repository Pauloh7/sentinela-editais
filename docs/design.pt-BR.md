[← README](../README.pt-BR.md) · *Read in English: [design.md](design.md).*

# Design

Para que o sistema serve, como uma coleta acontece e as decisões por trás dela, com as alternativas consideradas e o custo de cada escolha. Os números vêm de coletas medidas, com a data; estimativas estão marcadas como tal.

## Problema e objetivos

As prefeituras publicam seus editais em portais comprados de poucos fornecedores. Um raspador desses portais falha em silêncio: a página muda e o código devolve menos editais, ou nenhum, e ninguém percebe porque "nenhum edital" é uma resposta válida.

Objetivos:

1. **Nunca informar um resultado que não consegue provar.** "Nenhum edital" exige a mensagem do próprio portal; "todos os editais" exige contagens independentes que concordem.
2. **Toda falha pode ser reproduzida** sem voltar ao portal, que pode ter mudado até lá.
3. **Respeitar servidores públicos pequenos**: robots.txt, pausa entre requisições, uma requisição por vez em cada servidor.
4. **Rodar sozinho e sem custo**: agenda diária, painel público, alerta quando uma cidade falha.

Fora do escopo: ler os arquivos dos editais (PDFs), atualização em tempo real e o universo completo de prefeituras (a amostra vem de portais que o [Querido Diário](https://github.com/okfn-brasil/querido-diario) já conhece).

## Arquitetura

```mermaid
flowchart LR
    Y[cities.yaml] --> R[runner]
    R -->|uma thread por servidor,<br/>4 servidores por vez| C[coleta<br/>Instar ou Assesi]
    R -->|uma thread, 2,5 s entre requisições| P[pncp_cache]
    C -->|páginas, CSV ou exportação| F[(data/runs/&lt;coleta&gt;/)]
    P -->|registros por CNPJ, cobertura| K[(data/pncp/)]
    F --> V[verificação<br/>por portal]
    V --> X[mudanças<br/>desde a última aprovada]
    K --> Q[cruzamento<br/>PNCP x portal]
    V --> O[result.json, notices.jsonl]
    X --> O
    Q --> O
    O --> W[painel, lista, CSV, feed Atom]
    O --> G[(ramo dados)]
    W --> H[GitHub Pages]
```

| Módulo | Papel |
|---|---|
| `portals` | O software de portal de cada cidade (`portal:` no `cities.yaml`) e como ele é coletado, relido, verificado, casado com o PNCP e linkado. |
| `collection` | HTTP: robots.txt, pausa, uma nova tentativa em conexão caída, respostas brutas guardadas comprimidas. |
| `instar`, `assesi` | Leitores. Leem e descrevem a página (total, itens, links, rótulos); nunca a julgam. |
| `verification`, `assesi_verification` | As regras que transformam o que foi lido em veredito e achados. |
| `pncp`, `pncp_cache`, `pncp_store` | A terceira fonte: consultas, o cache incremental, e o retrato e o resumo de cada cidade. |
| `pncp_match` | Como as compras do PNCP são casadas com os editais, sem rede. |
| `changes` | O que mudou desde a última coleta aprovada de cada cidade. |
| `runner` | Orquestração: threads, ordem de saída, métricas da coleta, `reverify`. |
| `panel`, `listing`, `feed` | Saídas estáticas. |
| `alerts` | Quais falhas precisam de alguém, e o que fazer com a issue de cada uma. |

## Uma coleta

1. As cidades são agrupadas por servidor (nome com e sem `www.` e endereço IP: domínios diferentes da Instar respondem do mesmo IP). Até quatro servidores são coletados ao mesmo tempo, cada um por uma única thread, então nenhum servidor recebe duas requisições simultâneas.
2. Ao mesmo tempo, uma única thread do PNCP atualiza o cache (abaixo). Cada cidade é liberada assim que a parte dela do PNCP fica pronta, então o cruzamento da primeira cidade não espera a última.
3. Toda resposta vai para o disco antes de ser lida. O leitor descreve a página; a verificação decide.
4. As cidades são verificadas e gravadas na ordem do `cities.yaml`, qualquer que seja a ordem em que terminaram, então duas coletas dos mesmos dados geram os mesmos arquivos.
5. Uma cidade que termina `ok` ou `confirmed_empty` vira a própria referência para a próxima coleta; qualquer outra mantém a anterior.
6. No GitHub Actions a coleta grava `result.json`, as referências e o cache do PNCP no ramo `dados`, publica o painel e fica vermelha quando alguma cidade termina `error` ou `suspicious`. Cada uma dessas cidades tem uma issue no GitHub, aberta pela primeira coleta que falha e fechada pela que comprova a cidade de novo.

## Decisões

### Provar, não supor

Um veredito vem de evidência positiva. Quatro resultados, nenhum por padrão: `ok`, `confirmed_empty`, `suspicious`, `error`. Situações e rótulos são listas positivas do que foi visto no portal; qualquer outra coisa é `suspicious`, sem ser encaixada na categoria mais próxima. Total 0 é erro, a menos que a mensagem do próprio portal esteja na área de resultado e não haja item nem link de edital em lugar nenhum da página.

*Custo:* uma situação nova num único portal deixa a cidade vermelha até alguém olhar. É de propósito: a alternativa é descobrir meses depois, pelos dados que faltaram.

### Duas leituras do portal, uma terceira fonte fora do veredito

Cada portal é lido duas vezes, de formas que falham de jeitos diferentes: na Instar a listagem HTML e o CSV exportado na mesma sessão; na Assesi a listagem HTML e a exportação JSON da lista inteira. Dentro de cada página os itens também são contados de formas independentes (Instar: seletor do item e links de detalhe; Assesi: linhas, links de detalhe e os microdados do TCE-PB).

O PNCP é outro tipo de evidência: diz o que a prefeitura *publicou*, não se o raspador *leu* o portal direito. Uma prefeitura que não envia uma compra ao PNCP não é defeito do raspador. Por isso o PNCP tem coluna própria e só deixa a coleta vermelha depois de falhar na mesma cidade em 3 coletas seguidas.

*Alternativa considerada:* usar o PNCP como referência do veredito. Rejeitada: ele atrasa, deixa compras de fora (Macaubal tinha 1 compra no PNCP de dez/2024 a dez/2026 enquanto o portal listava cinco pregões postados de 27/10 a 09/12/2026) e faria o veredito depender da disponibilidade de terceiros.

### Guardar as respostas brutas e verificar de novo sem rede

Toda página, CSV, exportação e resposta do PNCP fica guardada comprimida. O `reverify` aplica as regras atuais a uma coleta passada, sem rede. É assim que uma regra nova é testada em meses de páginas reais antes de chegar à coleta diária, e que uma falha é investigada depois que o portal mudou.

*Custo:* armazenamento. Os arquivos brutos ficam como artefato do Actions por 90 dias, fora do git; só os resultados e as referências vão para o ramo `dados`.

### Um ramo do git como banco de dados

O `dados` guarda o `result.json` de cada coleta, a referência de cada cidade e o cache do PNCP. O histórico de um edital é o `git log` de um arquivo, e uma mudança na referência é um diff legível.

*Alternativas consideradas:* SQLite no repositório (diff binário, conflito de merge), banco hospedado (custo, credenciais e mais uma coisa para manter de pé). Um ramo é grátis, auditável, e a coleta seguinte o lê com um checkout do ramo.

*Custo e limite:* o ramo cresce a cada coleta. Em 20/12/2026, com 6 coletas de 11–12 cidades em 8 commits, o pack tinha 1,3 MiB. As referências guardam só a versão atual (o git guarda o histórico), então o crescimento é só o que de fato mudou.

### Threads, não asyncio

A coleta depende de E/S, mas quem define a velocidade é a cortesia, não o cliente: pausa de 2 s entre requisições em cada servidor e 2,5 s entre requisições ao PNCP. Com esse ritmo, concorrência só ajuda entre servidores, e quatro threads já bastam. Threads mantêm a coleta de cada cidade como uma função sequencial simples (fácil de ler, de testar com transporte falso e de parar na primeira falha), e o ritmo do PNCP é um lock.

*Quando mudar:* com centenas de servidores numa coleta, o limite passaria a ser o número de threads, não o ritmo; aí a coleta por cidade continua igual e só o runner muda.

### PNCP: guardar o que foi lido e pedir por estado só os dias novos

Antes do cache, cada coleta baixava de novo 60 dias de cada cidade, por CNPJ, uma consulta por modalidade: 204 requisições ao PNCP para 11 cidades e 244 para 12 (coletas de 20/12/2026). Quase tudo era o mesmo dado da véspera.

Agora os registros ficam guardados por CNPJ, com o período que cobrem. Uma cidade cuja cobertura chega ao fim da janela não pede nada. As outras são agrupadas numa consulta por estado (`uf`) para os dias que faltam, e uma cidade sem cobertura é completada por CNPJ. A janela termina na véspera da coleta, então um dia só é lido depois de terminado.

A consulta por estado foi comparada com a consulta por CNPJ em dados reais antes da mudança: em 18/12/2026 para 6 cidades de SP, e de 15 a 17/12 para 17 de SP e 9 de MG (SP 3.529 registros em 87 requisições, MG 1.436 em 44). Todas as cidades tiveram os mesmos registros pelos dois caminhos.

*Falhar fechado:* cada modalidade tem que devolver tantos registros distintos quanto o `totalRegistros`; modalidade incompleta nunca é guardada; um lote que falhou não muda nada do que estava guardado.

*Troca:* a consulta por estado baixa o estado inteiro para ficar com algumas cidades. Compensa porque o custo cresce com o número de estados e de dias, não com o de cidades.

### Um registro de portais

O segundo fornecedor entrou como um par de módulos (leitor e regras) e uma entrada em `portals.PORTALS`. A coleta, o `reverify`, o cache do PNCP, as mudanças, o painel e o feed não sabem qual fornecedor a cidade usa. A entrada também tem o endereço de um edital e a regra que casa as compras do PNCP com os editais, já que cada portal numera os editais do seu jeito. Cada fornecedor tem as próprias regras em vez de um mínimo denominador comum: o que conta como prova depende do que o portal oferece.

### Um site estático

O painel, a lista de editais, o CSV e o feed Atom são arquivos no GitHub Pages, refeitos a cada coleta. Nada para manter rodando, nada para atacar, e o feed deixa qualquer pessoa acompanhar uma cidade sem criar conta.

### Falhas como issues

Uma execução vermelha diz que algo falhou; a issue diz o quê, desde quando e se já acabou. É uma por cidade, então uma falha que dura uma semana é uma issue, e não sete avisos. Para fechar vale a mesma regra dos vereditos: uma cidade fora da coleta, ou uma coleta sem resultado, não prova nada e deixa a issue aberta. O `alerts` só decide, a partir do resultado e das issues abertas, e um script pequeno aplica as decisões com o `gh`, então as regras são testadas sem o GitHub.

*Custo:* a execução tem permissão de escrita nas issues, e uma execução que o GitHub interrompe antes de os passos começarem não deixa issue, só a execução vermelha, ou nem isso.

## Modos de falha

| O que acontece | Resultado |
|---|---|
| O portal muda uma classe, um rótulo ou a paginação | as contagens ou o contrato quebram: `error`; só um elemento novo: `suspicious` |
| O portal devolve lista vazia sem a mensagem de "nenhum resultado" | `error` |
| A conexão cai | uma nova tentativa depois da pausa, registrada como nota; a segunda queda é `error` |
| Erro HTTP, redirecionamento, conteúdo de outro tipo, robots.txt proíbe | `error`, sem nova tentativa |
| A exportação discorda da listagem, item a item | `error` |
| O total cai mais da metade (a partir de 20) | `suspicious` |
| O PNCP falha ou demora | a coluna do PNCP da cidade mostra a falha; o veredito não muda; vermelho, com issue, depois de 3 coletas seguidas |
| Um defeito na atualização do PNCP | cada cidade recebe uma falha do PNCP; a coleta continua |
| Um defeito na coleta de uma cidade | essa cidade fica `error`; as outras continuam |
| A coleta para antes de gravar o resultado | uma issue sobre a execução, com o passo que falhou |
| Falta o arquivo de referência de uma cidade | a coleta para, em vez de mostrar todos os editais como novos |

## Escala

Medido no GitHub Actions em 21/12/2026, com as 37 cidades (33.864 editais, 1.437 requisições aos portais): a primeira coleta, que teve de baixar 60 dias do PNCP para cada cidade, levou 64 minutos e 746 requisições ao PNCP; a seguinte, no mesmo dia e com os registros guardados, levou 15 minutos e nenhuma. Uma coleta diária também pede ao PNCP o dia anterior, numa consulta por estado; isso ainda não foi medido.

*Estimativa*, não medida: o tempo de uma coleta é limitado pelo maior grupo de servidor (requisições × 2 s) e pela fila do PNCP (requisições × 2,5 s). Para algumas centenas de cidades os próximos limites seriam, nesta ordem: o tempo máximo de 180 minutos do workflow, o número de threads e o tamanho dos lotes do PNCP na primeira coleta (todas completadas por CNPJ). A divisão natural é por estado, um job do workflow por estado, já que os lotes do PNCP já são por estado.

## Ainda não feito

- Ler a página de detalhe de cada edital (arquivos, vencedores, contratos).
- Casar os editais da Assesi cujo número não está em nenhum dos formatos conhecidos (em 20/12/2026, 10 de 411 em Canindé e 36 de 128 em Tartarugalzinho): uma compra de um deles aparece como não achada.
- Levantar quantas prefeituras usam cada fornecedor.
