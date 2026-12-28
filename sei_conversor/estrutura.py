"""Monta o corpo Markdown de cada documento a partir dos blocos extraídos.

Ordem: compactação de rodapés → deduplicação de margem → títulos (timbre vira texto, cláusulas viram H3/H4)
→ junção de parágrafo entre páginas → marcadores de página → variáveis do SEI não preenchidas.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import sei
from .entidades import RE_VAR_SEI

RE_CLAUSULA = re.compile(r"^(?P<n>\d{1,2})(?:\.(?P<s>\d{1,2}))?\.?\s+(?P<t>\S.{2,94})$")
RE_CLAUSULA_NOMEADA = re.compile(r"^(?:CL[ÁA]USULA\s+\S+|ANEXO\s+[IVXLC\d]+|CAP[ÍI]TULO\s+[IVXLC\d]+)\b.{0,90}$")
RE_NAO_TITULO = re.compile(r"^(?:CNPJ|SIAPE|CREA|CEP|Fone|Tel|E-?mail|SERVI[ÇC]O P[ÚU]BLICO FEDERAL)\b"
                           r"|^(?:À|Ao|Aos|Às|A)\s+[A-Z]", re.I)
RE_CONECTOR_FINAL = re.compile(r"(?:\b(?:DE|DA|DO|DAS|DOS|E|EM|PARA|POR|COM|NO|NA|AO|À)|[–-])$")
FIM_DE_FRASE = tuple('.:;!?)"”»')


@dataclass
class Unidade:
    pi: int | None  # página inicial
    pf: int | None  # página final
    tipo: str  # h3 | h4 | paragrafo | tabela | marcador
    md: str


def _maiusculas(t: str) -> bool:
    letras = [c for c in t if c.isalpha()]
    return len(letras) >= 3 and sum(c.isupper() for c in letras) >= 0.9 * len(letras)


def _so_negrito(md: str) -> bool:
    return md.startswith("**") and md.endswith("**") and md.count("**") == 2


def _marcador(rotulo: str, pagina: int, modo: str) -> str | None:
    if modo == "visivel":
        return f"[{rotulo} p. {pagina}]"
    if modo == "comentario":
        return f"<!-- p. {pagina} -->"
    return None


def renderizar(paginas: list[tuple[int | None, list]], rotulo: str, marcas: str, compactar: bool,
               assinaturas: list[dict] | None = None) -> list[Unidade]:
    """paginas = [(numero_da_pagina ou None, [Bloco, ...]), ...] de UM documento."""
    vistos_margem: set[str] = set()
    num_atual = s_atual = 0
    unidades: list[Unidade] = []
    for numero, blocos in paginas:
        da_pagina: list[Unidade] = []
        margem_desta: set[str] = set()
        for b in blocos:
            md, plano = b.md, b.plano
            if compactar:
                sub = sei.compactar_bloco(plano, assinaturas)
                if sub is not None:
                    if sub:
                        da_pagina.append(Unidade(numero, numero, "paragrafo", sub))
                    continue
            chave = " ".join(plano.split())
            if b.tipo != "tabela" and getattr(b, "margem", False) and chave:
                if chave in vistos_margem and not RE_CLAUSULA.match(chave):
                    continue  # timbre/endereço repetido nas páginas seguintes
                margem_desta.add(chave)
            if b.tipo == "tabela":
                da_pagina.append(Unidade(numero, numero, "tabela", md))
                continue
            linha = " ".join(plano.split())
            uma_linha = "\n" not in plano.strip()
            m = RE_CLAUSULA.match(linha) if uma_linha and len(linha) <= 110 else None
            if m and (_maiusculas(m["t"]) or _so_negrito(md)):
                n, s = int(m["n"]), int(m["s"]) if m["s"] else None
                if s is None and (n == num_atual + 1 or n == 1):
                    num_atual, s_atual = n, 0
                    da_pagina.append(Unidade(numero, numero, "h3", f"### {n}. {m['t'].strip('* ')}"))
                    continue
                if s is not None and n == num_atual and (s == s_atual + 1 or s == 1):
                    s_atual = s
                    da_pagina.append(Unidade(numero, numero, "h4", f"#### {n}.{s} {m['t'].strip('* ')}"))
                    continue
            if uma_linha and RE_CLAUSULA_NOMEADA.match(linha) and (_maiusculas(linha) or _so_negrito(md)):
                da_pagina.append(Unidade(numero, numero, "h3", f"### {linha}"))
                continue
            if b.tipo == "titulo":
                if linha.startswith(sei._PREFIXOS_TIMBRE) or RE_NAO_TITULO.match(linha):
                    da_pagina.append(Unidade(numero, numero, "paragrafo", linha))
                    continue
                ant = da_pagina[-1] if da_pagina else None
                if (ant and ant.tipo == "paragrafo" and ant.md.startswith("**") and _maiusculas(ant.md)
                        and _maiusculas(linha) and RE_CONECTOR_FINAL.search(ant.md.strip("*").strip())):
                    ant.md = f"**{ant.md.strip('*').strip()} {linha}**"  # título partido em duas linhas
                    continue
                da_pagina.append(Unidade(numero, numero, "paragrafo", f"**{linha}**"))
                continue
            # HTML/DOCX convertidos: o documento é H2, então os títulos internos descem para H3/H4.
            md = re.sub(r"^# ", "### ", md, flags=re.M)
            md = re.sub(r"^#{2,6} ", "#### ", md, flags=re.M)
            da_pagina.append(Unidade(numero, numero, "paragrafo", md))
        vistos_margem |= margem_desta
        # parágrafo que continua da página anterior: une com o marcador no meio
        marca = _marcador(rotulo, numero, marcas) if numero is not None else None
        ultimo_texto = next((u for u in reversed(unidades) if u.tipo == "paragrafo"), None)
        if (da_pagina and ultimo_texto is not None and unidades and unidades[-1] is ultimo_texto
                and da_pagina[0].tipo == "paragrafo" and da_pagina[0].md[:1].islower()
                and not ultimo_texto.md.rstrip().endswith(FIM_DE_FRASE)):
            primeiro = da_pagina.pop(0)
            meio = f" {marca} " if marca else " "
            ultimo_texto.md = f"{ultimo_texto.md.rstrip()}{meio}{primeiro.md.lstrip()}"
            ultimo_texto.pf = numero
        elif marca:
            unidades.append(Unidade(numero, numero, "marcador", marca))
        unidades.extend(da_pagina)
    for u in unidades:
        if "@" in u.md:
            u.md = RE_VAR_SEI.sub("[não preenchido]", u.md)
    return unidades


def texto(unidades: list[Unidade]) -> str:
    return "\n\n".join(u.md for u in unidades).strip()
