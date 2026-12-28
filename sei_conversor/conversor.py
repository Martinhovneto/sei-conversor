"""Orquestração: PDF/ZIP -> documentos SEI -> texto para IA, grafo, trechos RAG -> Markdown/JSON/JSONL."""

from __future__ import annotations

import hashlib
import io
import os
import re
import threading
import zipfile
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Callable, Iterator

import pymupdf

from . import NOME, __version__, chunks as mod_chunks, entidades, estrutura, grafo as mod_grafo, sei
from .pdf import Bloco, ConfigOCR, Pagina, extrair_pagina
from .privacidade import mascarar
from .texto import estimar_tokens, normalizar_unicode, nup_valido, slug

EXT_PDF = {".pdf"}
EXT_HTML = {".html", ".htm", ".xhtml"}
EXT_TEXTO = {".txt", ".md", ".csv", ".json", ".xml"}
# Formatos que o MuPDF abre e convertemos para PDF antes de extrair.
EXT_MUPDF = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".gif", ".jfif", ".webp",
             ".xps", ".oxps", ".epub", ".fb2", ".cbz", ".svg"}
EXT_DOCX = {".docx"}
IGNORAR = {".ds_store", "thumbs.db", "desktop.ini"}
LIMITE_ENTRADA = 1024**3  # 1 GiB por arquivo dentro do ZIP
LIMITE_TOTAL_ZIP = 4 * 1024**3
PROFUNDIDADE_ZIP = 3
SCHEMA = "sei-conversor/2"

Progresso = Callable[[str, float | None], None]


class Cancelado(Exception):
    pass


@dataclass
class Opcoes:
    tabelas: bool = True
    ocr: bool = True
    compactar: bool = True  # troca rodapés de assinatura/autenticidade por uma linha
    marcas_pagina: str = "visivel"  # visivel | comentario | nenhuma
    dados_pessoais: str = "mascarar"  # mascarar | remover | manter
    orcamento_partes: int = 150_000  # tokens estimados; 0 = não dividir o .md
    chunk_alvo: int = 700
    chunk_max: int = 1000
    com_data: bool = False
    marcar_paginas: bool | None = None  # obsoleto (v1): False equivale a marcas_pagina="nenhuma"

    def __post_init__(self):
        if self.marcar_paginas is False:
            self.marcas_pagina = "nenhuma"
        self.marcar_paginas = None
        if self.marcas_pagina not in ("visivel", "comentario", "nenhuma"):
            raise ValueError(f"marcas_pagina inválido: {self.marcas_pagina}")
        if self.dados_pessoais not in ("mascarar", "remover", "manter"):
            raise ValueError(f"dados_pessoais inválido: {self.dados_pessoais}")
        if not (self.chunk_max >= self.chunk_alvo >= 200):
            raise ValueError("é preciso chunk_max >= chunk_alvo >= 200")


@dataclass
class Documento:
    ordem: int
    origem: str
    id: str = ""
    rotulo: str = ""
    titulo: str | None = None
    tipo: str | None = None
    natureza: str = "sem_assinatura"
    numero_sei: str | None = None
    sapiens_codigo: str | None = None
    aliases: list[str] = field(default_factory=list)
    instancia: str | None = None
    processo: str | None = None
    nup_valido: bool | None = None
    orgao: str | None = None
    unidade: str | None = None
    destino: dict | None = None
    data: str | None = None
    pagina_inicio: int | None = None
    pagina_fim: int | None = None
    parte_de: str | None = None
    juntado: dict | None = None
    origem_interna: dict | None = None
    assinaturas: list[dict] = field(default_factory=list)
    codigo_verificador: str | None = None
    codigo_crc: str | None = None
    processos_citados: list[str] = field(default_factory=list)
    processos_outros: list[dict] = field(default_factory=list)
    documentos_sei_citados: list[str] = field(default_factory=list)
    cnpjs: list[dict] = field(default_factory=list)
    referencias: list[dict] = field(default_factory=list)
    normas: dict = field(default_factory=dict)
    tokens_estimados: int = 0
    paginas_digitalizadas_sem_texto: list[int] = field(default_factory=list)
    paginas_com_ocr: list[int] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    texto: str = ""
    # internos (não vão para o JSON)
    unidades: list = field(default_factory=list, repr=False)
    evidencias: dict = field(default_factory=dict, repr=False)
    rotulos_citacao: dict = field(default_factory=dict, repr=False)
    anos_normas: dict = field(default_factory=dict, repr=False)
    paginas: list = field(default_factory=list, repr=False)  # [(numero | None, [Bloco])]


CAMPOS_DOC = ["id", "rotulo", "ordem", "origem", "titulo", "tipo", "natureza", "numero_sei", "sapiens_codigo",
              "aliases", "instancia",
              "processo", "nup_valido", "orgao", "unidade", "destino", "data", "pagina_inicio", "pagina_fim",
              "parte_de", "juntado", "origem_interna", "assinaturas", "codigo_verificador", "codigo_crc",
              "processos_citados", "processos_outros", "documentos_sei_citados", "cnpjs", "referencias", "normas",
              "tokens_estimados", "paginas_digitalizadas_sem_texto", "paginas_com_ocr", "avisos", "texto"]


