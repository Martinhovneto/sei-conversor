"""Gera PDFs/ZIPs sintéticos no formato do SEI para os testes (e para o teste do instalador)."""

from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

import pymupdf

PROCESSO = "23000.012345/2024-97"
ASSINATURA = (
    "Documento assinado eletronicamente por Maria da Silva Souza, Coordenadora de Compras, em 05/03/2024, "
    "às 14:32, conforme horário oficial de Brasília, com fundamento no art. 6º, § 1º, do Decreto nº 8.539, "
    "de 8 de outubro de 2015."
)


def autenticidade(numero: str, crc: str) -> str:
    return (
        "A autenticidade deste documento pode ser conferida no site https://sei.exemplo.gov.br/sei/controlador_externo.php?"
        f"acao=documento_conferir&id_orgao_acesso_externo=0, informando o código verificador {numero} e o código CRC {crc}."
    )


def _pagina_impressa(doc, numero, tipo, pagina, total, corpo: list[tuple[str, str]], tabela=None):
    """Página no formato da impressão do navegador ("Imprimir" do SEI)."""
    pg = doc.new_page(width=595, height=842)
    pg.insert_text((30, 22), "05/03/2024, 15:00", fontsize=8)
    pg.insert_text((230, 22), f"SEI/EXEMPLO - {numero} - {tipo}", fontsize=8)
    pg.insert_text((30, 830), f"https://sei.exemplo.gov.br/sei/controlador.php?acao=documento_imprimir_web&id_documento={numero}", fontsize=7)
    pg.insert_text((545, 830), f"{pagina}/{total}", fontsize=8)
    y = 70
    for fonte, texto in corpo:
        r = pymupdf.Rect(60, y, 535, y + 400)
        sobra = pg.insert_textbox(r, texto, fontname=fonte, fontsize=11)
        y += (400 - sobra) + 14
    if tabela:
        linhas, cols = len(tabela), len(tabela[0])
        x0, larg, alt = 60, 475 / cols, 22
        for i, linha in enumerate(tabela):
            for j, cel in enumerate(linha):
                r = pymupdf.Rect(x0 + j * larg, y + i * alt, x0 + (j + 1) * larg, y + (i + 1) * alt)
                pg.draw_rect(r, color=(0, 0, 0), width=0.8)
                pg.insert_textbox(r + (4, 5, -4, 0), cel, fontname="helv", fontsize=9)
        y += linhas * alt + 14
    return pg


def pdf_processo() -> bytes:
    doc = pymupdf.open()
    # Documento 1: Despacho (2 páginas)
    _pagina_impressa(doc, "1234567", "Despacho", 1, 2, [
        ("hebo", "MINISTÉRIO DA EDUCAÇÃO"),
        ("hebo", "DESPACHO"),
        ("helv", f"Processo nº {PROCESSO}"),
        ("helv", "Interessado: Coordenação de Compras"),
        ("helv", "1. Encaminho os autos para análise da proposta de preços, conforme o Termo de Referência "
                 "(SEI nº 7654321), para manifestação no prazo de cinco dias úteis."),
    ])
    _pagina_impressa(doc, "1234567", "Despacho", 2, 2, [
        ("helv", ASSINATURA),
        ("helv", autenticidade("1234567", "A1B2C3D4")),
        ("helv", f"Referência: Processo nº {PROCESSO} SEI nº 1234567"),
    ])
    # Documento 2: Nota Técnica com tabela (1 página)
    _pagina_impressa(doc, "1234570", "Nota Técnica", 1, 1, [
        ("hebo", "NOTA TÉCNICA Nº 12/2024/CGCOMP"),
        ("helv", "2. Segue a tabela de preços consolidada:"),
    ], tabela=[["Item", "Descrição", "Qtd", "Valor (R$)"],
               ["1", "Reagente hematológico", "10", "1.250,00"],
               ["2", "Kit de coleta", "200", "3.400,00"]])
    pg = doc[-1]
    pg.insert_textbox(pymupdf.Rect(60, 400, 535, 700), ASSINATURA + "\n" + autenticidade("1234570", "0F0E0D0C"), fontsize=11)
    # Documento 3: externo digitalizado (imagem sem texto)
    src = pymupdf.open()
    p = src.new_page(width=595, height=842)
    p.insert_textbox(pymupdf.Rect(60, 80, 535, 400), "CERTIDÃO NEGATIVA DE DÉBITOS\n\nCertificamos que a empresa "
                     "Distribuidora Exemplo Ltda não possui débitos pendentes.", fontname="helv", fontsize=16)
    img = p.get_pixmap(dpi=150).tobytes("png")
    pg = doc.new_page(width=595, height=842)
    pg.insert_image(pg.rect, stream=img)
    return doc.tobytes()


NUP_JUNTADA = "23000.054321/2023-24"


