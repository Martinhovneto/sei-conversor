"""v2: regras do SEI, privacidade, saídas para IA (.md, partes, .json, .chunks.jsonl) e grafo."""

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from sei_conversor import entidades, sei
from sei_conversor.cli import main as cli_main
from sei_conversor.conversor import Opcoes, converter, salvar
from sei_conversor.privacidade import mascarar
from sei_conversor.texto import cnpj_valido, cpf_valido, estimar_tokens, normalizar_unicode, nup_valido, slug

from amostras import NUP_JUNTADA, PROCESSO, pdf_juntada, pdf_processo, zip_processo

RAIZ = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def pasta(tmp_path_factory):
    p = tmp_path_factory.mktemp("v2")
    (p / "processo.pdf").write_bytes(pdf_processo())
    (p / "juntada.pdf").write_bytes(pdf_juntada())
    (p / "processo.zip").write_bytes(zip_processo())
    return p


@pytest.fixture(scope="module")
def juntada(pasta):
    return converter(pasta / "juntada.pdf")


# --- texto e validadores ---------------------------------------------------------

def test_validadores():
    assert nup_valido(PROCESSO) and not nup_valido("23000.012345/2024-11")
    assert cnpj_valido("12.ABC.345/01DE-35") and not cnpj_valido("12.ABC.345/01DE-36")
    assert cnpj_valido("11.222.333/0001-81") and not cnpj_valido("00.000.000/0000-00")
    assert cpf_valido("529.982.247-25") and not cpf_valido("529.982.247-26") and not cpf_valido("111.111.111-11")


def test_unicode_slug_tokens():
    assert normalizar_unicode("á nº 1ª m²​﻿") == "á nº 1ª m²"
    assert slug("José Exemplo") == slug("Jose Exemplo") == "jose-exemplo"
    assert estimar_tokens("") == 0 and estimar_tokens("abc def") < estimar_tokens("abc def ghi")


def test_privacidade_modos():
    t = ("CPF 529.982.247-25, cel (61) 99876-5432, fixo (61) 3315-4351, teste-conversor@gmail.com, compras@example.org, "
         "SIAPE 1234567, chave de acesso a1b2c3d4, chave de acesso e senha")
    m, c = mascarar(t)
    assert "529.982.247-25" not in m and "***.982.247-**" in m and "99876" not in m and "teste-conversor@gmail" not in m
    assert "(61) 3315-4351" in m and "compras@example.org" in m and "chave de acesso e senha" in m
    assert dict(c) == {"cpf": 1, "celular": 1, "email_pessoal": 1, "siape": 1, "chave_acesso": 1}
    assert "[CPF removido]" in mascarar(t, "remover")[0]
    assert mascarar(t, "manter")[0] == t
    for rot in ("CPF 52998224725", "cpf 529982247-25", "CPF nº 529 982 247 25."):
        assert "***.982.247-**" in mascarar(rot)[0], rot
    assert mascarar("CPF 52998224726")[0] == "CPF 52998224726"  # DV inválido: não é CPF


# --- regras do SEI ---------------------------------------------------------------

def test_carimbos():
    um, resto = sei.carimbos(f"Despacho DI (1234599) SEI {NUP_JUNTADA} / pg. 179")
    assert resto == "" and um == [{"titulo": "Despacho DI", "numero": "1234599", "nup": NUP_JUNTADA, "pg": 179}]
    dois, resto = sei.carimbos("Edital X (1234501) SEI 23000.012345/2024-97 / pg. 19 Edital (1234502) SEI "
                               "23000.012345/2024-97 / pg. 2")
    assert resto == "" and [c["numero"] for c in dois] == ["1234501", "1234502"]
    sem_par, resto = sei.carimbos(f"Despacho DI 1234599 SEI {NUP_JUNTADA} / pg. 179")
    assert resto == "" and sem_par[0]["numero"] == "1234599"
    assert sei.carimbos(f"conforme SEI {NUP_JUNTADA}") == ([], f"conforme SEI {NUP_JUNTADA}")