@dataclass
class Resultado:
    fonte: str
    tipo_fonte: str
    fonte_sha256: str | None = None
    processo: str | None = None
    processos: list[str] = field(default_factory=list)
    total_paginas: int = 0
    tokens_estimados: int = 0
    privacidade: dict = field(default_factory=dict)
    conteineres: list[dict] = field(default_factory=list)
    documentos: list[Documento] = field(default_factory=list)
    grafo: dict = field(default_factory=dict)
    avisos: list[str] = field(default_factory=list)
    avisos_detalhados: list[dict] = field(default_factory=list)
    gerado_em: str | None = None
    conversor: dict = field(default_factory=lambda: {"nome": NOME, "versao": __version__})
    opcoes: dict = field(default_factory=dict)
    chunks: list[dict] = field(default_factory=list, repr=False)  # vão para o .chunks.jsonl
    mapa: str = field(default="", repr=False)


class _Contexto:
    def __init__(self, opcoes: Opcoes, progresso: Progresso | None, cancelar: threading.Event | None):
        self.opcoes = opcoes
        self.progresso = progresso or (lambda msg, frac: None)
        self.cancelar = cancelar
        self.ocr = ConfigOCR.embutido() if opcoes.ocr else None
        self.avisos: list[str] = []
        self.detalhados: list[dict] = []
        self.mascarados: Counter = Counter()
        if opcoes.ocr and self.ocr is None:
            self.avisos.append("OCR indisponível: dados de idioma (por.traineddata) não encontrados.")

    def checar(self):
        if self.cancelar is not None and self.cancelar.is_set():
            raise Cancelado()

    def mascarar(self, texto: str) -> str:
        novo, cont = mascarar(texto, self.opcoes.dados_pessoais)
        self.mascarados.update(cont)
        return novo

    def mascarar_blocos(self, blocos: list[Bloco]):
        if self.opcoes.dados_pessoais == "manter":
            return
        for b in blocos:
            b.md = self.mascarar(b.md)
            # o plano é a mesma informação: mascara sem contar de novo
            b.plano = mascarar(b.plano, self.opcoes.dados_pessoais)[0]


# --------------------------------------------------------------------------
# Segmentação de um PDF em documentos
# --------------------------------------------------------------------------

def _carimbos_por_pagina(paginas: list[Pagina]) -> tuple[list[dict | None], list[dict | None]]:
    """C1 (carimbo externo: processo onde a página está juntada) e C2 (interno, se houver)."""
    cont = Counter(nup for p in paginas for nup in {c["nup"] for c in p.carimbos})
    c1: list[dict | None] = [None] * len(paginas)
    c2: list[dict | None] = [None] * len(paginas)
    anterior = None
    for i, p in enumerate(paginas):
        if not p.carimbos:
            anterior = None
            continue
        ordem = sorted(enumerate(p.carimbos), key=lambda t: (-cont[t[1]["nup"]],
                                                             0 if anterior and t[1]["nup"] == anterior["nup"] else 1,
                                                             t[0]))
        c1[i] = ordem[0][1]
        c2[i] = ordem[1][1] if len(ordem) > 1 else None
        anterior = c1[i]
    return c1, c2


def _num(c: dict | None) -> str | None:
    return c["numero"] if c else None


def _eh_capa(p: Pagina) -> bool:
    plano = p.plano
    return (bool(p.carimbos) and not sei.RE_ASSINATURA.search(sei.normalizar(plano)) and p.tabelas == 0
            and len(plano) <= 400 and all(b.tipo == "titulo" for b in p.blocos if not b.margem))


def _segmentar(paginas: list[Pagina], toc: list, c1: list, c2: list) -> list[tuple[int, int, str | None]]:
    """[(inicio, fim_exclusivo, titulo_do_sumario)]."""
    n = len(paginas)
    if n == 0:
        return []
    titulos_toc: dict[int, str] = {}
    for item in toc:
        pno = item[2]
        if 1 <= pno <= n and str(item[1]).strip():
            titulos_toc[pno - 1] = normalizar_unicode(str(item[1]).strip())
    inicios: dict[int, str | None] = {0: None if paginas[0].cabecalho else titulos_toc.get(0)}
    agu_atual = sei.peca_agu(paginas[0].plano)
    for i in range(1, n):
        cab_at = paginas[i].cabecalho["numero"] if paginas[i].cabecalho else None
        cab_an = paginas[i - 1].cabecalho["numero"] if paginas[i - 1].cabecalho else None
        if cab_at or cab_an:  # impressão pelo navegador: o número no cabeçalho manda
            if cab_at != cab_an:
                inicios[i] = None if cab_at else titulos_toc.get(i)
            continue
        if c1[i] or c1[i - 1]:  # "PDF do processo" com carimbos
            if _num(c1[i]) != _num(c1[i - 1]) or _num(c2[i]) != _num(c2[i - 1]):
                inicios[i] = titulos_toc.get(i)
                continue
            if c2[i]:
                continue  # mesmo carimbo interno: mesmo documento
        if i in titulos_toc:
            inicios[i] = titulos_toc[i]
        elif sei.termina_documento(paginas[i - 1].plano, paginas[i].plano):
            inicios[i] = None
        elif paginas[i].sapiens_doc and paginas[i - 1].sapiens_doc and paginas[i].sapiens_doc != paginas[i - 1].sapiens_doc:
            inicios[i] = None
        else:
            agu = sei.peca_agu(paginas[i].plano)
            if agu and agu != agu_atual:
                inicios[i] = None
        if i in inicios:
            agu_atual = sei.peca_agu(paginas[i].plano)
    marcos = sorted(inicios)
    segs = [(ini, marcos[k + 1] if k + 1 < len(marcos) else n, inicios[ini]) for k, ini in enumerate(marcos)]
    # capa (1 página só com títulos) junta-se ao documento seguinte do mesmo carimbo
    saida: list[tuple[int, int, str | None]] = []
    k = 0
    while k < len(segs):
        ini, fim, tt = segs[k]
        if (fim - ini == 1 and k + 1 < len(segs) and c1[ini] and _num(c1[ini]) == _num(c1[segs[k + 1][0]])
                and _eh_capa(paginas[ini])):
            prox = segs[k + 1]
            saida.append((ini, prox[1], tt or prox[2]))
            k += 2
            continue
        saida.append(segs[k])
        k += 1
    return saida


