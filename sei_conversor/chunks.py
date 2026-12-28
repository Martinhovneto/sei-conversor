"""Trechos para RAG: estruturais (~700 tokens, teto 1.000), sem sobreposição, nunca atravessam documentos.

Cada trecho leva um cabeçalho contextual de 1 linha dentro de "text" (processo, documento, seção, páginas),
de modo que LangChain/LlamaIndex/Chroma façam o embedding com contexto sem configuração.
"""

from __future__ import annotations

import hashlib
import re

from .estrutura import Unidade
from .texto import estimar_tokens

MIN = 200
UNICO = 900
RE_FRASE = re.compile(r"(?<=[.;:!?])\s+(?=[A-ZÀ-Ý0-9\"“(])")


def _dividir_tabela(md: str, alvo: int) -> list[str]:
    linhas = md.splitlines()
    cab, corpo = linhas[:2], linhas[2:]
    pedacos, atual = [], []
    for ln in corpo:
        if atual and estimar_tokens("\n".join(cab + atual + [ln])) > alvo:
            pedacos.append("\n".join(cab + atual))
            atual = []
        atual.append(ln)
    if atual or not pedacos:
        pedacos.append("\n".join(cab + atual))
    return pedacos


def _pecas(md: str, alvo: int) -> list[str]:
    """Frases; o que ainda passar do alvo vira linhas; o que ainda passar vira palavras."""
    saida = []
    for frase in (p for p in RE_FRASE.split(md) if p.strip()):
        if estimar_tokens(frase) <= alvo:
            saida.append(frase)
            continue
        for linha in (l for l in frase.split("\n") if l.strip()):
            saida += [linha] if estimar_tokens(linha) <= alvo else linha.split(" ")
    return saida


def _dividir_texto(md: str, alvo: int) -> list[str]:
    saida, atual = [], ""
    for p in _pecas(md, alvo):
        cand = f"{atual} {p}".strip() if atual else p
        if atual and estimar_tokens(cand) > alvo:
            saida.append(atual)
            atual = p
        else:
            atual = cand
    if atual:
        saida.append(atual)
    return saida


def _agrupar(unidades: list[Unidade], alvo: int, teto: int) -> list[dict]:
    """Lista de grupos {unidades: [...], secao: [..], tabela_parte: (k, n) | None}."""
    grupos: list[dict] = []
    atual: list[Unidade] = []
    caminho: list[str] = []
    pendentes: list[Unidade] = []  # marcadores esperando conteúdo

    tokens: dict[int, int] = {}

    def custo(us):  # a estimativa é aditiva (separadores são espaço): soma por unidade, com cache
        total = 0
        for u in us:
            if u.tipo != "marcador":
                t = tokens.get(id(u))
                if t is None:
                    t = tokens[id(u)] = estimar_tokens(u.md)
                total += t
        return total

    def fechar():
        nonlocal atual
        if any(u.tipo != "marcador" for u in atual):
            grupos.append({"unidades": atual, "secao": list(caminho), "tabela_parte": None})
        atual = []

    for u in unidades:
        if u.tipo == "marcador":
            pendentes.append(u)
            continue
        if u.tipo == "h3":
            fechar()
            caminho = [u.md.lstrip("# ").strip()]
        elif u.tipo == "h4":
            if custo(atual) >= MIN:
                fechar()
            caminho = caminho[:1] + [u.md.lstrip("# ").strip()]
        t = estimar_tokens(u.md)
        if t > teto:  # unidade gigante: divide sozinha
            fechar()
            partes = _dividir_tabela(u.md, alvo) if u.tipo == "tabela" else _dividir_texto(u.md, alvo)
            for k, p in enumerate(partes, 1):
                g = pendentes + [Unidade(u.pi, u.pf, u.tipo, p)]
                pendentes = []
                grupos.append({"unidades": g, "secao": list(caminho),
                               "tabela_parte": (k, len(partes)) if u.tipo == "tabela" else None})
            continue
        acumulado = custo(atual)
        if acumulado > 0 and acumulado + t > teto:
            fechar()
            acumulado = 0
        atual.extend(pendentes)
        pendentes = []
        atual.append(u)
        if acumulado + t >= alvo:
            fechar()
    atual.extend(pendentes)
    fechar()
    # funde trechos pequenos com o vizinho, se couber no alvo
    i = 0
    while i < len(grupos):
        g = grupos[i]
        if g["tabela_parte"] is None and custo(g["unidades"]) < MIN and len(grupos) > 1:
            if i > 0 and grupos[i - 1]["tabela_parte"] is None and \
                    custo(grupos[i - 1]["unidades"] + g["unidades"]) <= alvo:
                grupos[i - 1]["unidades"] += g["unidades"]
                grupos[i - 1]["secao"] = list(dict.fromkeys(grupos[i - 1]["secao"] + g["secao"]))
                grupos.pop(i)
                continue
            if i + 1 < len(grupos) and grupos[i + 1]["tabela_parte"] is None and \
                    custo(g["unidades"] + grupos[i + 1]["unidades"]) <= alvo:
                grupos[i + 1]["unidades"] = g["unidades"] + grupos[i + 1]["unidades"]
                grupos[i + 1]["secao"] = list(dict.fromkeys(g["secao"] + grupos[i + 1]["secao"]))
                grupos.pop(i)
                continue
        i += 1
    return grupos