def test_artefatos_de_margem():
    assert sei.linha_de_margem(["Página 3 de 10"])[0]
    assert sei.linha_de_margem(["16/07/2021", "https://sapiens.agu.gov.br/documento/123456789"])[0]
    assert sei.linha_de_margem(["https://x.gov.br/a", "1/2"])[0]
    assert not sei.linha_de_margem(["1. Cumprimentando-o"])[0]
    assert not sei.linha_de_margem(["https://x.gov.br/a"])[0]
    assert not sei.linha_de_margem(["10/10/2023"])[0]


def test_sapiens():
    texto = ("Documento assinado eletronicamente por FULANA DE TAL, de acordo com os normativos legais aplicáveis. "
             "A conferência da autenticidade do documento está disponível com o código 123456789 no endereço "
             "eletrônico https://sapiens.agu.gov.br. Informações adicionais: Signatário (a): FULANA DE TAL. "
             "Data e Hora: 23-06-2021 10:15. Número de Série: 123. Emissor: Autoridade Certificadora SERPRO.")
    a = sei.assinaturas_sapiens(sei.normalizar(texto))
    assert a[0]["nome"] == "FULANA DE TAL" and a[0]["data"] == "23/06/2021" and a[0]["fonte"] == "sapiens"
    assert sei.termina_documento(texto)
    assert sei.compactar_bloco(texto, a) == "> Assinado eletronicamente por FULANA DE TAL em 23/06/2021 às 10:15 (AGU Sapiens)."


def test_processos():
    m = sei.metadados(f"Processo nº 022.022/2005-5\nReferência: Processo nº {PROCESSO} SEI nº 1234567")
    assert m["processo"] == PROCESSO and {"numero": "022.022/2005-5", "tipo": "tcu"} in m["processos_outros"]
    assert m["processos_citados"] == [PROCESSO]


def test_entidades():
    assert entidades.unidade_do_titulo("NOTA TÉCNICA Nº 7/2021/DI/DOB/EC") == "DI/DOB/EC"
    assert entidades.unidade_do_titulo("EDITAL Nº 473/ 2021 /DNIT, DE 08 DE NOVEMBRO") == "DNIT"
    assert entidades.unidade_do_titulo("Despacho DI/DOB/EC 0911165") == "DI/DOB/EC"
    assert entidades.destino("DESPACHO\nA DI (de ordem),\ntexto") == {"unidade": "DI", "de_ordem": True}
    assert entidades.destino("À CONTRATADA,") is None
    assert entidades.data_do_documento([], "Brasília, 1º de agosto de 2013.") == "2013-08-01"
    assert entidades.natureza("Minuta de Contrato", "", []) == "minuta"
    assert entidades.natureza("Carta", "Assinatura: ________ ______ ______ ......", []) == "sem_assinatura"
    achados, inv = entidades.cnpjs("EMPRESA X LTDA, CNPJ 12.ABC.345/01DE-35 e 11.222.333/0001-82")
    assert list(achados) == ["12.ABC.345/01DE-35"] and inv == 1
    refs = entidades.referencias("Pregão nº 003/2023 e Pregão nº _____/20xx, empenho 2021NE000089")
    assert {(r["tipo"], r["numero"]) for r in refs} == {("pregao", 3), ("empenho", "2021NE000089")}
    n = entidades.normas("Lei nº 8.666/93, Lei n.º 8.666/93, LEI 8.666/93 e Lei no 8.666; Portaria nº 3.093")
    assert dict(n) == {"lei:8666": 4}
    assert entidades.rotulo_norma("lei:8666", entidades.anos_normas("Lei nº 8.666/93")) == "Lei 8.666/1993"


# --- segmentação pelo carimbo do "PDF do processo" ---------------------------------