def _resumo_carimbo(cs: list[dict]) -> dict | None:
    cs = [c for c in cs if c]
    if not cs:
        return None
    nup = Counter(c["nup"] for c in cs).most_common(1)[0][0]
    cs = [c for c in cs if c["nup"] == nup]
    pgs = [c["pg"] for c in cs]
    return {"processo": nup, "sei": cs[0]["numero"], "titulo": cs[0]["titulo"], "paginas_no_processo": [min(pgs), max(pgs)]}


def _preencher(doc: Documento, plano: str, cab: dict | None, titulo_toc: str | None, nome_arquivo: str | None,
               c1: dict | None = None, c2: dict | None = None, num_proprio_c2: bool = False):
    meta = sei.metadados(plano)
    cab = cab or {}
    x = c1["sei"] if c1 else None
    numero = cab.get("numero") or meta["codigo_verificador"]
    via_c2 = False
    if not numero and num_proprio_c2 and c2:
        numero, via_c2 = c2["sei"], True
    doc.numero_sei = numero
    doc.codigo_verificador = meta["codigo_verificador"]
    doc.codigo_crc = meta["codigo_crc"]
    # Título: "Tipo nº ..." > carimbo > sumário > tipo do cabeçalho > linha em maiúsculas > nome do arquivo
    if meta["titulo_forte"]:
        doc.titulo = meta["titulo"]
    elif via_c2 or (c2 and numero and numero == c2["sei"]):
        doc.titulo = c2["titulo"]
    elif c1 and numero and (numero == x or x in doc.aliases):
        doc.titulo = c1["titulo"]
    else:
        doc.titulo = titulo_toc or cab.get("tipo") or meta["titulo"]
    if not doc.titulo and nome_arquivo:
        doc.titulo = PurePosixPath(nome_arquivo).stem
    tipo = cab.get("tipo") or meta["tipo"]
    if not tipo and doc.titulo:
        m = re.match(r"(?i)^(Despacho|Of[íi]cio|Memorando|Nota T[ée]cnica|Parecer|Ata|Edital|Termo de Refer[êe]ncia|"
                     r"Informa[çc][ãa]o|Relat[óo]rio|Portaria|Contrato)\b", doc.titulo)
        tipo = m.group(1) if m else None
    doc.tipo = tipo.capitalize() if tipo and tipo.isupper() else tipo
    doc.orgao = cab.get("orgao")
    # Processo: rodapé "Referência" > "NUP:" > carimbo interno > carimbo externo (se o documento é o juntado)
    #           > 1º "Processo nº" com DV válido > carimbo externo
    processo = meta["processo_rodape"] or meta["processo_rotulado"]
    if not processo and c2:
        processo = c2["processo"]
    if not processo and c1 and numero and numero == x:
        processo = c1["processo"]
    processo = processo or meta["processo_citado_valido"] or (c1["processo"] if c1 else None) or meta["processo"]
    doc.processo = processo
    doc.nup_valido = nup_valido(processo) if processo and sei.RE_NUP.fullmatch(processo) else None
    norm = sei.normalizar(plano)
    doc.assinaturas = meta["assinaturas"] + sei.assinaturas_sapiens(norm)
    conf = list(sei.RE_SAPIENS_CONFERENCIA.finditer(norm))
    if conf or sei.RE_SAPIENS_ASSINATURA.search(norm):
        doc.sapiens_codigo = conf[-1]["codigo"] if conf else None
        if not doc.codigo_verificador and not cab.get("numero"):
            doc.numero_sei = None  # peça da AGU: não tem número SEI próprio
    for fonte in (titulo_toc, nome_arquivo):
        if not doc.numero_sei and fonte:
            m = re.search(r"(?<!\d)(\d{6,9})(?!\d)", fonte)
            if m:
                doc.numero_sei = m.group(1)
    doc.processos_citados = meta["processos_citados"]
    doc.processos_outros = meta["processos_outros"]
    doc.documentos_sei_citados = meta["documentos_sei_citados"]
    doc.instancia = sei.instancia_sei(sei.normalizar(plano)) or (slug(cab["orgao"]) if cab.get("orgao") else None)


