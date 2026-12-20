[← README](../README.pt-BR.md) · *Read in English: [mutation-testing.md](mutation-testing.md).*

# Teste de mutação

`tests/test_mutation.py` parte de páginas e CSVs reais e muda uma coisa de cada vez. Nenhuma mutação pode sair `ok` nem `confirmed_empty`. A tabela abaixo sai de `python scripts/mutation_table.py --pt`.

| Mutação | Veredito | Regras que acusaram |
|---|---|---|
| sem o primeiro item | error | CSV, itens por página, total |
| sem um item do meio | error | CSV, itens por página, total |
| sem o último item | error | CSV, itens por página, total |
| classe dos itens trocada | error | CSV, itens por página, leitura, total |
| classe do título trocada | error | CSV, contrato, leitura |
| total some da página | error | total |
| total informado menor | error | itens por página, total |
| mensagem de vazio com itens na página | error | mensagem |
| rótulo Situação vira Status no item do meio | error | CSV, contrato |
| Nº Processo vazio no último item | error | CSV, contrato |
| Situação vazia no primeiro item | error | CSV, contrato |
| postagem em formato novo no primeiro item | error | CSV, contrato |
| item repetido no lugar do seguinte | error | CSV, total, unicidade |
| dois itens trocados de lugar | error | CSV |
| link de detalhe aponta para outro edital | error | leitura |
| título vazio no último item | error | CSV, contrato |
| título do item do meio ganha uma palavra | error | CSV |
| descrição alterada no item do meio | error | CSV |
| CSV sem a última linha | error | CSV |
| CSV com título trocado no meio | error | CSV |
| CSV com postagem e realização trocadas | error | CSV |
| CSV cortado no meio de um registro | error | CSV |
| CSV só com o cabeçalho | error | CSV |
| CSV não baixado | error | CSV |
| página vazia: sem a mensagem de vazio | error | mensagem |
| página vazia: mensagem de indisponibilidade no lugar | error | mensagem |
| página vazia: total 0 com um item na página | error | leitura |
| página vazia: frase de vazio solta fora da área de resultado | error | mensagem |
| página vazia: área de listagem ausente | error | estrutura (0 áreas de listagem na página) |

Algumas mutações só são pegas pela comparação com o CSV: itens trocados de lugar, título ou descrição alterados, título esvaziado. Sem a segunda leitura, elas passariam.

Um caso desses testes revelou um furo no próprio raspador. Um edital posto na página vazia logo depois do fim da área de listagem saía `confirmed_empty`, porque a ausência era provada pelo mesmo seletor que não enxergava o item. A regra de procurar item e link de edital na página inteira veio daí.
