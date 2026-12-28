"""Regras específicas do SEI: artefatos de impressão, metadados e compactação.

Todas as regras são heurísticas baseadas no texto padrão que o SEI insere nos
documentos (assinatura eletrônica, código verificador/CRC, rodapé "Referência")
e no cabeçalho que o navegador imprime ao usar "Imprimir" no SEI.
"""

from __future__ import annotations

import re

from .texto import nup_valido

# --- Cabeçalho/rodapé impressos pelo navegador em cada página ---------------
# Ex.: "SEI/DNOCS - 1500934 - Ofício", "28/11/2023, 08:00", URL do controlador e "1/2".
RE_CAB_TITULO = re.compile(
    r"^SEI\s*/\s*(?P<orgao>[^\s/][^\n]{0,40}?)\s+-\s+(?P<numero>\d{5,})\s+-\s+(?P<tipo>.+?)\s*$"
)
RE_CAB_DATA = re.compile(r"^\d{1,2}/\d{1,2}/\d{2,4},?\s+\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AP]M)?$", re.I)
RE_CAB_URL = re.compile(r"^https?://\S*controlador(?:_externo)?\.php\S*$", re.I)
RE_CAB_PAGINA = re.compile(r"^(?:P[áa]gina\s+)?\d{1,4}\s*(?:/|de)\s*\d{1,4}$", re.I)
RE_CAB_URL_SAPIENS = re.compile(r"^https?://sapiens\.agu\.gov\.br/documento/\d{6,12}$", re.I)
RE_CAB_DATA_URL = re.compile(r"^\d{1,2}/\d{1,2}/\d{4}\s+https?://\S+$")
RE_CAB_SO_DATA = re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$")
RE_CAB_URL_QUALQUER = re.compile(r"^https?://\S+$")

# Carimbo que o SEI aplica em cada página do "PDF do processo":
# "Título (1234567) SEI 59400.007120/2021-19 / pg. 17" (às vezes dois por linha, ou sem parênteses).
RE_CARIMBO_ANCORA = re.compile(
    r"(?:\((?P<numero>\d{6,9})\)|(?<![\d(])(?P<numero2>\d{7,9}))"
    r"\s+SEI\s+(?P<nup>\d{5}\.\d{6}/\d{4}-\d{2})\s*/\s*pg\.\s*(?P<pg>\d{1,5})")

# --- Blocos padronizados do SEI ---------------------------------------------
RE_ASSINATURA = re.compile(
    r"Documento assinado eletronicamente por\s+(?P<nome>[^,]{2,120}?)\s*,\s*"
    r"(?:(?P<cargo>[^\n]{1,160}?)\s*,\s*)?em\s+(?P<data>\d{2}/\d{2}/\d{4})\s*,?\s*"
    r"(?:às|as)\s+(?P<hora>\d{1,2}:\d{2})(?::\d{2})?"
    r"(?:\s*,?\s*conforme hor[aá]rio oficial de Bras[ií]lia)?"
    r"(?:\s*,?\s*com fundamento.{0,250}?\d{4}\s*\.)?\.?",
    re.I,
)
RE_AUTENTICIDADE = re.compile(
    r"A autenticidade (?:deste|do|desse) documento pode ser conferida.{0,400}?"
    r"c[óo]digo verificador\s*:?\s*(?P<cv>\d+)\s*,?\s*e\s+(?:o\s+)?c[óo]digo CRC\s*:?\s*(?P<crc>[0-9A-F]{4,10})\s*\.?",
    re.I,
)
RE_CODIGOS = re.compile(
    r"c[óo]digo verificador\s*:?\s*(?P<cv>\d+)\s*,?\s*e\s+(?:o\s+)?c[óo]digo CRC\s*:?\s*(?P<crc>[0-9A-F]{4,10})",
    re.I,
)
RE_REFERENCIA_RODAPE = re.compile(
    r"Refer[êe]ncia:.{0,200}?Processo\s*n[º°o]?\.?\s*(?P<p>\d[\d.\-/]{8,28}\d).{0,30}?SEI\s*n[º°o]\.?\s*\d+", re.I
)
# --- Peças da AGU (sistema Sapiens) juntadas ao processo ---------------------
RE_SAPIENS_ACESSO = re.compile(
    r"Aten[çc][ãa]o,\s*a consulta ao processo eletr[ôo]nico est[áa] dispon[íi]vel em\s+\S+\s+mediante o fornecimento "
    r"do N[úu]mero [ÚU]nico de Protocolo\s*\(NUP\)\s*(?P<nup>\d{17})\s+e da chave de acesso\s+"
    r"(?:\[[^\]]{1,40}\]|\S{4,20}?)\.?(?=\s|$)", re.I)
