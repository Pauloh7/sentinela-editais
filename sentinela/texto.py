"""Normalização de texto usada para comparar o que vem da página e do CSV."""

from __future__ import annotations

import re
import unicodedata

_ESPACOS = re.compile(r"\s+")
_CONTROLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def normalizar(texto: str | None) -> str:
    """Tira caracteres de controle, troca espaço não separável por espaço comum, junta espaços e apara.

    Caracteres de controle (fora tabulação e quebra de linha) aparecem no texto
    dos portais, como ``\\x02`` dentro de descrições em Januária em 19/12/2026. O
    leitor de HTML os descarta e o CSV os mantém; tirá-los aqui deixa as duas
    fontes comparáveis.

    Args:
        texto: Texto lido do HTML ou do CSV; ``None`` vira texto vazio.

    Returns:
        O texto normalizado.
    """
    if texto is None:
        return ""
    return _ESPACOS.sub(" ", _CONTROLE.sub("", texto).replace("\xa0", " ")).strip()


_NUMERO_E_ANO = re.compile(r"(?<![\d./])(\d{1,3}(?:\.\d{3})+|\d+)\s*/\s*(\d{4})(?![\d/])")


def numero_e_ano(texto: str | None) -> tuple[int, int] | None:
    """Extrai o par (número, ano) de identificadores como ``97/2026`` ou ``PC 000212/2026``.

    O ano precisa ter quatro dígitos; ``39.16`` ou ``36/16`` não são aceitos,
    porque o ano de dois dígitos não permite casar com o PNCP sem adivinhar o século.
    Ponto de milhar é aceito (``4.849/2026`` é 4849). Um par dentro de um código
    maior, como ``130/12994/2026``, não é aceito: não dá para saber qual parte é o número.

    Args:
        texto: Identificador como aparece no portal ou no PNCP.

    Returns:
        ``(número, ano)`` ou ``None`` quando o texto não tem exatamente um par desse formato.
    """
    if not texto:
        return None
    achados = _NUMERO_E_ANO.findall(texto)
    if len(achados) != 1:
        return None
    numero, ano = achados[0]
    return int(numero.replace(".", "")), int(ano)


def slug(nome: str) -> str:
    """Nome de arquivo ou pasta para uma cidade.

    Args:
        nome: Nome da cidade.

    Returns:
        O nome em minúsculas, sem acentos nem espaços.
    """
    sem_acento = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode("ascii")
    return "".join(ch for ch in sem_acento.lower() if ch.isalnum())
