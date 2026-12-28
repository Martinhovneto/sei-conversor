"""Entidades extraídas por regras fixas (sem IA): unidade, destino, data, natureza, CNPJ, referências e normas.

Só entra o que tem padrão verificável (estrutura do SEI ou dígito verificador). Ver "graph.cobertura" no JSON.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import date

from .texto import cnpj_valido, data_iso, formatar_cnpj

RE_UNIDADE_TITULO = re.compile(
    r"(?i:n[º°o.]*)\s*\d+\s*/\s*\d{4}\s*/\s*(?P<u>[A-Z][A-Z0-9-]{1,15}(?:\s*/\s*[A-Z][A-Z0-9-]{1,15}){0,5})")
RE_DESPACHO_TITULO = re.compile(r"^Despacho\s+(?P<u>[A-Z][A-Z0-9-]{1,15}(?:/[A-Z0-9-]{1,15}){0,4})(?:\s+\d{6,9})?$")
RE_DESTINO = re.compile(r"^(?:À|Ao|Aos|Às|A)\s+(?P<u>[A-Z][A-Z0-9\-]{1,15}(?:/[A-Z0-9\-]{2,15}){0,4})\s*"
                        r"(?P<ord>\(de ordem\))?\s*[,.:]?\s*$", re.M)
DESTINO_EXCLUIR = {"CONTRATADA", "CONTRATANTE", "LICITANTE", "ADMINISTRAÇÃO", "ADMINISTRACAO", "SUA", "VOSSA"}
RE_LOCAL_DATA = re.compile(
    r"^(?P<local>[A-ZÀ-Ý][\wÀ-ÿ .'()\-]{1,40}),\s*(?P<d>\d{1,2})º?\s+de\s+(?P<m>janeiro|fevereiro|mar[çc]o|abril|maio|"
    r"junho|julho|agosto|setembro|outubro|novembro|dezembro)\s+de\s+(?P<a>\d{4})\.?$", re.I | re.M)
RE_PLACEHOLDER = re.compile(r"_{4,}|\.{6,}|\b20xx\b|@[a-z_]{3,40}@")
RE_VAR_SEI = re.compile(r"@[a-z_]{3,40}@")

RE_CNPJ = re.compile(r"(?<![0-9A-Z])[0-9A-Z]{2}\.[0-9A-Z]{3}\.[0-9A-Z]{3}/[0-9A-Z]{4}-\d{2}(?![0-9A-Z])")
RE_CNPJ_ROTULO = re.compile(r"\bCNPJ(?:/MF)?\s*(?:n[º°o]\.?\s*)?:?\s*(?P<c>[0-9A-Z]{14})(?![0-9A-Z])")
RE_RAZAO_SOCIAL = re.compile(r"(?P<nome>[A-ZÀ-Ý0-9&.,'\- ]{4,80}?\s(?:LTDA|S/?A|S\.A\.|EIRELI|EPP|ME|MEI|SLU))"
                             r"\.?[^\n]{0,60}?CNPJ")

_NUM = r"(?:n[º°o]\.?|n\.\s?º|n\.)"
RE_LICITACAO = re.compile(
    r"\b(?P<t>Preg[ãa]o(?:\s+Eletr[ôo]nico)?|Concorr[êe]ncia(?:\s+Eletr[ôo]nica)?|Dispensa(?:\s+Eletr[ôo]nica)?|"
    r"Inexigibilidade)\s*(?:SRP\s*)?" + _NUM + r"?\s*(?P<n>\d{1,6})\s*/\s*(?P<a>(?:19|20)\d{2})(?!\d)"
    r"(?:\s*/\s*(?P<org>(?-i:[A-Z][A-Z0-9\-]{1,15})))?", re.I)
RE_INSTRUMENTO = re.compile(
    r"\b(?P<t>Contrato(?:\s+Administrativo)?|Ata\s+de\s+Registro\s+de\s+Pre[çc]os|Ordem\s+de\s+Servi[çc]o)\s*"
    + _NUM + r"\s*(?P<n>\d{1,6})\s*/\s*(?P<a>(?:19|20)\d{2})(?!\d)(?:\s*/\s*(?P<org>(?-i:[A-Z][A-Z0-9\-]{1,15})))?",
    re.I)
RE_EMPENHO = re.compile(r"\b(?:19|20)\d{2}NE\d{6}\b")
RE_NORMA = re.compile(
    r"\b(?P<t>Lei\s+Complementar|Lei|Decreto-Lei|Decreto)\s*(?:Federal\s*)?" + _NUM + r"?\s*"
    r"(?P<num>\d{1,2}\.\d{3}|\d{1,5})(?!\d)(?:\s*/\s*(?P<ano>\d{4}|\d{2})(?!\d)|,?\s+de\s+\d{1,2}º?\s+de\s+"
    r"[a-zç]{4,9}\s+de\s+(?P<ano4>\d{4}))?", re.I)

_TIPO_REF = {"pregao": "Pregão", "concorrencia": "Concorrência", "dispensa": "Dispensa",
             "inexigibilidade": "Inexigibilidade", "contrato": "Contrato", "ata_rp": "Ata de Registro de Preços",
             "ordem_servico": "Ordem de Serviço"}
_NORMA_PREFIXO = {"lei complementar": "lc", "lei": "lei", "decreto-lei": "dl", "decreto": "dec"}
_NORMA_ROTULO = {"lc": "Lei Complementar", "lei": "Lei", "dl": "Decreto-Lei", "dec": "Decreto"}


def unidade_do_titulo(titulo: str | None) -> str | None:
    if not titulo:
        return None
    m = RE_DESPACHO_TITULO.match(titulo.strip())
    if m:
        return m["u"]
    m = RE_UNIDADE_TITULO.search(titulo)
    return re.sub(r"\s+", "", m["u"]) if m else None


def destino(plano: str) -> dict | None:
    primeiras = "\n".join(plano.splitlines()[:40])
    for m in RE_DESTINO.finditer(primeiras):
        if m["u"].upper() not in DESTINO_EXCLUIR:
            return {"unidade": m["u"], "de_ordem": bool(m["ord"])}
    return None


def data_do_documento(assinaturas: list[dict], plano: str) -> str | None:
    datas = sorted(a["iso"][:10] for a in assinaturas if a.get("iso"))
    if datas:
        return datas[0]
    ultima = None
    for m in RE_LOCAL_DATA.finditer(plano):
        iso = data_iso(m["d"], m["m"], m["a"])
        if iso:
            ultima = iso
    return ultima


RE_PLACEHOLDER_FORTE = re.compile(r"\b20xx\b|@[a-z_]{3,40}@|n[º°o]\.?\s*_{3,}\s*/|R\$\s*_{3,}", re.I)


def natureza(titulo: str | None, plano: str, assinaturas: list[dict]) -> str:
    """assinado | minuta | sem_assinatura. "minuta" exige sinal forte: linhas de assinatura "____" e pontilhados de
    formulário são comuns em documentos reais (cartas, boletins) e não bastam."""
    if assinaturas:
        return "assinado"
    if (titulo and re.search(r"(?i)\b(minuta|modelo)\b", titulo)) or re.search(r"\b(MINUTA|MODELO)\b", plano[:300]) \
            or len(RE_PLACEHOLDER_FORTE.findall(plano)) >= 3:
        return "minuta"
    return "sem_assinatura"


def cnpjs(texto: str) -> tuple[dict[str, str | None], int]:
    """{cnpj formatado: razão social na mesma linha ou None}, nº de CNPJs com DV inválido."""
    achados: dict[str, str | None] = {}
    invalidos = 0
    for linha in texto.splitlines():
        brutos = [m.group(0) for m in RE_CNPJ.finditer(linha)] + [m["c"] for m in RE_CNPJ_ROTULO.finditer(linha)]
        for b in brutos:
            if not cnpj_valido(b):
                invalidos += 1
                continue
            f = formatar_cnpj(b)
            nome = None
            r = RE_RAZAO_SOCIAL.search(linha)
            if r:
                nome = re.sub(r"\s+", " ", r["nome"]).strip(" ,.-")
            if f not in achados or (achados[f] is None and nome):
                achados[f] = nome
    return achados, invalidos


def _tipo_ref(t: str) -> str:
    t = t.lower()
    for chave, prefixo in (("pregao", "preg"), ("concorrencia", "concorr"), ("dispensa", "dispensa"),
                           ("inexigibilidade", "inexig"), ("ata_rp", "ata"), ("ordem_servico", "ordem"),
                           ("contrato", "contrato")):
        if t.startswith(prefixo):
            return chave
    return "outro"


def referencias(texto: str) -> list[dict]:
    """Licitações, instrumentos e empenhos com número/ano explícitos."""
    saida, vistos = [], set()
    for rx in (RE_LICITACAO, RE_INSTRUMENTO):
        for m in rx.finditer(texto):
            ref = {"tipo": _tipo_ref(m["t"]), "numero": int(m["n"]), "ano": int(m["a"]), "orgao": m["org"]}
            chave = (ref["tipo"], ref["numero"], ref["ano"], ref["orgao"])
            if chave not in vistos:
                vistos.add(chave)
                saida.append(ref)
    for e in dict.fromkeys(RE_EMPENHO.findall(texto)):
        saida.append({"tipo": "empenho", "numero": e, "ano": int(e[:4]), "orgao": None})
    return saida


def rotulo_referencia(r: dict) -> str:
    if r["tipo"] == "empenho":
        return f"Nota de Empenho {r['numero']}"
    base = f"{_TIPO_REF.get(r['tipo'], r['tipo'])} {r['numero']}/{r['ano']}"
    return f"{base} ({r['orgao']})" if r.get("orgao") else base


def normas(texto: str) -> Counter:
    """Contagem por chave canônica: {"lei:8666": 12, ...}."""
    cont: Counter = Counter()
    for m in RE_NORMA.finditer(texto):
        tipo = _NORMA_PREFIXO[re.sub(r"\s+", " ", m["t"].lower())]
        cont[f"{tipo}:{int(m['num'].replace('.', ''))}"] += 1
    return cont


def anos_normas(texto: str) -> dict[str, Counter]:
    anos: dict[str, Counter] = {}
    hoje = date.today().year % 100
    for m in RE_NORMA.finditer(texto):
        tipo = _NORMA_PREFIXO[re.sub(r"\s+", " ", m["t"].lower())]
        chave = f"{tipo}:{int(m['num'].replace('.', ''))}"
        ano = m["ano4"] or m["ano"]
        if not ano:
            continue
        if len(ano) == 2:
            ano = f"19{ano}" if int(ano) > hoje else f"20{ano}"
        anos.setdefault(chave, Counter())[int(ano)] += 1
    return anos


def rotulo_norma(chave: str, anos: dict[str, Counter]) -> str:
    tipo, num = chave.split(":")
    n = int(num)
    num_fmt = f"{n:,}".replace(",", ".") if n >= 1000 else str(n)
    ano = anos.get(chave)
    return f"{_NORMA_ROTULO[tipo]} {num_fmt}" + (f"/{ano.most_common(1)[0][0]}" if ano else "")