RE_SAPIENS_ASSINATURA = re.compile(r"Documento assinado eletronicamente por\s+(?P<nome>[^,]{2,120}?),\s*de acordo "
                                   r"com os normativos legais aplic[áa]veis\.?", re.I)
RE_SAPIENS_CONFERENCIA = re.compile(
    r"A confer[êe]ncia da autenticidade do documento est[áa] dispon[íi]vel com o c[óo]digo\s+(?P<codigo>\d{6,12})\s+"
    r"no endere[çc]o eletr[ôo]nico\s+\S+?\.?(?=\s|$)", re.I)
RE_SAPIENS_INFO = re.compile(
    r"Informa[çc][õo]es adicionais\s*:\s*Signat[áa]rio\s*\(a\)\s*:\s*(?P<nome>[^.]{2,120}?)\.\s*Data e Hora\s*:\s*"
    r"(?P<d>\d{2})-(?P<m>\d{2})-\s?(?P<a>\d{4})\s+(?P<h>\d{1,2}:\d{2})\.?\s*N[úu]mero de S[ée]rie\s*:\s*\S{1,40}?\.?\s+"
    r"Emissor\s*:\s*[^.]{3,80}\.?", re.I)
RE_SAPIENS_FIM = re.compile(r"Emissor\s*:\s*Autoridade Certificadora", re.I)
RE_SAPIENS_URL = re.compile(r"sapiens\.agu\.gov\.br/documento/(?P<n>\d{6,12})", re.I)
RE_PECA_AGU = re.compile(r"^\s*(?P<id>(?:PARECER|DESPACHO|NOTA|COTA|INFORMA[ÇC][ÃA]O)\s+n\.\s*\d{3,6}/\d{4}/"
                         r"[A-Z0-9/.\-]{2,60})")

RE_CRIADO_POR = re.compile(r"Criado por .{1,80}?, vers[ãa]o \d+ por .{1,80}? em \d{2}/\d{2}/\d{4}(?: \d{2}:\d{2}(?::\d{2})?)?\.?", re.I)

# --- Identificadores -------------------------------------------------------
# NUP (Número Único de Protocolo) federal: 00000.000000/0000-00
RE_NUP = re.compile(r"(?<![\d.])\d{5}\.\d{6}/\d{4}-\d{2}(?!\d)")
RE_PROCESSO = re.compile(
    r"Processo\s*(?:SEI\s*)?(?:n[º°o]\.?|n\.\s?º|número)\s*:?\s*(?P<p>\d[\d.\-/]{8,28}\d)", re.I
)
RE_PROCESSO_TCU = re.compile(r"(?<![\d.])\d{3}\.\d{3}/\d{4}-\d(?!\d)")
RE_NUP_ROTULO = re.compile(r"\bNUP\)?\s*:?\s*(?P<n>\d{17})(?!\d)")
# Referência a documento SEI: "SEI nº 1500235", "SEI 0911689", "SEI: 1234567"
RE_SEI_REF = re.compile(r"\bSEI\s*(?:n[º°o]\.?\s*|n\.\s?º\s*)?:?\s*(?P<n>\d{6,9})(?![\d./-])", re.I)
TIPOS_DOC = (r"(?:Despacho|Of[íi]cio|Nota T[ée]cnica|Parecer|Ata(?: de Reuni[ãa]o)?|Termo de Refer[êe]ncia|Edital|Minuta|"
             r"Memorando|Informa[çc][ãa]o|Relat[óo]rio|Anexo|Documento|Planilha|Portaria|Contrato|Projeto B[áa]sico|"
             r"Estudo T[ée]cnico Preliminar|ETP|TR|Mapa de Riscos|Or[çc]amento|Certid[ãa]o|Declara[çc][ãa]o|Proposta|"
             r"Requerimento|Termo)")
# "Despacho CEST-BA (1500235)": tipo documental seguido do número entre parênteses
RE_SEI_REF_TIPO = re.compile(r"\b(?P<rot>" + TIPOS_DOC + r"\b[^\n()|]{0,100}?)\((?P<n>\d{7,8})\)", re.I)

