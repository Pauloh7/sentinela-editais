"""Página e CSV com todos os editais da base; a página filtra por cidade, modalidade, situação e texto.

Os dois saem da base das novidades (``editais/<cidade>.jsonl`` e ``editais_base.json`` na pasta de dados): para cada
cidade, os editais da última coleta aprovada. Os dados vão dentro do próprio HTML, para a página abrir também direto
do disco.
"""

from __future__ import annotations

import csv
import html
import json
import re
from pathlib import Path
from typing import Any

import yaml

from sentinela.novidades import ler_base
from sentinela.painel import url_edital

ARQUIVO_LISTA = "editais.html"
"""Nome da página gerada na pasta de destino."""
ARQUIVO_CSV = "editais.csv"
"""Nome do CSV gerado ao lado da página."""
COLUNAS_CSV = (
    "cidade", "execucao", "id_portal", "numero", "processo", "modalidade", "situacao", "titulo", "objeto",
    "postagem", "realizacao", "atualizado", "valor_estimado", "valor_homologado", "url",
)
"""Colunas do CSV: o objeto vai inteiro, e as datas como o portal mostra."""
DATA_PORTAL = re.compile(r"^(\d{2})/(\d{2})/(\d{4})(?: às (\d{2})h(\d{2}))?$")
"""Data como o portal mostra: ``25/08/2025 às 16h30`` ou só ``25/08/2025``."""
TAMANHO_OBJETO = 300
"""Caracteres da descrição levados para a página."""
COLUNAS = ("cidade", "numero", "modalidade", "situacao", "objeto", "postagem", "realizacao", "atualizado", "url")
"""Ordem dos campos de cada edital no JSON da página (lista, não objeto, para a página ficar menor)."""


def data_iso(texto: str | None) -> str | None:
    """Converte uma data do portal para ``AAAA-MM-DD HH:MM``, que ordena como texto.

    Args:
        texto: Data como o portal mostra.

    Returns:
        A data convertida, ou ``None`` se o texto não estiver num formato conhecido.
    """
    casamento = DATA_PORTAL.match((texto or "").strip())
    if casamento is None:
        return None
    dia, mes, ano, hora, minuto = casamento.groups()
    return f"{ano}-{mes}-{dia} {hora or '00'}:{minuto or '00'}"


def _linha(edital: dict[str, Any], host: str | None) -> list[Any]:
    """Os campos de um edital na ordem de ``COLUNAS``.

    Args:
        edital: Edital como gravado na base das novidades.
        host: URL base do portal da cidade, ou ``None`` se a cidade saiu do arquivo de cidades.

    Returns:
        A linha para o JSON da página.
    """
    campos = edital.get("campos") or {}
    numero = campos.get("Nº Licitação") or campos.get("Nº Edital") or edital.get("titulo")
    return [
        edital["cidade"],
        numero,
        campos.get("Modalidade"),
        edital.get("situacao"),
        (edital.get("descricao") or edital.get("titulo") or "")[:TAMANHO_OBJETO],
        data_iso(campos.get("Postagem")),
        data_iso(campos.get("Realização")),
        data_iso(edital.get("atualizado_em")),
        url_edital(host, edital["id_portal"]) if host else None,
    ]


def _linha_csv(edital: dict[str, Any], host: str | None, execucao: str) -> list[Any]:
    """Os campos de um edital na ordem de ``COLUNAS_CSV``.

    Args:
        edital: Edital como gravado na base das novidades.
        host: URL base do portal da cidade, ou ``None`` se a cidade saiu do arquivo de cidades.
        execucao: Execução de onde vem o edital.

    Returns:
        A linha do CSV.
    """
    campos = edital.get("campos") or {}
    return [
        edital["cidade"], execucao, edital["id_portal"], campos.get("Nº Licitação") or campos.get("Nº Edital"),
        campos.get("Nº Processo"), campos.get("Modalidade"), edital.get("situacao"), edital.get("titulo"),
        edital.get("descricao"), campos.get("Postagem"), campos.get("Realização"), edital.get("atualizado_em"),
        edital.get("valor_estimado"), edital.get("valor_homologado"),
        url_edital(host, edital["id_portal"]) if host else None,
    ]