def _entidades_por_pagina(doc: Documento):
    """Unidade, destino, data, natureza, CNPJ, referências, normas e páginas de cada evidência."""
    plano_total = "\n".join(b.plano for _, bl in doc.paginas for b in bl)
    doc.unidade = entidades.unidade_do_titulo(doc.titulo)
    doc.destino = entidades.destino(plano_total)
    doc.data = entidades.data_do_documento(doc.assinaturas, plano_total)
    doc.natureza = entidades.natureza(doc.titulo, plano_total, doc.assinaturas)
    ev: dict = {}
    cnpjs: dict[str, dict] = {}
    refs: dict[tuple, dict] = {}
    normas: Counter = Counter()
    anos: dict = {}
    invalidos = 0
    proprio = {doc.numero_sei, *doc.aliases}
    for numero, blocos in doc.paginas:
        plano = "\n".join(b.plano for b in blocos)
        norm = sei.normalizar(plano)
        for a in sei.assinaturas(norm):
            ev.setdefault(("assinou", slug(a["nome"])), []).append(numero)
        for m in sei.RE_SEI_REF.finditer(norm):
            ev.setdefault(("cita", m["n"]), []).append(numero)
        for linha in plano.splitlines():
            if linha.lstrip().startswith("|"):
                continue
            for m in sei.RE_SEI_REF_TIPO.finditer(linha):
                ev.setdefault(("cita", m["n"]), []).append(numero)
                doc.rotulos_citacao.setdefault(m["n"], f"{' '.join(m['rot'].split())} (SEI {m['n']})")
        for nup in sei.RE_NUP.findall(norm):
            ev.setdefault(("proc", nup), []).append(numero)
        achados, inv = entidades.cnpjs(plano)
        invalidos += inv
        for c, nome in achados.items():
            item = cnpjs.setdefault(c, {"cnpj": c, "nome": nome, "paginas": []})
            item["nome"] = item["nome"] or nome
            if numero is not None and numero not in item["paginas"]:
                item["paginas"].append(numero)
        for r in entidades.referencias(norm):
            chave = (r["tipo"], r["numero"], r["ano"], r["orgao"])
            item = refs.setdefault(chave, {**r, "paginas": []})
            if numero is not None and numero not in item["paginas"]:
                item["paginas"].append(numero)
        normas.update(entidades.normas(norm))
        for k, c in entidades.anos_normas(norm).items():
            anos.setdefault(k, Counter()).update(c)
    for k in list(ev):
        ev[k] = sorted({p for p in ev[k] if p is not None}) or [doc.pagina_inicio]
    doc.evidencias = ev
    doc.documentos_sei_citados = [n for n in dict.fromkeys(doc.documentos_sei_citados) if n not in proprio]
    doc.cnpjs = list(cnpjs.values())
    # referência sem órgão: se o próprio documento é o instrumento, o órgão é a instância
    for r in refs.values():
        if not r["orgao"] and r["tipo"] != "empenho" and doc.titulo and doc.instancia and \
                re.search(rf"\b0*{r['numero']}\s*/\s*{r['ano']}\b", doc.titulo):
            r["orgao"] = doc.instancia.upper()
    doc.referencias = list(refs.values())
    doc.normas = dict(sorted(normas.items()))
    doc.anos_normas = anos
    if invalidos:
        doc.avisos.append(f"{invalidos} CNPJ(s) com dígito verificador inválido ignorado(s).")