# Título do documento: "Ofício nº 1100/2023/DG", "NOTA TÉCNICA Nº 7/2021/DI", "PARECER n. 00012/2021/..."
RE_TITULO = re.compile(
    r"^(?P<tipo>[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\- ]{2,60}?)\s+(?:n[º°o]\.?|n\.\s?º|n\.)\s*:?\s*\d[\w./\-]*(?:\s.*)?$", re.I
)
_TIPOS_NAO_TITULO = {"processo", "sei", "referência", "referencia", "interessado", "assunto", "lei", "decreto", "art", "artigo"}
_PREFIXOS_TIMBRE = (
    "MINISTÉRIO", "MINISTERIO", "SECRETARIA", "DEPARTAMENTO", "GOVERNO", "PODER", "REPÚBLICA", "REPUBLICA",
    "UNIVERSIDADE", "TRIBUNAL", "PREFEITURA", "ESTADO", "AGÊNCIA", "AGENCIA", "INSTITUTO", "CONSELHO",
    "COMANDO", "COORDENA", "DIRETORIA", "SUPERINTEND", "GABINETE", "ASSESSORIA", "PROCURADORIA", "CÂMARA",
    "CAMARA", "SENADO", "FUNDAÇÃO", "FUNDACAO", "EMPRESA", "BANCO", "SERVIÇO", "SERVICO", "AUTARQUIA",
    "CONTROLADORIA", "ADVOCACIA", "DEFENSORIA", "POLÍCIA", "POLICIA", "CORPO DE", "ASSEMBLEIA", "MUNICÍPIO",
)


def normalizar(texto: str) -> str:
    """Colapsa espaços/quebras (inclusive NBSP) em um único espaço."""
    return re.sub(r"\s+", " ", texto.replace(" ", " ")).strip()


def artefato_impressao(linha: str) -> tuple[bool, dict | None]:
    """Diz se UMA parte de linha de margem é cabeçalho/rodapé do navegador (compatibilidade)."""
    tipo, cab = _classificar_parte(linha)
    return tipo in ("titulo", "forte"), cab


def _classificar_parte(p: str) -> tuple[str, dict | None]:
    m = RE_CAB_TITULO.match(p)
    if m:
        return "titulo", {"orgao": m["orgao"].strip(), "numero": m["numero"], "tipo": m["tipo"].strip()}
    if (RE_CAB_DATA.match(p) or RE_CAB_URL.match(p) or RE_CAB_PAGINA.match(p) or RE_CAB_URL_SAPIENS.match(p)
            or RE_CAB_DATA_URL.match(p)):
        return "forte", None
    if RE_CAB_SO_DATA.match(p) or RE_CAB_URL_QUALQUER.match(p):
        return "fraca", None
    return "outra", None


def linha_de_margem(partes: list[str]) -> tuple[bool, dict | None]:
    """Linha da faixa de margem é artefato se nenhuma parte é texto comum; partes fracas
    (data solta, URL genérica) só contam quando acompanhadas de outra parte."""
    if not partes:
        return False, None
    tipos = [_classificar_parte(p) for p in partes]
    if any(t == "outra" for t, _ in tipos):
        return False, None
    if any(t == "fraca" for t, _ in tipos) and len(tipos) < 2:
        return False, None
    return True, next((c for _, c in tipos if c), None)


def carimbos(linha: str) -> tuple[list[dict], str]:
    """Carimbos do "PDF do processo" numa linha: ([{titulo, numero, nup, pg}], resto).

    Analisador por âncora (linear): o título é o texto entre a âncora anterior e esta.
    """
    saida, ini = [], 0
    for m in RE_CARIMBO_ANCORA.finditer(linha):
        tit = linha[ini:m.start()].strip()
        if not 3 <= len(tit) <= 120 or "|" in tit:
            return [], linha
        saida.append({"titulo": tit, "numero": m["numero"] or m["numero2"], "nup": m["nup"], "pg": int(m["pg"])})
        ini = m.end()
    return saida, linha[ini:].strip()


def assinaturas(texto_normalizado: str) -> list[dict]:
    vistos, saida = set(), []
    for m in RE_ASSINATURA.finditer(texto_normalizado):
        d, mth, a = m["data"].split("/")
        item = {
            "nome": normalizar(m["nome"]),
            "cargo": normalizar(m["cargo"]) if m["cargo"] else None,
            "data": m["data"],
            "hora": m["hora"],
            "iso": f"{a}-{mth}-{d}T{int(m['hora'].split(':')[0]):02d}:{m['hora'].split(':')[1]}",
            "fonte": "sei",
        }
        chave = (item["nome"].lower(), item["data"], item["hora"])
        if chave not in vistos:
            vistos.add(chave)
            saida.append(item)
    return saida