def test_segmentacao_por_carimbo(juntada):
    docs = juntada.documentos
    assert [(d.pagina_inicio, d.pagina_fim, d.numero_sei) for d in docs] == [(1, 1, "1234599"), (2, 3, "1234600"),
                                                                             (4, 4, "1234610")]
    assert docs[1].titulo == "NOTA TÉCNICA Nº 5/2023/DI" and docs[1].juntado["processo"] == NUP_JUNTADA
    assert docs[1].juntado["paginas_no_processo"] == [2, 3]
    assert all("/ pg." not in d.texto for d in docs)
    assert docs[0].destino == {"unidade": "DC", "de_ordem": True}
    # parágrafo que cruza a página é unido, com o marcador visível no meio
    assert "e a [D02 p. 3] continuação" in docs[1].texto


def test_grafo_e_mapa(juntada):
    g = juntada.grafo
    ids = {n["id"] for n in g["nodes"]}
    assert len(ids) == len(g["nodes"])
    chunks = {c["id"] for c in juntada.chunks}
    rotulos = {d.rotulo: d for d in juntada.documentos}
    for e in g["edges"]:
        assert e["source"] in ids and e["target"] in ids and 1 <= len(e["ev"]) <= 5
        for ev in e["ev"]:
            d = rotulos[ev["d"]]
            assert ev["p"] is None or d.pagina_inicio <= ev["p"] <= d.pagina_fim
            assert ev["chunk"] in chunks
    tipos = {(e["tipo"], e["source"].rsplit(":", 1)[-1], e["target"].rsplit(":", 1)[-1]) for e in g["edges"]}
    assert ("CITA", "1234599", "1234600") in tipos
    assert ("ENCAMINHA_A", "1234599", "DC") in tipos
    assert ("MENCIONA", "1234600", "11222333000181") in tipos
    assert any(t == "REFERE" and alvo.startswith("pregao") for t, _, alvo in tipos) or \
        any(n["tipo"] == "Referencia" for n in g["nodes"])
    assert [n["rotulo"] for n in g["nodes"] if n["tipo"] == "Pessoa"] == ["Maria da Silva Souza"]
    assert "### Pessoas que assinaram" in juntada.mapa and "[D01 p. 1]" in juntada.mapa
    nx = pytest.importorskip("networkx")
    grafo = nx.node_link_graph(g, edges="edges")
    assert grafo.number_of_nodes() == len(g["nodes"]) and grafo.number_of_edges() == len(g["edges"])


def test_privacidade_em_todas_as_saidas(juntada, tmp_path):
    arquivos = salvar(juntada, tmp_path, "ia")
    tudo = "".join(a.read_text(encoding="utf-8") for a in arquivos)
    assert "529.982.247-25" not in tudo and "99876-5432" not in tudo
    assert juntada.privacidade["mascarados"]["cpf"] == 1 and juntada.privacidade["mascarados"]["celular"] == 1


# --- saídas ------------------------------------------------------------------------

def test_markdown_v2(juntada, tmp_path):
    md = (salvar(juntada, tmp_path, "md")[0]).read_text(encoding="utf-8")
    front = md.split("---\n")[1]
    for linha in front.strip().splitlines():
        json.loads(linha.split(": ", 1)[1])
    assert "gerado_em" not in front and "schema: \"sei-conversor/md@2\"" in front
    assert len(re.findall(r"^# ", md, re.M)) == 1 and "> **Para IA:**" in md and "## Mapa do processo" in md
    assert len(re.findall(r"^<documento ", md, re.M)) == len(re.findall(r"^</documento>", md, re.M)) == 3
    assert "[D02 p. 2]" in md and "## D02 · NOTA TÉCNICA Nº 5/2023/DI (SEI 1234600)" in md


def test_chunks_invariantes(juntada):
    ids = [c["id"] for c in juntada.chunks]
    assert len(ids) == len(set(ids))
    for c in juntada.chunks:
        m = c["metadata"]
        assert len(m) == 16 and all(v is not None and not isinstance(v, (list, dict)) for v in m.values())
        assert all(len(v) <= 256 for v in m.values() if isinstance(v, str))
        corpo = c["text"][c["extra"]["inicio_corpo"]:]
        assert c["text"].startswith("[Processo") and m["doc"] in c["text"].split("\n")[0]
        assert estimar_tokens(corpo) <= 1000
    por_doc = {}
    for c in juntada.chunks:
        por_doc.setdefault(c["metadata"]["doc"], []).append(c)
    for d in juntada.documentos:
        corpos = "\n\n".join(c["text"][c["extra"]["inicio_corpo"]:] for c in por_doc[d.rotulo])
        assert " ".join(corpos.split()) == " ".join(d.texto.split())