def _documentos_de_pdf(pdf: pymupdf.Document, origem: str, ctx: _Contexto, faixa: tuple[float, float],
                       nome_arquivo: str | None = None) -> tuple[list[Documento], int, list[dict]]:
    total = pdf.page_count
    paginas: list[Pagina] = []
    for i in range(total):
        ctx.checar()
        if i % 5 == 0 or i == total - 1:
            frac = faixa[0] + (faixa[1] - faixa[0]) * (i / max(total, 1))
            ctx.progresso(f"{origem}: página {i + 1}/{total}", frac)
        pag = extrair_pagina(pdf[i], tabelas=ctx.opcoes.tabelas, ocr=ctx.ocr)
        ctx.mascarar_blocos(pag.blocos)
        for c in pag.carimbos:
            c["titulo"] = mascarar(c["titulo"], ctx.opcoes.dados_pessoais)[0]
        paginas.append(pag)
    try:
        toc = [[lv, mascarar(str(t), ctx.opcoes.dados_pessoais)[0], p] for lv, t, p, *_ in pdf.get_toc(simple=True)]
    except Exception:
        toc = []
    c1, c2 = _carimbos_por_pagina(paginas)
    segmentos = _segmentar(paginas, toc, c1, c2)
    if len(segmentos) > 1:
        nome_arquivo = None  # número/título do nome do arquivo só valem para arquivo com um documento
    # grupos de segmentos contíguos com o mesmo carimbo externo X
    grupos: list[list[int]] = []
    for k, (ini, _, _) in enumerate(segmentos):
        x = _num(c1[ini])
        if x and grupos and _num(c1[segmentos[grupos[-1][-1]][0]]) == x:
            grupos[-1].append(k)
        else:
            grupos.append([k])
    docs: list[Documento] = []
    conteineres: list[dict] = []
    for grupo in grupos:
        x = _num(c1[segmentos[grupo[0]][0]])
        cont_id = None
        if x and len(grupo) > 1:
            ini_g, fim_g = segmentos[grupo[0]][0], segmentos[grupo[-1]][1]
            resumo = _resumo_carimbo(c1[ini_g:fim_g])
            cont_id = f"conteiner:{x}"  # trocado pelo id definitivo depois que a instância for conhecida
            conteineres.append({"id": cont_id, "numero_sei": x, "titulo": resumo["titulo"] if resumo else None,
                                "processo": resumo["processo"] if resumo else None,
                                "paginas_no_processo": resumo["paginas_no_processo"] if resumo else None,
                                "pagina_inicio": ini_g + 1, "pagina_fim": fim_g, "documentos": []})
        for k in grupo:
            ini, fim, titulo_toc = segmentos[k]
            trecho = paginas[ini:fim]
            cab = next((p.cabecalho for p in trecho if p.cabecalho), None)
            doc = Documento(ordem=0, origem=origem, pagina_inicio=ini + 1, pagina_fim=fim)
            aviso = "> [Página digitalizada sem texto reconhecível]"
            doc.paginas = [(p.numero, p.blocos + ([Bloco(aviso, "", pagina=p.numero)] if p.digitalizada_sem_texto else []))
                           for p in trecho]
            plano = "\n".join(p.plano for p in trecho)
            c1s, c2s = c1[ini:fim], c2[ini:fim]
            doc.juntado = _resumo_carimbo(c1s)
            doc.origem_interna = _resumo_carimbo(c2s)
            c2_todas = bool(c2s) and all(c2s) and len({c["numero"] for c in c2s}) == 1
            _preencher(doc, plano, cab, titulo_toc, nome_arquivo, doc.juntado, doc.origem_interna, c2_todas)
            if doc.sapiens_codigo is None and any(s.sapiens_doc for s in trecho) and \
                    any(a.get("fonte") == "sapiens" for a in doc.assinaturas):
                doc.sapiens_codigo = next(s.sapiens_doc for s in trecho if s.sapiens_doc)
            if x and len(grupo) == 1:
                if not doc.numero_sei:
                    doc.numero_sei = x
                elif doc.numero_sei != x:
                    doc.aliases = [x]
                if doc.juntado and not sei.metadados(plano)["titulo_forte"] and \
                        (doc.numero_sei == x or x in doc.aliases) and doc.juntado["titulo"]:
                    doc.titulo = doc.juntado["titulo"]
            if cont_id:
                doc.parte_de = cont_id
            for p in trecho:
                if p.digitalizada_sem_texto:
                    doc.paginas_digitalizadas_sem_texto.append(p.numero)
                if p.ocr:
                    doc.paginas_com_ocr.append(p.numero)
                if p.erro_ocr and f"Falha no OCR: {p.erro_ocr}" not in doc.avisos:
                    doc.avisos.append(f"Falha no OCR: {p.erro_ocr}")
            if doc.paginas_com_ocr:
                doc.avisos.append(f"{len(doc.paginas_com_ocr)} página(s) lida(s) por OCR: revise nomes e números.")
            if doc.paginas_digitalizadas_sem_texto:
                doc.avisos.append(f"{len(doc.paginas_digitalizadas_sem_texto)} página(s) digitalizada(s) sem texto extraído.")
            docs.append(doc)
    return docs, total, conteineres


# --------------------------------------------------------------------------
# HTML e texto (conteúdo típico do ZIP exportado pelo SEI)
# --------------------------------------------------------------------------

def _html_para_blocos(dados: bytes) -> list[Bloco]:
    from bs4 import BeautifulSoup
    from markdownify import MarkdownConverter

    soup = BeautifulSoup(dados, "html.parser")
    for tag in soup(["script", "style", "head", "title", "meta", "link", "img", "noscript"]):
        tag.decompose()
    md = MarkdownConverter(heading_style="atx", bullets="-", escape_asterisks=False, escape_underscores=False,
                           escape_misc=False, table_infer_header=True).convert_soup(soup)
    return _texto_para_blocos(md, markdown=True)


def _texto_para_blocos(texto: str, markdown: bool = False) -> list[Bloco]:
    texto = normalizar_unicode(texto).replace("\r\n", "\n").replace("\r", "\n")
    texto = re.sub(r"[ \t]+\n", "\n", texto)
    blocos = []
    for parte in re.split(r"\n\s*\n", texto):
        parte = parte.strip()
        if not parte:
            continue
        plano = re.sub(r"(\*\*|__|^#+\s*|^>\s*)", "", parte, flags=re.M) if markdown else parte
        tipo = "tabela" if parte.startswith("|") else "texto"
        blocos.append(Bloco(parte, plano, tipo=tipo))
    return blocos