def assinaturas_sapiens(texto_normalizado: str) -> list[dict]:
    """Assinaturas de peças da AGU; data e hora vêm do bloco "Informações adicionais" do mesmo signatário."""
    from .texto import slug
    infos = {}
    for m in RE_SAPIENS_INFO.finditer(texto_normalizado):
        infos.setdefault(slug(m["nome"]), m)
    saida, vistos = [], set()
    for m in RE_SAPIENS_ASSINATURA.finditer(texto_normalizado):
        nome = normalizar(m["nome"])
        if slug(nome) in vistos:
            continue
        vistos.add(slug(nome))
        i = infos.get(slug(nome))
        item = {"nome": nome, "cargo": None, "data": None, "hora": None, "iso": None, "fonte": "sapiens"}
        if i:
            item.update(data=f"{i['d']}/{i['m']}/{i['a']}", hora=i["h"],
                        iso=f"{i['a']}-{i['m']}-{i['d']}T{int(i['h'].split(':')[0]):02d}:{i['h'].split(':')[1]}")
        saida.append(item)
    return saida


def peca_agu(plano_pagina: str) -> str | None:
    """Identificador de peça da AGU ("PARECER n. 00123/2021/...") nas 15 primeiras linhas da página."""
    linhas = [l for l in plano_pagina.splitlines() if l.strip()][:15]
    for l in linhas:
        m = RE_PECA_AGU.match(l)
        if m:
            return " ".join(m["id"].split())
    return None


def _unicos(itens) -> list[str]:
    return list(dict.fromkeys(itens))


def titulo_e_tipo(texto: str, max_linhas: int = 25) -> tuple[str | None, str | None, bool]:
    """Procura o título do documento nas primeiras linhas.

    Retorna (titulo, tipo, forte); "forte" indica título no padrão "Tipo nº ...".
    """
    linhas = [normalizar(l) for l in texto.splitlines()]
    linhas = [l for l in linhas if l][:max_linhas]
    for l in linhas:
        if len(l) > 120:
            continue
        m = RE_TITULO.match(l)
        if m and m["tipo"].strip().lower() not in _TIPOS_NAO_TITULO:
            return l, m["tipo"].strip(), True
    for l in linhas:  # fallback: primeira linha curta toda em maiúsculas que não seja timbre
        letras = [c for c in l if c.isalpha()]
        if 4 <= len(l) <= 80 and len(letras) >= 4 and l == l.upper() and not l.startswith(_PREFIXOS_TIMBRE):
            return l, None, False
    return None, None, False


def metadados(texto: str) -> dict:
    """Extrai metadados SEI do texto plano de um documento."""
    plano = normalizar(texto)
    codigos = list(RE_CODIGOS.finditer(plano))
    ultimo = codigos[-1] if codigos else None
    titulo, tipo, forte = titulo_e_tipo(texto)
    rodapes = [m["p"] for m in RE_REFERENCIA_RODAPE.finditer(plano)]
    capturas = [m["p"] for m in RE_PROCESSO.finditer(plano)]
    nups = RE_NUP.findall(plano)
    validos = [n for n in nups if nup_valido(n)]
    rotulados = [f"{n[:5]}.{n[5:11]}/{n[11:15]}-{n[15:]}" for n in RE_NUP_ROTULO.findall(plano[:3000])]
    outros = []
    for p in capturas + RE_PROCESSO_TCU.findall(plano):
        if RE_NUP.fullmatch(p):
            continue
        tipo_p = "tcu" if RE_PROCESSO_TCU.fullmatch(p) else "outro"
        if {"numero": p, "tipo": tipo_p} not in outros:
            outros.append({"numero": p, "tipo": tipo_p})
    # processo do documento: rodapé "Referência" (mesmo com DV inválido) > "NUP:" > 1º "Processo nº" com DV válido
    processo = rodapes[-1] if rodapes else None
    if not processo:
        processo = next((n for n in rotulados if nup_valido(n)), None)
    if not processo:
        processo = next((p for p in capturas if RE_NUP.fullmatch(p) and nup_valido(p)), None)
    if not processo:  # SEI estaduais usam outros formatos de número
        processo = next((p for p in capturas if not RE_NUP.fullmatch(p) and not RE_PROCESSO_TCU.fullmatch(p)), None)
    refs = [m["n"] for m in RE_SEI_REF.finditer(plano)]
    refs += [m["n"] for linha in texto.splitlines() if not linha.lstrip().startswith("|")
             for m in RE_SEI_REF_TIPO.finditer(linha)]
    return {
        "titulo": titulo,
        "titulo_forte": forte,
        "tipo": tipo,
        "processo": processo,
        "processo_rodape": rodapes[-1] if rodapes else None,
        "processo_rotulado": next((n for n in rotulados if nup_valido(n)), None),
        "processo_citado_valido": next((p for p in capturas if RE_NUP.fullmatch(p) and nup_valido(p)), None),
        "nup_valido": nup_valido(processo) if processo and RE_NUP.fullmatch(processo) else None,
        "assinaturas": assinaturas(plano),
        "codigo_verificador": ultimo["cv"] if ultimo else None,
        "codigo_crc": ultimo["crc"].upper() if ultimo else None,
        "processos_citados": _unicos(validos + [n for n in rotulados if nup_valido(n)]),
        "processos_outros": outros,
        "documentos_sei_citados": _unicos(refs),
    }