def test_partes(pasta, tmp_path):
    res = converter(pasta / "processo.pdf", Opcoes(orcamento_partes=1200, ocr=False))
    (tmp_path / "processo.parte9de9.md").write_text("velho")
    arquivos = salvar(res, tmp_path, "md")
    partes = [a for a in arquivos if ".parte" in a.name]
    assert len(partes) >= 2 and not (tmp_path / "processo.parte9de9.md").exists()
    for p in partes:
        txt = p.read_text(encoding="utf-8")
        assert "## Índice" in txt and txt.count("<documento ") - 1 >= 1  # -1: exemplo no bloco "Para IA"


def test_json_v2(pasta, tmp_path):
    res = converter(pasta / "processo.zip", Opcoes(ocr=False))
    d = json.loads(salvar(res, tmp_path, "json")[0].read_text(encoding="utf-8"))
    assert d["schema"] == "sei-conversor/2" and "grafo" in d and "privacidade" in d and "gerado_em" not in d
    doc = d["documentos"][0]
    for chave in ("ordem", "origem", "titulo", "tipo", "numero_sei", "processo", "assinaturas", "codigo_crc",
                  "documentos_sei_citados", "texto", "id", "rotulo", "natureza"):
        assert chave in doc


def test_determinismo(pasta, tmp_path, monkeypatch):
    hashes = []
    for k in range(2):
        res = converter(pasta / "juntada.pdf")
        arqs = salvar(res, tmp_path / str(k), "ia")
        hashes.append([hashlib.sha256(a.read_bytes()).hexdigest() for a in arqs])
    assert hashes[0] == hashes[1]
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1700000000")
    assert converter(pasta / "juntada.pdf").gerado_em == "2023-11-14T22:13:20+00:00"


def test_cli_formatos_e_stdout(pasta, tmp_path, capsys):
    assert cli_main([str(pasta / "juntada.pdf"), "-o", str(tmp_path), "-q"]) == 0
    saida = capsys.readouterr().out.split()
    assert sorted(Path(s).name for s in saida) == ["juntada.chunks.jsonl", "juntada.json", "juntada.md"]
    with pytest.raises(SystemExit):
        cli_main([str(pasta / "juntada.pdf"), "-f", "xml"])


def test_opcoes_compat():
    assert Opcoes(marcar_paginas=False).marcas_pagina == "nenhuma"
    with pytest.raises(ValueError):
        Opcoes(chunk_alvo=100)


def test_desempenho_regex():
    import time
    for entrada in ("_" * 270_000, "(1234567) SEI " * 20_000, "a" * 270_000):
        t = time.perf_counter()
        sei.metadados(entrada)
        sei.carimbos(entrada[:5000])
        entidades.referencias(entrada)
        mascarar(entrada)
        assert time.perf_counter() - t < 2, entrada[:20]


@pytest.mark.skipif(sys.platform == "win32", reason="subprocesso com PYTHONHASHSEED")
def test_determinismo_entre_processos(pasta, tmp_path):
    codigo = ("import sys,hashlib; from sei_conversor.conversor import converter, para_json; "
              "print(hashlib.sha256(para_json(converter(sys.argv[1])).encode()).hexdigest())")
    saidas = {subprocess.run([sys.executable, "-c", codigo, str(pasta / "juntada.pdf")], capture_output=True, text=True,
                             env={"PYTHONHASHSEED": s, "PATH": "", "PYTHONPATH": str(RAIZ)}, check=True).stdout
              for s in ("1", "2")}
    assert len(saidas) == 1
