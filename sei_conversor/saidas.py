"""Arquivos de saída: .md (para o chat), partes, .json (programas, com o grafo) e .chunks.jsonl (RAG)."""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

from .texto import estimar_tokens, formatar_milhar

SCHEMA_MD = "sei-conversor/md@2"
FORMATOS = ("md", "json", "chunks")
ATALHOS = {"ambos": ("md", "json"), "ia": ("md", "json", "chunks"), "tudo": FORMATOS}


def _y(v) -> str:
    return json.dumps(v, ensure_ascii=False)  # YAML aceita strings JSON


def _celula(txt: str | None) -> str:
    return (txt or "").replace("|", "/").replace("\n", " ").strip()


def _faixa_paginas(d) -> str:
    if not d.pagina_inicio:
        return ""
    return str(d.pagina_inicio) if d.pagina_inicio == d.pagina_fim else f"{d.pagina_inicio}–{d.pagina_fim}"


def _assinantes(d, n: int = 3) -> str:
    nomes = list(dict.fromkeys(a["nome"] for a in d.assinaturas))
    return ", ".join(nomes[:n]) + (f" +{len(nomes) - n}" if len(nomes) > n else "")


def _unidade(d) -> str:
    if not (d.unidade or d.destino):
        return ""
    u = d.unidade or "?"
    if d.destino:
        u += f" → {d.destino['unidade']}" + (" (de ordem)" if d.destino.get("de_ordem") else "")
    return u


def _resumo_dados_pessoais(res) -> str:
    if res.privacidade.get("modo") == "manter":
        return "mantidos (modo manter)"
    m = {k: v for k, v in res.privacidade.get("mascarados", {}).items() if v}
    rotulo = "removidos" if res.privacidade.get("modo") == "remover" else "mascarados"
    return f"{rotulo}: " + (", ".join(f"{k} {v}" for k, v in m.items()) if m else "nenhum encontrado")


def _para_ia(res) -> str:
    n = len(res.documentos)
    alvo = f"do processo SEI {res.processo}" if res.processo else "deste arquivo"
    txt = (f"> **Para IA:** este arquivo reúne {n} documento(s) {alvo}, convertidos por regras fixas, sem IA. "
           "Cada documento está entre `<documento id=\"Dnn\">` e `</documento>`; `[Dnn p. N]` marca o início da página N "
           "do PDF original dentro do documento Dnn. Leia o Índice e o Mapa antes do texto, mas confirme no texto: o Mapa "
           "foi extraído automaticamente e pode estar incompleto (pessoas = só signatários; empresas = só CNPJ válido). "
           "Documentos com natureza=\"minuta\" são modelos, não atos praticados. Responda só com base nestes documentos "
           "e cite como [Dnn p. N].")
    if res.privacidade.get("modo") != "manter":
        txt += " CPF, celulares e e-mails pessoais foram mascarados."
    return txt + " Escreva sua pergunta depois deste arquivo."


def _indice(docs, com_parte: dict | None = None) -> list[str]:
    cab = "| D | Documento | SEI | Data | Págs | Unidade | Assinantes | ≈Tokens |"
    sep = "|---|---|---|---|---|---|---|---|"
    if com_parte:
        cab, sep = cab + " Parte |", sep + "---|"
    linhas = ["## Índice", "", cab, sep]
    for d in docs:
        titulo = d.titulo or d.tipo or d.origem
        if d.parte_de:
            titulo += f" ↳ em SEI {d.parte_de.rsplit(':', 1)[-1]}"
        celulas = [d.rotulo, _celula(titulo), d.numero_sei or (f"Sapiens {d.sapiens_codigo}" if d.sapiens_codigo else ""), d.data or "", _faixa_paginas(d), _celula(_unidade(d)),
                   _celula(_assinantes(d)), formatar_milhar(d.tokens_estimados)]
        if com_parte:
            celulas.append(str(com_parte.get(d.rotulo, "")))
        linhas.append("| " + " | ".join(celulas) + " |")
    return linhas + [""]


