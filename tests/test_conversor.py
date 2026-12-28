import json
import threading
import zipfile
import io

import pytest

from sei_conversor import sei
from sei_conversor.cli import main as cli_main
from sei_conversor.conversor import Cancelado, Opcoes, converter, para_json, para_markdown, salvar

from amostras import ASSINATURA, PROCESSO, autenticidade, pdf_processo, zip_processo


@pytest.fixture(scope="module")
def pasta(tmp_path_factory):
    p = tmp_path_factory.mktemp("amostras")
    (p / "processo.pdf").write_bytes(pdf_processo())
    (p / "processo.zip").write_bytes(zip_processo())
    return p


@pytest.fixture(scope="module")
def res_pdf(pasta):
    return converter(pasta / "processo.pdf")


@pytest.fixture(scope="module")
def res_zip(pasta):
    return converter(pasta / "processo.zip")


# --- regras do SEI ----------------------------------------------------------

def test_assinatura():
    a = sei.assinaturas(sei.normalizar(ASSINATURA))
    assert a == [{"nome": "Maria da Silva Souza", "cargo": "Coordenadora de Compras", "data": "05/03/2024", "hora": "14:32",
                  "iso": "2024-03-05T14:32", "fonte": "sei"}]


def test_assinatura_sem_cargo():
    t = "Documento assinado eletronicamente por João Pereira, em 01/02/2023, às 09:05, conforme horário oficial de Brasília."
    assert sei.assinaturas(t)[0]["cargo"] is None


def test_codigos_e_artefatos():
    m = sei.metadados(autenticidade("1234567", "ABCDEF12"))
    assert (m["codigo_verificador"], m["codigo_crc"]) == ("1234567", "ABCDEF12")
    assert sei.artefato_impressao("SEI/EXEMPLO - 1234567 - Ofício") == (True, {"orgao": "EXEMPLO", "numero": "1234567", "tipo": "Ofício"})
    assert sei.artefato_impressao("28/11/2023, 08:00")[0]
    assert sei.artefato_impressao("1/2")[0]
    assert not sei.artefato_impressao("1. Cumprimentando-o")[0]


def test_titulo():
    assert sei.titulo_e_tipo("MINISTÉRIO X\nOfício nº 1100/2023/DG\nTexto")[:2] == ("Ofício nº 1100/2023/DG", "Ofício")
    assert sei.titulo_e_tipo("MINISTÉRIO DA SAÚDE\nDESPACHO\nProcesso nº 1")[:2] == ("DESPACHO", None)


def test_compactar_mantem_texto_misto():
    assert sei.compactar_bloco("Texto importante do parecer que não pode sumir. " + ASSINATURA) is None
    assert sei.compactar_bloco(ASSINATURA).startswith("> Assinado eletronicamente por Maria da Silva Souza")
    assert sei.compactar_bloco(autenticidade("1", "ABCD")) == ""


# --- PDF ----------------------------------------------------------------------

def test_pdf_segmenta_documentos(res_pdf):
    docs = res_pdf.documentos
    assert res_pdf.processo == PROCESSO
    assert res_pdf.total_paginas == 4
    assert [(d.numero_sei, d.pagina_inicio, d.pagina_fim) for d in docs] == [
        ("1234567", 1, 2), ("1234570", 3, 3), (None, 4, 4)]
    assert docs[0].tipo == "Despacho" and docs[0].codigo_crc == "A1B2C3D4"
    assert docs[1].titulo == "NOTA TÉCNICA Nº 12/2024/CGCOMP"
    assert "7654321" in docs[0].documentos_sei_citados


def test_pdf_remove_cabecalho_do_navegador(res_pdf):
    texto = "\n".join(d.texto for d in res_pdf.documentos)
    assert "controlador.php" not in texto
    assert "SEI/EXEMPLO" not in texto
    assert "05/03/2024, 15:00" not in texto
    assert "A autenticidade deste documento" not in texto  # compactado
    assert "> Assinado eletronicamente por Maria da Silva Souza (Coordenadora de Compras)" in texto