def gerar_lista(arquivo_cidades: Path, pasta_dados: Path, destino: Path) -> Path:
    """Gera a página e o CSV com os editais da base.

    Args:
        arquivo_cidades: YAML com as cidades (de onde vem o endereço do portal de cada uma).
        pasta_dados: Pasta ``data`` com a base das novidades.
        destino: Pasta onde gravar ``editais.html`` e ``editais.csv``.

    Returns:
        O caminho da página gerada.

    Raises:
        FileNotFoundError: Se a pasta de dados não tem a base das novidades.
    """
    editais, origem = ler_base(pasta_dados)
    if not origem:
        raise FileNotFoundError(f"sem base de editais em {pasta_dados}")
    hosts = {c["nome"]: c["host"] for c in yaml.safe_load(arquivo_cidades.read_text(encoding="utf-8"))["cidades"]}
    linhas = [_linha(e, hosts.get(cidade)) for cidade, lista in editais.items() for e in lista]
    dados = json.dumps({"colunas": COLUNAS, "editais": linhas, "base": origem}, ensure_ascii=False)
    total = html.escape(f"{len(linhas):,}".replace(",", "."))
    pagina = MODELO.replace("__TOTAL__", total).replace("__DADOS__", dados.replace("</", "<\\/"))
    destino.mkdir(parents=True, exist_ok=True)
    caminho = destino / ARQUIVO_LISTA
    caminho.write_text(pagina, encoding="utf-8")
    with (destino / ARQUIVO_CSV).open("w", encoding="utf-8-sig", newline="") as saida:
        escritor = csv.writer(saida)
        escritor.writerow(COLUNAS_CSV)
        for cidade, lista in editais.items():
            escritor.writerows(_linha_csv(e, hosts.get(cidade), origem[cidade]) for e in lista)
    return caminho