RE_HOST_SEI = re.compile(r"https?://(?P<host>sei[a-z0-9.-]*?\.[a-z.]{2,})(?=[/:?])", re.I)


def instancia_sei(plano_normalizado: str) -> str | None:
    """Instalação do SEI que emitiu o documento, pelo host do bloco de autenticidade: sei.dnocs.gov.br -> dnocs."""
    blocos = list(RE_AUTENTICIDADE.finditer(plano_normalizado))
    if not blocos:
        return None
    m = RE_HOST_SEI.search(blocos[-1].group(0))
    if not m:
        return None
    host = m["host"].lower()
    host = re.sub(r"^sei\d*\.", "", host)
    host = re.sub(r"\.(?:gov|jus|mp|leg|def|mil)\.br$|\.br$", "", host)
    return host.replace(".", "-") or None


def processo_principal(processos_dos_documentos: list[str | None]) -> str | None:
    """Processo do primeiro documento que o informa (no SEI, o 1º documento é o de abertura)."""
    return next((p for p in processos_dos_documentos if p), None)


def termina_documento(texto_pagina: str, texto_proxima: str | None = None) -> bool:
    """True se a página contém o bloco final de um documento interno do SEI (ou de peça da AGU)."""
    plano = normalizar(texto_pagina)
    fim = plano[-1500:]
    m = None
    for m in RE_CODIGOS.finditer(plano):
        pass
    if m is not None and m.end() >= len(plano) - 1500:
        return True
    if RE_SAPIENS_FIM.search(fim):
        return True
    if RE_SAPIENS_ASSINATURA.search(fim):
        prox = normalizar(texto_proxima or "")[:600]
        return not re.search(r"Signat[áa]rio\s*\(a\)", prox)
    return False


def compactar_bloco(texto: str, assinaturas_doc: list[dict] | None = None) -> str | None:
    """Substitui blocos de rodapé padrão do SEI (e da AGU Sapiens) por uma linha curta.

    Retorna None se o bloco deve ser mantido como está, "" para removê-lo ou o
    texto substituto (resumo das assinaturas). Blocos que misturam texto útil
    com o rodapé são mantidos integralmente.
    """
    from .texto import slug
    plano = normalizar(texto)
    if not plano:
        return None
    sigs = assinaturas(plano)
    por_slug = {slug(a["nome"]): a for a in (assinaturas_doc or []) if a.get("fonte") == "sapiens"}
    for m in RE_SAPIENS_ASSINATURA.finditer(plano):
        a = por_slug.get(slug(normalizar(m["nome"])), {"nome": normalizar(m["nome"]), "data": None, "hora": None})
        sigs.append({**a, "cargo": None, "sapiens": True})
    resto = plano
    for rx in (RE_ASSINATURA, RE_AUTENTICIDADE, RE_REFERENCIA_RODAPE, RE_CRIADO_POR, RE_SAPIENS_ACESSO,
               RE_SAPIENS_ASSINATURA, RE_SAPIENS_CONFERENCIA, RE_SAPIENS_INFO):
        resto = rx.sub(" ", resto)
    if resto == plano:
        return None
    resto = re.sub(r"[|\-–—:\s]+", " ", resto)  # sobras de tabela Markdown (HTML do SEI)
    if len(resto.strip(" .,;")) > 15:
        return None
    linhas = []
    for s in sigs:
        cargo = f" ({s['cargo']})" if s.get("cargo") else ""
        quando = f" em {s['data']} às {s['hora']}" if s.get("data") else ""
        agu = " (AGU Sapiens)" if s.get("sapiens") else ""
        linhas.append(f"> Assinado eletronicamente por {s['nome']}{cargo}{quando}{agu}.")
    return "\n".join(linhas)