def _docx_para_blocos(dados: bytes) -> list[Bloco]:
    """Texto e tabelas de um .docx (o MuPDF não lê Word)."""
    import xml.etree.ElementTree as ET

    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        raiz = ET.fromstring(z.read("word/document.xml"))

    def texto(p) -> str:
        partes = []
        for el in p.iter():
            if el.tag == w + "t":
                partes.append(el.text or "")
            elif el.tag in (w + "tab",):
                partes.append(" ")
            elif el.tag in (w + "br", w + "cr"):
                partes.append("\n")
        return normalizar_unicode("".join(partes)).strip()

    blocos = []
    corpo = raiz.find(w + "body")
    for el in (corpo if corpo is not None else []):
        if el.tag == w + "p":
            t = texto(el)
            if t:
                blocos.append(Bloco(t, t))
        elif el.tag == w + "tbl":
            linhas = []
            for tr in el.iter(w + "tr"):
                cels = [" ".join(texto(p) for p in tc.iter(w + "p")).strip().replace("|", "\\|") for tc in tr.iter(w + "tc")]
                linhas.append(cels)
            if linhas:
                n = max(len(l) for l in linhas)
                linhas = [l + [""] * (n - len(l)) for l in linhas]
                md = ["| " + " | ".join(linhas[0]) + " |", "|" + "---|" * n] + ["| " + " | ".join(l) + " |" for l in linhas[1:]]
                md = "\n".join(md)
                blocos.append(Bloco(md, md.replace("|", " "), tipo="tabela"))
    return blocos


def _decodificar(dados: bytes) -> str:
    for cod in ("utf-8-sig", "cp1252"):
        try:
            return dados.decode(cod)
        except UnicodeDecodeError:
            continue
    return dados.decode("latin-1")


def _documento_de_blocos(blocos: list[Bloco], origem: str, nome: str, ctx: _Contexto) -> Documento:
    ctx.mascarar_blocos(blocos)
    doc = Documento(ordem=0, origem=origem)
    doc.paginas = [(None, blocos)]
    _preencher(doc, "\n".join(b.plano for b in blocos), None, None, nome)
    return doc


# --------------------------------------------------------------------------
# ZIP
# --------------------------------------------------------------------------

def _nome_zip(info: zipfile.ZipInfo) -> str:
    """Corrige nomes com acento gravados sem a flag UTF-8 (comum em ZIPs do Windows/PHP)."""
    nome = info.filename
    if info.flag_bits & 0x800:
        return normalizar_unicode(nome)
    try:
        bruto = nome.encode("cp437")
    except UnicodeEncodeError:
        return normalizar_unicode(nome)
    for cod in ("utf-8", "cp1252"):
        try:
            return normalizar_unicode(bruto.decode(cod))
        except UnicodeDecodeError:
            continue
    return normalizar_unicode(nome)


def _entradas_zip(fonte, prefixo: str, ctx: _Contexto, profundidade: int = 1) -> Iterator[tuple[str, str, bytes]]:
    with zipfile.ZipFile(fonte) as zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if sum(i.file_size for i in infos) > LIMITE_TOTAL_ZIP:
            ctx.avisos.append(f"{prefixo or 'ZIP'}: conteúdo descompactado acima de 4 GiB; processando com limite por arquivo.")
        for info in infos:
            nome = _nome_zip(info)
            base = PurePosixPath(nome).name
            if nome.startswith("__MACOSX/") or base.startswith("._") or base.lower() in IGNORAR:
                continue
            origem = f"{prefixo}{nome}"
            if info.flag_bits & 0x1:
                ctx.avisos.append(f"{origem}: arquivo protegido por senha, ignorado.")
                continue
            if info.file_size > LIMITE_ENTRADA:
                ctx.avisos.append(f"{origem}: maior que 1 GiB, ignorado.")
                continue
            dados = zf.read(info)
            if base.lower().endswith(".zip"):
                if profundidade >= PROFUNDIDADE_ZIP:
                    ctx.avisos.append(f"{origem}: ZIP aninhado demais, ignorado.")
                    continue
                try:
                    yield from _entradas_zip(io.BytesIO(dados), f"{origem}::", ctx, profundidade + 1)
                except zipfile.BadZipFile:
                    ctx.avisos.append(f"{origem}: ZIP inválido, ignorado.")
                continue
            yield origem, base, dados


def _documentos_de_bytes(origem: str, nome: str, dados: bytes, ctx: _Contexto,
                         faixa: tuple[float, float]) -> tuple[list[Documento], int, list[dict]]:
    ext = PurePosixPath(nome).suffix.lower()
    if ext in EXT_PDF or dados[:5] == b"%PDF-":
        with pymupdf.open(stream=dados, filetype="pdf") as pdf:
            if pdf.needs_pass:
                raise ValueError("PDF protegido por senha")
            return _documentos_de_pdf(pdf, origem, ctx, faixa, nome)
    if ext in EXT_HTML:
        return [_documento_de_blocos(_html_para_blocos(dados), origem, nome, ctx)], 0, []
    if ext in EXT_TEXTO:
        return [_documento_de_blocos(_texto_para_blocos(_decodificar(dados)), origem, nome, ctx)], 0, []
    if ext in EXT_DOCX:
        return [_documento_de_blocos(_docx_para_blocos(dados), origem, nome, ctx)], 0, []
    if ext in EXT_MUPDF:
        with pymupdf.open(stream=dados, filetype=ext.lstrip(".")) as outro:
            pdf_bytes = outro.convert_to_pdf()
        with pymupdf.open(stream=pdf_bytes, filetype="pdf") as pdf:
            return _documentos_de_pdf(pdf, origem, ctx, faixa, nome)
    raise ValueError(f"formato não suportado ({ext or 'sem extensão'})")