MODELO = """<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sentinela de editais: todos os editais</title>
<style>
body { font-family: system-ui, sans-serif; margin: 2rem; color: #222; }
form { display: flex; flex-wrap: wrap; gap: .5rem; margin: 1rem 0; }
input, select, button { font: inherit; padding: .3rem .5rem; }
input[type=search] { flex: 1 1 18rem; }
table { border-collapse: collapse; width: 100%; font-size: .9rem; }
th, td { border-bottom: 1px solid #ddd; padding: .4rem; vertical-align: top; text-align: left; }
td.d { white-space: nowrap; font-variant-numeric: tabular-nums; }
.nota { color: #555; font-size: .85rem; }
</style></head><body>
<h1>Sentinela de editais</h1>
<p><a href="index.html">Painel da coleta</a> · __TOTAL__ editais da última coleta aprovada de cada cidade ·
<a href="editais.csv" download>Baixar CSV</a> (UTF-8, separado por vírgula).</p>
<form id="filtros" onsubmit="return false">
  <input type="search" id="texto" placeholder="Buscar no número ou no objeto" aria-label="Buscar">
  <select id="cidade" aria-label="Cidade"><option value="">Todas as cidades</option></select>
  <select id="modalidade" aria-label="Modalidade"><option value="">Todas as modalidades</option></select>
  <select id="situacao" aria-label="Situação"><option value="">Todas as situações</option></select>
</form>
<p id="contagem" class="nota"></p>
<table>
<thead><tr><th>Cidade</th><th>Número</th><th>Modalidade</th><th>Situação</th><th>Objeto</th>
<th>Postagem</th><th>Realização</th></tr></thead>
<tbody id="corpo"></tbody></table>
<p><button id="mais" type="button">Mostrar mais</button></p>
<p id="base" class="nota"></p>
<script type="application/json" id="dados">__DADOS__</script>
<script>
const DADOS = JSON.parse(document.getElementById("dados").textContent);
const C = Object.fromEntries(DADOS.colunas.map((nome, i) => [nome, i]));
const PASSO = 200;
let visiveis = PASSO;
const normalizar = (t) => (t || "").normalize("NFD").replace(/[\\u0300-\\u036f]/g, "").toLowerCase();
const busca = DADOS.editais.map((e) => normalizar(e[C.numero] + " " + e[C.objeto]));
const ordem = DADOS.editais.map((_, i) => i).sort((a, b) => {
  const da = DADOS.editais[a][C.postagem] || DADOS.editais[a][C.atualizado] || "";
  const db = DADOS.editais[b][C.postagem] || DADOS.editais[b][C.atualizado] || "";
  return db.localeCompare(da);
});
function preencher(id, coluna) {
  const valores = [...new Set(DADOS.editais.map((e) => e[C[coluna]]).filter(Boolean))]
    .sort((a, b) => a.localeCompare(b, "pt-BR"));
  const select = document.getElementById(id);
  for (const valor of valores) select.add(new Option(valor, valor));
}
preencher("cidade", "cidade");
preencher("modalidade", "modalidade");
preencher("situacao", "situacao");
function data(iso) {
  if (!iso) return "—";
  const [d, h] = iso.split(" ");
  const [ano, mes, dia] = d.split("-");
  return `${dia}/${mes}/${ano}` + (h && h !== "00:00" ? ` ${h}` : "");
}
function celula(linha, texto, classe) {
  const td = linha.insertCell();
  td.textContent = texto ?? "—";
  if (classe) td.className = classe;
  return td;
}
function mostrar() {
  const texto = normalizar(document.getElementById("texto").value).split(/\\s+/).filter(Boolean);
  const filtro = Object.fromEntries(["cidade", "modalidade", "situacao"]
    .map((id) => [id, document.getElementById(id).value]));
  const achados = ordem.filter((i) => {
    const e = DADOS.editais[i];
    return Object.entries(filtro).every(([coluna, valor]) => !valor || e[C[coluna]] === valor)
      && texto.every((palavra) => busca[i].includes(palavra));
  });
  const corpo = document.getElementById("corpo");
  corpo.replaceChildren();
  for (const i of achados.slice(0, visiveis)) {
    const e = DADOS.editais[i];
    const linha = corpo.insertRow();
    celula(linha, e[C.cidade]);
    const numero = celula(linha, "");
    if (e[C.url]) {
      const a = document.createElement("a");
      a.href = e[C.url];
      a.textContent = e[C.numero] ?? "—";
      numero.append(a);
    } else {
      numero.textContent = e[C.numero] ?? "—";
    }
    celula(linha, e[C.modalidade]);
    celula(linha, e[C.situacao]);
    celula(linha, e[C.objeto]);
    celula(linha, data(e[C.postagem]), "d");
    celula(linha, data(e[C.realizacao]), "d");
  }
  const total = achados.length.toLocaleString("pt-BR");
  const mostrados = Math.min(visiveis, achados.length).toLocaleString("pt-BR");
  document.getElementById("contagem").textContent =
    `${total} edital(is); mostrando ${mostrados}, do mais recente ao mais antigo.`;
  document.getElementById("mais").hidden = achados.length <= visiveis;
}
for (const id of ["texto", "cidade", "modalidade", "situacao"]) {
  document.getElementById(id).addEventListener("input", () => { visiveis = PASSO; mostrar(); });
}
document.getElementById("mais").addEventListener("click", () => { visiveis += PASSO; mostrar(); });
document.getElementById("base").textContent = "Coleta de origem de cada cidade: " +
  Object.entries(DADOS.base).map(([cidade, execucao]) => `${cidade} ${execucao}`).join("; ") + ".";
mostrar();
</script>
</body></html>
"""