def _documento_md(res, d) -> str:
    attrs = [("id", d.rotulo), ("sei", d.numero_sei), ("tipo", d.tipo), ("data", d.data),
             ("paginas", f"{d.pagina_inicio}-{d.pagina_fim}" if d.pagina_inicio else None),
             ("processo", d.processo), ("natureza", d.natureza)]
    abre = "<documento " + " ".join(f'{k}="{html.escape(str(v), quote=True)}"' for k, v in attrs if v) + ">"
    cab = f"## {d.rotulo} · {d.titulo or d.tipo or d.origem}" + (
        f" (SEI {d.numero_sei})" if d.numero_sei else f" (AGU Sapiens {d.sapiens_codigo})" if d.sapiens_codigo else "")
    meta1 = []
    if d.tipo and d.tipo != d.titulo:
        meta1.append(f"Tipo: {d.tipo}")
    if _unidade(d):
        meta1.append(f"Unidade: {_unidade(d)}")
    if d.pagina_inicio:
        meta1.append(f"Páginas: {_faixa_paginas(d)}")
    if d.processo and d.processo != res.processo:
        meta1.append(f"Processo: {d.processo}")
    if d.juntado and d.juntado.get("processo") and d.juntado["processo"] != d.processo:
        pg = d.juntado.get("paginas_no_processo") or [None, None]
        meta1.append(f"Juntado em: {d.juntado['processo']} como SEI {d.juntado['sei']} \"{d.juntado['titulo']}\""
                     f" (pág. {pg[0]}–{pg[1]})")
    if res.tipo_fonte == "zip":
        meta1.append(f"Origem: {d.origem}")
    if d.codigo_crc:
        meta1.append(f"CRC: {d.codigo_crc}")
    linhas = [abre, "", cab, ""]
    if meta1:
        linhas.append(" · ".join(meta1))
    if d.assinaturas:
        linhas.append("Assinaturas: " + "; ".join(
            f"{a['nome']}" + (f" ({a['cargo']})" if a.get("cargo") else "") +
            (f", {a['data']} {a['hora']}" if a.get("data") else "") for a in d.assinaturas))
    if meta1 or d.assinaturas:
        linhas.append("")
    for a in d.avisos:
        linhas.append(f"> **Aviso:** {a}")
    if d.natureza == "minuta":
        linhas.append("> **Atenção:** minuta/modelo — o conteúdo não é ato praticado.")
    if d.avisos or d.natureza == "minuta":
        linhas.append("")
    corpo = (d.texto or "_(sem texto)_").replace("</documento", "<\\/documento")
    linhas += [corpo, "", "</documento>", ""]
    return "\n".join(linhas)


def _comum(res, tokens: int, extra_front: list[str] | None = None, indice_partes: dict | None = None) -> str:
    front = ["---", f"schema: {_y(SCHEMA_MD)}", f"fonte: {_y(res.fonte)}", f"fonte_sha256: {_y(res.fonte_sha256)}",
             f"processo: {_y(res.processo)}", f"documentos: {len(res.documentos)}", f"paginas: {res.total_paginas}",
             f"tokens_estimados: {tokens}", f"dados_pessoais: {_y(_resumo_dados_pessoais(res))}"]
    if res.gerado_em:
        front.append(f"gerado_em: {_y(res.gerado_em)}")
    front.append(f"conversor: {_y(res.conversor['nome'] + ' ' + res.conversor['versao'])}")
    front += (extra_front or []) + ["---", ""]
    corpo = [f"# Processo SEI {res.processo}" if res.processo else f"# {res.fonte}", "", _para_ia(res), ""]
    if res.avisos:
        corpo += ["> **Avisos da conversão:**"] + [f"> - {a}" for a in res.avisos] + [""]
    corpo += _indice(res.documentos, indice_partes)
    if res.mapa:
        corpo += [res.mapa]
    return "\n".join(front + corpo)


def para_markdown(res) -> str:
    docs = "\n".join(_documento_md(res, d) for d in res.documentos)
    rascunho = _comum(res, 0) + "\n" + docs
    tokens = estimar_tokens(rascunho.split("---\n", 2)[-1])
    return (_comum(res, tokens) + "\n" + docs).rstrip() + "\n"


def partes(res, orcamento: int) -> tuple[list[str], list[dict]]:
    """Divide o .md em volumes que cabem no orçamento de tokens, sem partir documentos."""
    if orcamento <= 0:
        return [], []
    completo = para_markdown(res)
    if estimar_tokens(completo) <= orcamento:
        return [], []
    blocos = [(d, _documento_md(res, d)) for d in res.documentos]
    comum = estimar_tokens(_comum(res, 0, ["parte: \"0/0\"", "documentos_nesta_parte: \"D00–D00\""],
                                  {d.rotulo: 0 for d in res.documentos}))
    capacidade = orcamento - comum
    avisos = []
    if capacidade < 0.2 * orcamento:
        return [], [{"codigo": "orcamento_insuficiente", "mensagem": "Índice e Mapa ocupam quase todo o orçamento; "
                     "o .md não foi dividido.", "doc": None}]
    grupos: list[list] = []
    atual, usado = [], 0
    for d, txt in blocos:
        t = estimar_tokens(txt)
        if t > capacidade:
            avisos.append({"codigo": "documento_maior_que_orcamento", "mensagem": f"{d.rotulo} tem ≈{formatar_milhar(t)} "
                           "tokens e ficou sozinho numa parte.", "doc": d.rotulo})
        if atual and usado + t > capacidade:
            grupos.append(atual)
            atual, usado = [], 0
        atual.append((d, txt))
        usado += t
    if atual:
        grupos.append(atual)
    n = len(grupos)
    mapa_partes = {d.rotulo: k for k, g in enumerate(grupos, 1) for d, _ in g}
    saida = []
    for k, g in enumerate(grupos, 1):
        corpo = "\n".join(txt for _, txt in g)
        faixa = g[0][0].rotulo if len(g) == 1 else f"{g[0][0].rotulo}–{g[-1][0].rotulo}"
        extra = [f"parte: {_y(f'{k}/{n}')}", f"documentos_nesta_parte: {_y(faixa)}"]
        rasc = _comum(res, 0, extra, mapa_partes) + "\n" + corpo
        tokens = estimar_tokens(rasc.split("---\n", 2)[-1])
        saida.append((_comum(res, tokens, extra, mapa_partes) + "\n" + corpo).rstrip() + "\n")
    return saida, avisos