# --------------------------------------------------------------------------
# Pós-processamento: instâncias, ids, rótulos, texto, entidades, trechos e grafo
# --------------------------------------------------------------------------

def _sha256(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def _gerado_em(opcoes: Opcoes) -> str | None:
    epoca = os.environ.get("SOURCE_DATE_EPOCH")
    if epoca and epoca.strip().isdigit():
        return datetime.fromtimestamp(int(epoca), timezone.utc).isoformat(timespec="seconds")
    if opcoes.com_data:
        return datetime.now().astimezone().isoformat(timespec="seconds")
    return None


def _finalizar(res: Resultado, docs: list[Documento], conteineres: list[dict], ctx: _Contexto):
    op = ctx.opcoes
    largura = 3 if len(docs) > 99 else 2
    for i, d in enumerate(docs, 1):
        d.ordem = i
        d.rotulo = f"D{i:0{largura}d}"
    res.processo = sei.processo_principal([d.processo for d in docs])
    # instância: da autenticidade/cabeçalho; senão a mais frequente do mesmo processo; senão a do principal
    por_nup: dict[str, Counter] = {}
    for d in docs:
        if d.instancia and d.processo:
            por_nup.setdefault(d.processo, Counter())[d.instancia] += 1
    padrao = next((d.instancia for d in docs if d.instancia), None) or "sei"
    for d in docs:
        if not d.instancia:
            cands = por_nup.get(d.processo) or (por_nup.get(d.juntado["processo"]) if d.juntado else None)
            d.instancia = cands.most_common(1)[0][0] if cands else padrao
    # ids estáveis: doc:{instância}:{nº SEI}
    vistos: Counter = Counter()
    mapa_cont: dict[str, str] = {}
    for c in conteineres:
        membros = [d for d in docs if d.parte_de == c["id"]]
        inst = membros[0].instancia if membros else padrao
        novo = f"doc:{inst}:{c['numero_sei']}"
        mapa_cont[c["id"]] = novo
        c["id"] = novo
        c["documentos"] = [d.rotulo for d in membros]
    for d in docs:
        if d.parte_de:
            d.parte_de = mapa_cont.get(d.parte_de, d.parte_de)
        if d.numero_sei:
            base = f"doc:{d.instancia}:{d.numero_sei}"
        elif d.sapiens_codigo:
            base = f"doc:sapiens:{d.sapiens_codigo}"
        elif d.parte_de:
            pos = [x for x in docs if x.parte_de == d.parte_de].index(d) + 1
            base = f"{d.parte_de}.p{pos}"
        else:
            corpo = "\n".join(b.plano for _, bl in d.paginas for b in bl)
            base = f"doc:anon:{hashlib.sha256(normalizar_unicode(corpo).encode()).hexdigest()[:12]}"
        vistos[base] += 1
        d.id = base if vistos[base] == 1 else f"{base}~{vistos[base]}"
    conhecidos = {n for d in docs for n in [d.numero_sei, *d.aliases] if n} | {c["numero_sei"] for c in conteineres}
    for d in docs:
        _entidades_por_pagina(d)
        # (1234567) solto só vale se o número é de um documento deste arquivo
        for _, bl in d.paginas:
            for b in bl:
                for linha in b.plano.splitlines():
                    if linha.lstrip().startswith("|"):
                        continue
                    for m in re.finditer(r"\((\d{7,8})\)", linha):
                        n = m.group(1)
                        if n in conhecidos and n not in (d.numero_sei, *d.aliases) and n not in d.documentos_sei_citados:
                            d.documentos_sei_citados.append(n)
        d.unidades = estrutura.renderizar(d.paginas, d.rotulo, op.marcas_pagina, op.compactar, d.assinaturas)
        d.texto = estrutura.texto(d.unidades)
        d.tokens_estimados = estimar_tokens(d.texto)
        if not d.texto:
            d.avisos.append("Documento sem texto.")
        if d.nup_valido is False:
            ctx.detalhados.append({"codigo": "nup_dv_invalido", "mensagem": f"Processo {d.processo} com dígito "
                                   f"verificador inválido.", "doc": d.rotulo})
        if d.paginas_com_ocr:
            ctx.detalhados.append({"codigo": "ocr_paginas", "mensagem": f"Páginas lidas por OCR: {d.paginas_com_ocr}.",
                                   "doc": d.rotulo})
        if d.paginas_digitalizadas_sem_texto:
            ctx.detalhados.append({"codigo": "digitalizada_sem_texto", "mensagem": "Páginas digitalizadas sem texto: "
                                   f"{d.paginas_digitalizadas_sem_texto}.", "doc": d.rotulo})
    # referência sem órgão ("Pregão 473/2021") funde-se com a única de mesmo tipo/nº/ano que tem órgão conhecido
    orgaos: dict[tuple, set] = {}
    for d in docs:
        for r in d.referencias:
            if r["orgao"] and r["tipo"] != "empenho":
                orgaos.setdefault((r["tipo"], r["numero"], r["ano"]), set()).add(r["orgao"])
    for d in docs:
        for r in d.referencias:
            cands = orgaos.get((r["tipo"], r["numero"], r["ano"]))
            if not r["orgao"] and cands and len(cands) == 1:
                r["orgao"] = next(iter(cands))
        unicas: dict[tuple, dict] = {}
        for r in d.referencias:
            u = unicas.setdefault((r["tipo"], r["numero"], r["ano"], r["orgao"]), {**r, "paginas": []})
            u["paginas"] = sorted(set(u["paginas"]) | set(r["paginas"]))
        d.referencias = list(unicas.values())
    res.documentos = docs
    res.conteineres = conteineres
    procs = [d.processo for d in docs if d.processo] + [d.juntado["processo"] for d in docs if d.juntado]
    procs += [c["processo"] for c in conteineres if c.get("processo")]
    res.processos = list(dict.fromkeys(procs))
    res.chunks = mod_chunks.gerar(res, op.chunk_alvo, op.chunk_max)
    res.grafo = mod_grafo.montar(res, res.chunks)
    res.mapa = mod_grafo.mapa(res, res.grafo)
    if ctx.mascarados.get("cpf_dv_invalido"):
        ctx.detalhados.append({"codigo": "cpf_dv_invalido", "mensagem": f"{ctx.mascarados['cpf_dv_invalido']} "
                               "número(s) no formato de CPF com dígito inválido (mascarados mesmo assim).", "doc": None})
    if op.dados_pessoais == "manter":
        ctx.detalhados.append({"codigo": "dados_pessoais_mantidos", "mensagem": "Dados pessoais mantidos por "
                               "escolha explícita (modo manter).", "doc": None})
    res.privacidade = {"modo": op.dados_pessoais, "mascarados": {k: ctx.mascarados.get(k, 0) for k in
                       ("cpf", "cpf_dv_invalido", "celular", "email_pessoal", "rg", "siape", "chave_acesso")}}
    res.avisos = ctx.avisos
    res.avisos_detalhados = ctx.detalhados


# --------------------------------------------------------------------------
# API pública
# --------------------------------------------------------------------------

def converter(caminho: str | Path, opcoes: Opcoes | None = None, progresso: Progresso | None = None,
              cancelar: threading.Event | None = None) -> Resultado:
    caminho = Path(caminho)
    opcoes = opcoes or Opcoes()
    ctx = _Contexto(opcoes, progresso, cancelar)
    ext = caminho.suffix.lower()
    op = asdict(opcoes)
    op.pop("marcar_paginas", None)
    res = Resultado(fonte=normalizar_unicode(caminho.name), tipo_fonte=ext.lstrip(".") or "desconhecido", opcoes=op,
                    fonte_sha256=_sha256(caminho), gerado_em=_gerado_em(opcoes))
    docs: list[Documento] = []
    conteineres: list[dict] = []

    conhecidas = EXT_PDF | EXT_HTML | EXT_TEXTO | EXT_MUPDF | EXT_DOCX
    if ext == ".zip" or (ext not in conhecidas and zipfile.is_zipfile(caminho)):
        res.tipo_fonte = "zip"
        entradas = list(_entradas_zip(caminho, "", ctx))
        for k, (origem, nome, dados) in enumerate(entradas):
            ctx.checar()
            faixa = (k / len(entradas), (k + 1) / len(entradas))
            ctx.progresso(f"{origem}", faixa[0])
            try:
                novos, paginas, conts = _documentos_de_bytes(origem, nome, dados, ctx, faixa)
            except Cancelado:
                raise
            except Exception as e:
                ctx.avisos.append(f"{origem}: não convertido ({e}).")
                continue
            docs.extend(novos)
            conteineres.extend(conts)
            res.total_paginas += paginas
    elif ext in EXT_PDF:  # abre pelo caminho: não carrega o PDF inteiro na memória
        with pymupdf.open(caminho) as pdf:
            if pdf.needs_pass:
                raise ValueError("PDF protegido por senha")
            docs, res.total_paginas, conteineres = _documentos_de_pdf(pdf, res.fonte, ctx, (0, 1), res.fonte)
    else:
        docs, res.total_paginas, conteineres = _documentos_de_bytes(res.fonte, res.fonte, caminho.read_bytes(), ctx, (0, 1))

    _finalizar(res, docs, conteineres, ctx)
    ctx.progresso(f"{caminho.name}: {len(docs)} documento(s)", 1.0)
    return res


# Saídas (mantidas aqui por compatibilidade com a v1)
from .saidas import nomes_base, para_json, para_markdown, salvar  # noqa: E402,F401