def _corta(s: str | None, n: int) -> str:
    s = s or ""
    return s if len(s) <= n else s[: n - 1] + "…"


def gerar(res, alvo: int = 700, teto: int = 1000) -> list[dict]:
    """res: Resultado com documentos já renderizados (doc.unidades)."""
    chave = re.sub(r"\D", "", res.processo) if res.processo else f"sha-{(res.fonte_sha256 or '')[:12]}"
    saida: list[dict] = []
    ordem = 0
    for d in res.documentos:
        unidades = d.unidades
        if not unidades:
            continue
        if estimar_tokens(d.texto) <= UNICO:
            grupos = [{"unidades": list(unidades), "secao": [], "tabela_parte": None}]
        else:
            grupos = _agrupar(unidades, alvo, teto)
        doc_id = d.id.split(":", 1)[1] if d.id and ":" in d.id else d.rotulo
        assinantes = "; ".join(f"{a['nome']} ({a['cargo']})" if a.get("cargo") else a["nome"] for a in d.assinaturas)
        ids = [f"{chave}:{doc_id}:c{k:03d}" for k in range(1, len(grupos) + 1)]
        for k, g in enumerate(grupos):
            corpo = "\n\n".join(u.md for u in g["unidades"]).strip()
            paginas = [p for u in g["unidades"] for p in (u.pi, u.pf) if p is not None]
            pi, pf = (min(paginas), max(paginas)) if paginas else (0, 0)
            secao = _corta("; ".join(g["secao"]), 120)
            ident = f"SEI {d.numero_sei}" if d.numero_sei else (d.origem if res.tipo_fonte == "zip" else "")
            nat = "MINUTA/MODELO, não é ato praticado" if d.natureza == "minuta" else d.natureza
            dentro = ", ".join(x for x in (ident, d.data, nat,
                                           f"do processo {d.processo}" if d.processo and d.processo != res.processo else "",
                                           f"parte de SEI {d.parte_de.rsplit(':', 1)[-1]}" if d.parte_de else "") if x)
            partes_cab = [f"Processo {res.processo}" if res.processo else res.fonte,
                          f"{d.rotulo} {_corta(d.titulo or d.tipo or d.origem, 80)}" + (f" ({dentro})" if dentro else "")]
            if secao:
                partes_cab.append(secao)
            if pf:
                partes_cab.append(f"p. {pi}" if pi == pf else f"p. {pi}–{pf}")
            if g["tabela_parte"]:
                partes_cab.append(f"tabela parte {g['tabela_parte'][0]}/{g['tabela_parte'][1]}")
            cabecalho = "[" + " · ".join(partes_cab) + "]"
            text = f"{cabecalho}\n\n{corpo}"
            ordem += 1
            saida.append({
                "id": ids[k],
                "text": text,
                "metadata": {
                    "processo": res.processo or "", "doc": d.rotulo, "sei": d.numero_sei or "",
                    "instancia": d.instancia or "", "tipo": _corta(d.tipo, 256), "titulo": _corta(d.titulo, 200),
                    "data": d.data or "", "natureza": d.natureza, "secao": secao, "pagina_inicio": pi,
                    "pagina_fim": pf, "ordem": ordem, "tokens": estimar_tokens(text),
                    "tabela": any(u.tipo == "tabela" for u in g["unidades"]),
                    "processo_doc": d.processo or "", "assinantes": _corta(assinantes, 256),
                },
                "extra": {
                    "doc_id": d.id, "parte_de": d.parte_de, "anterior": ids[k - 1] if k else None,
                    "proximo": ids[k + 1] if k + 1 < len(ids) else None, "secao_caminho": g["secao"],
                    "ocr": bool(set(range(pi, pf + 1)) & set(d.paginas_com_ocr)) if pf else False,
                    "inicio_corpo": len(cabecalho) + 2,
                    "sha256": hashlib.sha256(corpo.encode("utf-8")).hexdigest()[:16],
                },
            })
    return saida
