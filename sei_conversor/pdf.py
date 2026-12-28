"""Extração de PDF com PyMuPDF: Markdown leve por página, tabelas e OCR.

Usa diretamente o motor do PyMuPDF (get_text "dict") em vez do pymupdf4llm:
é ~25x mais rápido por página, não traz numpy/onnxruntime para o instalador e
não troca ligaduras por "�" (problema observado em PDFs impressos do SEI).
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from . import sei
from .texto import HIFEN_SUAVE, normalizar_unicode, uso_privado

# Não usamos o pymupdf_layout (ML/onnxruntime) de propósito; silencia a sugestão dele.
getattr(pymupdf, "no_recommend_layout", lambda: None)()

# Ligaduras expandidas (sem TEXT_PRESERVE_LIGATURES) e sem hifenização automática:
# em português a junção "encaminhá-\nlo" -> "encaminhálo" seria errada.
FLAGS = pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP
MARGEM = 0.09  # faixa (fração da altura) onde ficam cabeçalho/rodapé do navegador
MIN_CARACTERES = 25  # abaixo disso a página é considerada sem texto
MIN_DESENHOS_TABELA = 8  # só roda a detecção de tabelas (cara) se houver linhas vetoriais
MAX_DESENHOS_TABELA = 2500  # acima disso costuma ser planta/mapa, não tabela


def pasta_recursos() -> Path:
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / "sei_conversor" / "recursos"
    return Path(__file__).resolve().parent / "recursos"


@dataclass
class ConfigOCR:
    tessdata: str
    idioma: str = "por"
    dpi: int = 300
    dpi_parcial: int = 200  # para trechos com ligaduras ilegíveis

    @classmethod
    def embutido(cls) -> "ConfigOCR | None":
        pasta = pasta_recursos() / "tessdata"
        if not (pasta / "por.traineddata").exists():
            return None
        return cls(_caminho_ascii(pasta))


def _caminho_ascii(pasta: Path) -> str:
    """No Windows o Tesseract não abre caminhos com acento (ex.: C:\\Users\\João).

    Tenta o nome curto 8.3; se não houver, copia os dados para C:\\Users\\Public.
    """
    caminho = str(pasta)
    if sys.platform != "win32" or caminho.isascii():
        return caminho
    try:
        import ctypes

        buf = ctypes.create_unicode_buffer(1024)
        if ctypes.windll.kernel32.GetShortPathNameW(caminho, buf, 1024) and buf.value.isascii():
            return buf.value
    except Exception:
        pass
    try:
        import os
        import shutil

        destino = Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "SEIConversor" / "tessdata"
        if str(destino).isascii():
            destino.mkdir(parents=True, exist_ok=True)
            for arq in pasta.glob("*.traineddata"):
                alvo = destino / arq.name
                if not alvo.exists() or alvo.stat().st_size != arq.stat().st_size:
                    shutil.copyfile(arq, alvo)
            return str(destino)
    except Exception:
        pass
    return caminho


@dataclass
class Bloco:
    md: str
    plano: str
    tipo: str = "texto"  # texto | titulo | tabela
    margem: bool = False  # bloco inteiro na faixa de cabeçalho/rodapé da página
    pagina: int | None = None


@dataclass
class Pagina:
    numero: int  # 1-based
    blocos: list[Bloco] = field(default_factory=list)
    cabecalho: dict | None = None  # {"orgao", "numero", "tipo"} impresso pelo navegador
    digitalizada_sem_texto: bool = False
    ocr: bool = False
    tabelas: int = 0
    erro_ocr: str | None = None
    carimbos: list[dict] = field(default_factory=list)  # carimbos do "PDF do processo" do SEI
    sapiens_doc: str | None = None  # nº do documento da AGU (Sapiens) impresso na margem

    @property
    def plano(self) -> str:
        return "\n".join(b.plano for b in self.blocos)


def _negrito(span: dict) -> bool:
    return bool(span["flags"] & 16) or "bold" in span.get("font", "").lower()


def _linhas_fisicas(linhas: list[dict]) -> list[dict]:
    """Une linhas que estão na mesma linha de base (texto justificado/OCR)."""
    saida: list[dict] = []
    for ln in sorted(linhas, key=lambda l: (round(l["bbox"][3]), l["bbox"][0])):
        if not "".join(s["text"] for s in ln["spans"]).strip():
            continue
        if saida and abs(saida[-1]["bbox"][3] - ln["bbox"][3]) <= 2.5 and ln["bbox"][0] >= saida[-1]["bbox"][2] - 1:
            ult = saida[-1]
            ult["spans"] = ult["spans"] + [{**ln["spans"][0], "text": " " + ln["spans"][0]["text"]}] + ln["spans"][1:]
            ult["bbox"] = (min(ult["bbox"][0], ln["bbox"][0]), min(ult["bbox"][1], ln["bbox"][1]),
                           max(ult["bbox"][2], ln["bbox"][2]), max(ult["bbox"][3], ln["bbox"][3]))
        else:
            saida.append({"bbox": tuple(ln["bbox"]), "spans": list(ln["spans"])})
    return saida


def _spans_md(spans: list[dict]) -> tuple[str, str]:
    """Texto da linha em Markdown (negrito) e em texto plano."""
    grupos: list[list] = []
    for s in spans:
        b = _negrito(s)
        if grupos and grupos[-1][0] == b:
            grupos[-1][1] += s["text"]
        else:
            grupos.append([b, s["text"]])
    grupos = [[b, normalizar_unicode(t)] for b, t in grupos]
    plano = "".join(t for _, t in grupos)
    partes = []
    for b, t in grupos:
        nucleo = t.strip()
        if b and nucleo:
            ini = t[: len(t) - len(t.lstrip())]
            fim = t[len(t.rstrip()):]
            partes.append(f"{ini}**{nucleo}**{fim}")
        else:
            partes.append(t)
    return re.sub(r"[ \t]+", " ", "".join(partes)).strip(), re.sub(r"[ \t]+", " ", plano).strip()


def _bloco(linhas: list[dict], corpo: float) -> Bloco:
    x0 = min(l["bbox"][0] for l in linhas)
    largura = max(l["bbox"][2] for l in linhas) - x0
    md = plano = ""
    for i, ln in enumerate(linhas):
        l_md, l_pl = _spans_md(ln["spans"])
        if i == 0:
            md, plano = l_md, l_pl
            continue
        # Se a linha anterior chegou perto da margem direita, foi quebra automática.
        quebra_auto = largura > 0 and (linhas[i - 1]["bbox"][2] - x0) >= 0.82 * largura
        sep = (" " if quebra_auto else "\n")
        if quebra_auto and len(plano) > 1 and plano.endswith("-") and plano[-2].isalpha():
            sep = ""
        if plano.endswith(HIFEN_SUAVE):  # hifenização marcada pelo próprio PDF
            sep = ""
        md += sep + l_md
        plano += sep + l_pl
    md, plano = md.replace(HIFEN_SUAVE, ""), plano.replace(HIFEN_SUAVE, "")
    tamanhos = [s["size"] for ln in linhas for s in ln["spans"] if s["text"].strip()]
    todos_negrito = all(_negrito(s) for ln in linhas for s in ln["spans"] if s["text"].strip())
    letras = [c for c in plano if c.isalpha()]
    if (
        len(linhas) <= 2 and len(plano) <= 100 and len(letras) >= 3 and todos_negrito
        and (plano == plano.upper() or (tamanhos and max(tamanhos) >= corpo * 1.15))
    ):
        return Bloco(" ".join(plano.split()), plano, tipo="titulo")
    return Bloco(md.replace("** **", " "), plano)


def _tamanho_corpo(blocos: list[dict]) -> float:
    cont = Counter()
    for b in blocos:
        for ln in b.get("lines", ()):
            for s in ln["spans"]:
                cont[round(s["size"], 1)] += len(s["text"].strip())
    return cont.most_common(1)[0][0] if cont else 10.0


def _qtd_caracteres(d: dict) -> int:
    return sum(len(s["text"].strip()) for b in d["blocks"] if b.get("type") == 0 for ln in b["lines"] for s in ln["spans"])


def _tabelas(page: pymupdf.Page, blocos: list[dict]) -> list[tuple[pymupdf.Rect, str]]:
    """Detecta tabelas com bordas e monta o Markdown a partir dos spans já extraídos.

    O Table.to_markdown() do PyMuPDF relê o texto célula a célula (~0,7 s por
    tabela); aqui reaproveitamos o "dict" da página, o que é quase instantâneo.
    """
    try:
        n = len(page.get_cdrawings())
        if n < MIN_DESENHOS_TABELA or n > MAX_DESENHOS_TABELA:
            return []
        achadas = page.find_tables(strategy="lines_strict").tables
    except Exception:
        return []
    if not achadas:
        return []
    spans = [
        (s["bbox"], s["text"])
        for b in blocos if b.get("type") == 0
        for ln in b["lines"] for s in ln["spans"] if s["text"].strip()
    ]
    zonas = []
    for t in achadas:
        linhas = t.rows
        if len(linhas) < 2 or max(len(r.cells) for r in linhas) < 2:
            continue
        tb = pymupdf.Rect(t.bbox)
        dentro = [(bb, tx) for bb, tx in spans if tb.contains(pymupdf.Point((bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2))]
        matriz = []
        for r in linhas:
            linha_md = []
            for c in r.cells:
                if c is None:
                    linha_md.append("")
                    continue
                x0, y0, x1, y1 = c
                partes = [
                    (bb[1], bb[0], tx) for bb, tx in dentro
                    if x0 <= (bb[0] + bb[2]) / 2 <= x1 and y0 <= (bb[1] + bb[3]) / 2 <= y1
                ]
                partes.sort(key=lambda p: (round(p[0]), p[1]))
                texto = " ".join(" ".join(tx.replace("\u00a0", " ").split()) for _, _, tx in partes)
                linha_md.append(texto.replace("|", "\\|"))
            matriz.append(linha_md)
        if not any(any(c for c in l) for l in matriz):
            continue
        ncol = max(len(l) for l in matriz)
        matriz = [l + [""] * (ncol - len(l)) for l in matriz]
        md = ["| " + " | ".join(matriz[0]) + " |", "|" + "---|" * ncol]
        md += ["| " + " | ".join(l) + " |" for l in matriz[1:]]
        zonas.append((tb, "\n".join(md)))
    return zonas


def _separar_por_lacunas(ln: dict) -> list[str]:
    """Texto da linha dividido onde há grandes espaços (colunas do cabeçalho)."""
    partes, atual, x_ant = [], "", None
    for s in ln["spans"]:
        if x_ant is not None and s["bbox"][0] - x_ant > 12:
            partes.append(atual)
            atual = ""
        atual += s["text"]
        x_ant = s["bbox"][2]
    partes.append(atual)
    saida = []
    for p in partes:
        saida += [q.strip() for q in re.split(r"\s{3,}", p.replace("\u00a0", " ")) if q.strip()]
    return saida


def _ilegiveis(d: dict) -> int:
    """Caracteres sem Unicode (U+FFFD) ou de uso privado: ligaduras/fontes quebradas."""
    return sum(1 for b in d["blocks"] if b.get("type") == 0 for ln in b["lines"] for s in ln["spans"]
               for ch in s["text"] if ch == "\ufffd" or uso_privado(ch))


def extrair_pagina(page: pymupdf.Page, *, tabelas: bool = True, ocr: ConfigOCR | None = None) -> Pagina:
    pag = Pagina(numero=page.number + 1)
    d = page.get_text("dict", flags=FLAGS, sort=True)
    ocr_inteira = False
    if ocr is not None and _qtd_caracteres(d) < MIN_CARACTERES and page.get_image_info():
        try:  # página digitalizada: OCR da página inteira
            tp = page.get_textpage_ocr(flags=FLAGS, language=ocr.idioma, dpi=ocr.dpi, full=True, tessdata=ocr.tessdata)
            d = page.get_text("dict", textpage=tp, sort=True)
            pag.ocr = ocr_inteira = True
        except Exception as e:  # OCR é melhor esforço
            pag.erro_ocr = str(e)
    elif ocr is not None and _ilegiveis(d) >= 3:
        try:  # ligaduras sem Unicode (ex.: "ti" da Calibri): OCR só dos trechos ilegíveis
            tp = page.get_textpage_ocr(flags=FLAGS, language=ocr.idioma, dpi=ocr.dpi_parcial, full=False, tessdata=ocr.tessdata)
            d = page.get_text("dict", textpage=tp, sort=True)
            pag.ocr = True
        except Exception as e:
            pag.erro_ocr = str(e)
    if _qtd_caracteres(d) < MIN_CARACTERES and page.get_image_info():
        pag.digitalizada_sem_texto = True

    # Página digitalizada não tem linhas vetoriais; com OCR parcial as bordas continuam no PDF.
    zonas = _tabelas(page, d["blocks"]) if tabelas and not ocr_inteira else []
    pag.tabelas = len(zonas)
    altura = page.rect.height or 1
    corpo = _tamanho_corpo(d["blocks"])
    itens: list[tuple[float, float, Bloco]] = []
    for b in d["blocks"]:
        if b.get("type") != 0:
            continue
        r = pymupdf.Rect(b["bbox"])
        if any(z.contains(r) or (r & z).get_area() > 0.6 * max(r.get_area(), 1) for z, _ in zonas):
            continue
        manter = []
        for ln in b["lines"]:
            # Carimbo do "PDF do processo" (em qualquer lugar da página): vira metadado, sai do texto.
            inteira = normalizar_unicode(" ".join(sp["text"] for sp in ln["spans"]))
            achados, resto = sei.carimbos(" ".join(inteira.split()))
            if achados and not resto:
                pag.carimbos.extend(achados)
                continue
            y0, y1 = ln["bbox"][1], ln["bbox"][3]
            if y1 <= altura * MARGEM or y0 >= altura * (1 - MARGEM):
                artefato, cab = sei.linha_de_margem([normalizar_unicode(x) for x in _separar_por_lacunas(ln)])
                if artefato:
                    if cab and pag.cabecalho is None:
                        pag.cabecalho = cab
                    msap = sei.RE_SAPIENS_URL.search(inteira)
                    if msap and pag.sapiens_doc is None:
                        pag.sapiens_doc = msap["n"]
                    continue
            manter.append(ln)
        manter = _linhas_fisicas(manter)
        if manter:
            bl = _bloco(manter, corpo)
            bl.margem = r.y1 <= altura * 0.12 or r.y0 >= altura * 0.88
            bl.pagina = pag.numero
            itens.append((r.y0, r.x0, bl))
    for z, md in zonas:
        md = normalizar_unicode(md)
        itens.append((z.y0, z.x0, Bloco(md, md.replace("|", " "), tipo="tabela", pagina=pag.numero)))
    itens.sort(key=lambda t: (round(t[0]), t[1]))
    pag.blocos = [b for _, _, b in itens]
    return pag