def test_pdf_tabela_markdown(res_pdf):
    assert "| Item | Descrição | Qtd | Valor (R$) |" in res_pdf.documentos[1].texto
    assert "| 2 | Kit de coleta | 200 | 3.400,00 |" in res_pdf.documentos[1].texto


def test_pdf_ocr_embutido(res_pdf):
    d = res_pdf.documentos[2]
    assert d.paginas_com_ocr == [4]
    assert "CERTIDÃO NEGATIVA" in d.texto.upper()
    assert "Distribuidora Exemplo" in d.texto


def test_pdf_sem_ocr_marca_pagina(pasta):
    res = converter(pasta / "processo.pdf", Opcoes(ocr=False))
    assert res.documentos[-1].paginas_digitalizadas_sem_texto == [4]
    assert "Página digitalizada sem texto" in res.documentos[-1].texto


def test_texto_integral(pasta):
    res = converter(pasta / "processo.pdf", Opcoes(compactar=False, ocr=False))
    assert "A autenticidade deste documento" in res.documentos[0].texto


# --- ZIP ----------------------------------------------------------------------

def test_zip(res_zip):
    origens = [d.origem for d in res_zip.documentos]
    assert origens[0] == "1234580 - Ofício.html"
    assert "anexos.zip::anexo.txt" in origens
    assert not any("__MACOSX" in o for o in origens)
    oficio = res_zip.documentos[0]
    assert oficio.titulo == "Ofício nº 45/2024/CGCOMP"  # HTML ISO-8859-1 decodificado
    assert oficio.numero_sei == "1234580" and oficio.codigo_crc == "ABCDEF12"
    assert "| Reagente | R$ 1.250,00 |" in oficio.texto
    assert "Documento assinado eletronicamente" not in oficio.texto
    # número SEI do nome do arquivo não vaza para PDF com vários documentos
    certidao = [d for d in res_zip.documentos if "CERTIDÃO" in (d.titulo or "")][0]
    assert certidao.numero_sei is None
    assert any("arquivo.xyz" in a for a in res_zip.avisos)
    proposta = [d for d in res_zip.documentos if d.origem.endswith(".docx")][0]
    assert proposta.numero_sei == "1234582"
    assert "| Reagente | R$ 125,00 |" in proposta.texto


def test_zip_nome_sem_flag_utf8(tmp_path):
    # ZIP gerado no Windows/PHP: nome em cp1252 sem a flag UTF-8 (bit 11)
    nome = "Relatório.txt".encode("cp1252")
    marcador = b"X" * (len(nome) - 4) + b".txt"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(marcador.decode(), "Conteúdo do relatório")
    p = tmp_path / "x.zip"
    p.write_bytes(buf.getvalue().replace(marcador, nome))
    res = converter(p)
    assert res.documentos[0].origem == "Relatório.txt"
    assert res.documentos[0].texto == "Conteúdo do relatório"


# --- saídas e CLI -------------------------------------------------------------

def test_saidas(res_zip, tmp_path):
    dados = json.loads(para_json(res_zip))
    assert dados["processo"] == PROCESSO
    assert dados["documentos"][0]["assinaturas"][0]["nome"] == "Maria da Silva Souza"
    md = para_markdown(res_zip)
    assert md.startswith("---\n") and "## Índice" in md
    arquivos = salvar(res_zip, tmp_path, ("md", "json"))
    assert sorted(a.name for a in arquivos) == ["processo.json", "processo.md"]


def test_cli(pasta, tmp_path, capsys):
    assert cli_main([str(pasta), "-o", str(tmp_path), "-f", "json", "-q", "--sem-ocr"]) == 0
    # PDF e ZIP com o mesmo nome não se sobrescrevem
    assert sorted(p.name for p in tmp_path.iterdir()) == ["processo_pdf.json", "processo_zip.json"]
    assert cli_main([str(tmp_path / "nao_existe.pdf"), "-q"]) == 1


def test_cancelar(pasta):
    ev = threading.Event()
    ev.set()
    with pytest.raises(Cancelado):
        converter(pasta / "processo.pdf", cancelar=ev)
