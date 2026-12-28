"""Utilidades de texto: Unicode, slug, datas, estimativa de tokens e dígitos verificadores."""

from __future__ import annotations

import re
import unicodedata
from datetime import date

# Invisíveis removidos e espaços especiais trocados por espaço comum. Nunca NFKC: estragaria "nº", "1ª", "m²".
_TRADUCAO = {0x200B: None, 0x200C: None, 0x200D: None, 0x2060: None, 0xFEFF: None,
             0x00A0: " ", 0x202F: " ", 0x2007: " "}
HIFEN_SUAVE = "­"


def normalizar_unicode(s: str) -> str:
    return unicodedata.normalize("NFC", s.translate(_TRADUCAO))


def uso_privado(ch: str) -> bool:
    o = ord(ch)
    return 0xE000 <= o <= 0xF8FF or o >= 0xF0000


def slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


MESES = {"janeiro": 1, "fevereiro": 2, "março": 3, "marco": 3, "abril": 4, "maio": 5, "junho": 6, "julho": 7,
         "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12}


def data_iso(dia: int | str, mes: int | str, ano: int | str) -> str | None:
    try:
        m = MESES[mes.lower()] if isinstance(mes, str) and not mes.isdigit() else int(mes)
        return date(int(ano), m, int(dia)).isoformat()
    except (KeyError, ValueError):
        return None


# Estimativa de tokens o200k calibrada num processo real do SEI (erro ~1% no total; ±6% por documento).
_RW = re.compile(r"[^\W\d_]+")
_RD = re.compile(r"\d")
_RS = re.compile(r"[^\w\s]")


def estimar_tokens(s: str) -> int:
    if not s:
        return 0
    return round(1.25 * len(_RW.findall(s)) + 0.96 * len(_RD.findall(s)) + 0.93 * len(_RS.findall(s)))


def formatar_milhar(n: int) -> str:
    return f"{n:,}".replace(",", ".")


# --- dígitos verificadores ---------------------------------------------------

def nup_valido(nup: str) -> bool:
    """NUP federal (Portaria Interministerial 11/2019): 15 dígitos + 2 DV módulo 11."""
    d = [int(c) for c in re.sub(r"\D", "", nup)]
    if len(d) != 17:
        return False
    b = d[:15]
    for _ in range(2):
        s = sum(x * p for x, p in zip(reversed(b), range(2, len(b) + 2)))
        b.append((11 - s % 11) % 10)
    return b[15:] == d[15:]


def cnpj_valido(c: str) -> bool:
    """CNPJ numérico ou alfanumérico (IN RFB 2.229/2024): DV sobre ASCII−48, módulo 11."""
    c = re.sub(r"[./\-\s]", "", c.upper())
    if not re.fullmatch(r"[0-9A-Z]{12}\d{2}", c) or len(set(c)) == 1:
        return False
    v = [ord(x) - 48 for x in c[:12]]
    for _ in range(2):
        s = sum(x * (2 + i % 8) for i, x in enumerate(reversed(v)))
        v.append(0 if s % 11 < 2 else 11 - s % 11)
    return v[12:] == [int(c[12]), int(c[13])]


def cpf_valido(c: str) -> bool:
    d = [int(x) for x in re.sub(r"\D", "", c)]
    if len(d) != 11 or len(set(d)) == 1:
        return False
    for k in (9, 10):
        s = sum(a * b for a, b in zip(d[:k], range(k + 1, 1, -1)))
        if (s * 10) % 11 % 10 != d[k]:
            return False
    return True


def formatar_cnpj(c: str) -> str:
    c = re.sub(r"[./\-\s]", "", c.upper())
    return f"{c[:2]}.{c[2:5]}.{c[5:8]}/{c[8:12]}-{c[12:]}"