def pdf_juntada() -> bytes:
    """"PDF do processo" gerado pelo SEI: cada página tem o carimbo "Título (nº) SEI NUP / pg. N"."""
    doc = pymupdf.open()

    def pagina(carimbo: str, corpo: list[tuple[str, str]]):
        pg = doc.new_page(width=595, height=842)
        pg.insert_text((60, 828), carimbo, fontsize=7)
        y = 70
        for fonte, texto in corpo:
            sobra = pg.insert_textbox(pymupdf.Rect(60, y, 535, y + 500), texto, fontname=fonte, fontsize=11)
            y += (500 - sobra) + 14

    pagina(f"Despacho DI (1234599) SEI {NUP_JUNTADA} / pg. 1", [
        ("hebo", "DESPACHO"), ("helv", f"Processo nº {NUP_JUNTADA}"), ("helv", "A DC (de ordem),"),
        ("helv", "Encaminho a Nota Técnica (1234600) para deliberação."),
        ("helv", ASSINATURA), ("helv", autenticidade("1234599", "AAAA1111"))])
    pagina(f"Nota Técnica 5 (1234600) SEI {NUP_JUNTADA} / pg. 2", [
        ("hebo", "NOTA TÉCNICA Nº 5/2023/DI"), ("helv", "1. OBJETO"),
        ("helv", "Análise do Pregão Eletrônico nº 12/2023 e do contrato com a empresa EXEMPLO LTDA, "
                 "CNPJ 11.222.333/0001-81, conforme a Lei nº 14.133/2021 e a")])
    pagina(f"Nota Técnica 5 (1234600) SEI {NUP_JUNTADA} / pg. 3", [
        ("helv", "continuação da análise iniciada na página anterior."),
        ("helv", ASSINATURA), ("helv", autenticidade("1234600", "BBBB2222"))])
    pagina(f"Ofício 9 (1234610) SEI {NUP_JUNTADA} / pg. 4", [
        ("helv", "Ofício nº 9/2023/DG"), ("helv", "Contato do fiscal: (61) 99876-5432, CPF 529.982.247-25."),
        ("helv", ASSINATURA), ("helv", autenticidade("1234610", "CCCC3333"))])
    return doc.tobytes()


def html_sei(numero: str, crc: str) -> bytes:
    html = f"""<html><head><meta http-equiv="Content-Type" content="text/html; charset=iso-8859-1">
<title>SEI/EXEMPLO - {numero} - Ofício</title><style>p {{ margin: 0 }}</style></head><body>
<p><b>MINISTÉRIO DA EDUCAÇÃO</b></p>
<p>Ofício nº 45/2024/CGCOMP</p>
<p>Ao Senhor Representante da Distribuidora Exemplo Ltda.</p>
<p>Assunto: Convocação para assinatura da ata de registro de preços - Processo nº {PROCESSO}.</p>
<table><tr><td>Item</td><td>Valor</td></tr><tr><td>Reagente</td><td>R$ 1.250,00</td></tr></table>
<p>Atenciosamente,</p>
<table><tr><td><img src="assinatura.png"></td><td><p>{ASSINATURA}</p></td></tr></table>
<p>{autenticidade(numero, crc)}</p>
<p>Referência: Processo nº {PROCESSO} SEI nº {numero}</p>
</body></html>"""
    return html.encode("iso-8859-1")


def docx_simples() -> bytes:
    """DOCX mínimo (parágrafo + tabela), como um anexo em Word dentro do ZIP do SEI."""
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    corpo = (
        "<w:p><w:r><w:t>Proposta comercial: validade de 60 dias.</w:t></w:r></w:p>"
        "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Item</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Preço</w:t></w:r></w:p></w:tc></w:tr>"
        "<w:tr><w:tc><w:p><w:r><w:t>Reagente</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>R$ 125,00</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr("word/document.xml", f'<?xml version="1.0" encoding="UTF-8"?><w:document {w}><w:body>{corpo}</w:body></w:document>')
    return buf.getvalue()


def zip_processo() -> bytes:
    buf = io.BytesIO()
    interno = io.BytesIO()
    with zipfile.ZipFile(interno, "w") as z:
        z.writestr("anexo.txt", "Planilha de custos\n\nTotal: R$ 4.650,00")
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("1234580 - Ofício.html", html_sei("1234580", "ABCDEF12"))
        z.writestr("1234581 - Processo.pdf", pdf_processo())
        z.writestr("anexos.zip", interno.getvalue())
        z.writestr("1234582 - Proposta.docx", docx_simples())
        z.writestr("__MACOSX/._lixo", b"x")
        z.writestr("arquivo.xyz", b"formato desconhecido")
    return buf.getvalue()


if __name__ == "__main__":  # python tests/amostras.py PASTA
    pasta = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "processo.pdf").write_bytes(pdf_processo())
    (pasta / "processo.zip").write_bytes(zip_processo())
    print(pasta / "processo.pdf", pasta / "processo.zip")