def _dict_documento(d) -> dict:
    return {k: getattr(d, k) for k in (
        "id", "rotulo", "ordem", "origem", "titulo", "tipo", "natureza", "numero_sei", "sapiens_codigo", "aliases",
        "instancia",
        "processo", "nup_valido", "orgao", "unidade", "destino", "data", "pagina_inicio", "pagina_fim", "parte_de",
        "juntado", "origem_interna", "assinaturas", "codigo_verificador", "codigo_crc", "processos_citados",
        "processos_outros", "documentos_sei_citados", "cnpjs", "referencias", "normas", "tokens_estimados",
        "paginas_digitalizadas_sem_texto", "paginas_com_ocr", "avisos", "texto")}


def _dict_resultado(res) -> dict:
    d = {"schema": "sei-conversor/2", "fonte": res.fonte, "fonte_sha256": res.fonte_sha256, "tipo_fonte": res.tipo_fonte,
         "processo": res.processo, "processos": res.processos, "total_paginas": res.total_paginas,
         "tokens_estimados": res.tokens_estimados, "privacidade": res.privacidade, "conteineres": res.conteineres,
         "documentos": [_dict_documento(x) for x in res.documentos], "grafo": res.grafo, "avisos": res.avisos,
         "avisos_detalhados": res.avisos_detalhados}
    if res.gerado_em:
        d["gerado_em"] = res.gerado_em
    d["conversor"] = res.conversor
    d["opcoes"] = res.opcoes
    return d


def para_json(res) -> str:
    return json.dumps(_dict_resultado(res), ensure_ascii=False, indent=2)


def para_chunks(res) -> str:
    return "".join(json.dumps(c, ensure_ascii=False, separators=(",", ":")) + "\n" for c in res.chunks)


def nomes_base(arquivos: list[Path], pasta_fixa: Path | None = None) -> dict[Path, str]:
    """Nome-base de saída de cada arquivo; acrescenta "_pdf"/"_zip" se dois gerariam o mesmo arquivo."""
    chaves = {a: ((pasta_fixa or a.parent).resolve(), a.stem.lower()) for a in arquivos}
    contagem: dict = {}
    for c in chaves.values():
        contagem[c] = contagem.get(c, 0) + 1
    return {a: a.stem + (f"_{a.suffix.lstrip('.').lower()}" if contagem[chaves[a]] > 1 else "") for a in arquivos}


def interpretar_formatos(valor: str | tuple | list) -> tuple[str, ...]:
    itens = [valor] if isinstance(valor, str) else list(valor)
    saida: list[str] = []
    for item in itens:
        for f in str(item).split(","):
            f = f.strip().lower()
            if not f:
                continue
            if f in ATALHOS:
                saida += ATALHOS[f]
            elif f in FORMATOS:
                saida.append(f)
            else:
                raise ValueError(f"formato desconhecido: {f} (use {', '.join(FORMATOS + tuple(ATALHOS))})")
    return tuple(dict.fromkeys(saida))


def salvar(res, pasta: str | Path, formatos=("md", "json", "chunks"), nome_base: str | None = None,
           orcamento_partes: int | None = None) -> list[Path]:
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    base = nome_base or Path(res.fonte).stem
    formatos = interpretar_formatos(formatos)
    orcamento = res.opcoes.get("orcamento_partes", 150_000) if orcamento_partes is None else orcamento_partes
    saidas = []
    if "md" in formatos:
        md = para_markdown(res)
        res.tokens_estimados = estimar_tokens(md)
        p = pasta / f"{base}.md"
        p.write_text(md, encoding="utf-8")
        saidas.append(p)
        padrao = re.compile(rf"^{re.escape(base)}\.parte\d+de\d+\.md$")
        for velho in pasta.iterdir():
            if padrao.match(velho.name):
                velho.unlink()
        volumes, avisos = partes(res, orcamento)
        for a in avisos:
            if a not in res.avisos_detalhados:
                res.avisos_detalhados.append(a)
        for k, txt in enumerate(volumes, 1):
            p = pasta / f"{base}.parte{k}de{len(volumes)}.md"
            p.write_text(txt, encoding="utf-8")
            saidas.append(p)
    if "json" in formatos:
        if not res.tokens_estimados:
            res.tokens_estimados = estimar_tokens(para_markdown(res))
        p = pasta / f"{base}.json"
        p.write_text(para_json(res), encoding="utf-8")
        saidas.append(p)
    if "chunks" in formatos:
        p = pasta / f"{base}.chunks.jsonl"
        p.write_text(para_chunks(res), encoding="utf-8")
        saidas.append(p)
    return saidas
