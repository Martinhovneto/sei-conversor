"""Checagens do pacote MSIX que dá para fazer fora do Windows (manifesto e logos)."""

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
MSIX = RAIZ / "packaging" / "msix"
NS = {
    "m": "http://schemas.microsoft.com/appx/manifest/foundation/windows10",
    "uap": "http://schemas.microsoft.com/appx/manifest/uap/windows10",
    "uap5": "http://schemas.microsoft.com/appx/manifest/uap/windows10/5",
}


def _preencher(**valores) -> str:
    xml = (MSIX / "AppxManifest.xml.in").read_text(encoding="utf-8")
    for k, v in valores.items():
        xml = xml.replace(f"@{k}@", v)
    return xml


def test_manifesto_placeholders_e_xml_valido():
    modelo = (MSIX / "AppxManifest.xml.in").read_text(encoding="utf-8")
    assert set(re.findall(r"@([A-Z_]+)@", modelo)) == {
        "IDENTITY_NAME", "PUBLISHER", "VERSION", "PUBLISHER_DISPLAY_NAME", "DISPLAY_NAME"}
    raiz = ET.fromstring(_preencher(IDENTITY_NAME="Empresa.SEIConversor", PUBLISHER="CN=ABC", VERSION="1.0.0.0",
                                    PUBLISHER_DISPLAY_NAME="Empresa", DISPLAY_NAME="Conversor"))
    ident = raiz.find("m:Identity", NS)
    assert ident.get("Version") == "1.0.0.0" and ident.get("ProcessorArchitecture") == "x64"
    apps = raiz.findall("m:Applications/m:Application", NS)
    assert [a.get("Executable") for a in apps] == ["SEI Conversor.exe", "sei-conversor.exe"]
    assert all(a.get("EntryPoint") == "Windows.FullTrustApplication" for a in apps)
    alias = raiz.find(".//uap5:ExecutionAlias", NS)
    assert alias is not None and alias.get("Alias") == "sei-conversor.exe"


def test_executaveis_do_manifesto_batem_com_o_spec():
    spec = (RAIZ / "packaging" / "sei_conversor.spec").read_text(encoding="utf-8")
    assert 'name="SEI Conversor"' in spec and 'name="sei-conversor"' in spec


def test_logos_gerados(tmp_path):
    pytest.importorskip("PIL")
    sys.path.insert(0, str(MSIX))
    try:
        import gerar_assets
    finally:
        sys.path.pop(0)
    gerar_assets.main(str(RAIZ / "sei_conversor" / "recursos" / "icone.png"), str(tmp_path / "Assets"), str(tmp_path / "loja"))
    gerados = {p.name for p in (tmp_path / "Assets").iterdir()}
    assert len(gerados) == 71
    raiz = ET.fromstring(_preencher(IDENTITY_NAME="A.B", PUBLISHER="CN=A", VERSION="1.0.0.0",
                                    PUBLISHER_DISPLAY_NAME="A", DISPLAY_NAME="A"))
    citados = {v for el in raiz.iter() for v in el.attrib.values() if v.startswith("Assets\\")}
    citados |= {el.text for el in raiz.iter() if el.text and el.text.startswith("Assets\\")}
    for c in citados:
        assert c.split("\\", 1)[1] in gerados, c
    assert (tmp_path / "loja" / "icone-loja-300.png").exists()


def test_scripts_powershell_com_bom():
    # Windows PowerShell 5.1 lê .ps1 sem BOM como ANSI: "—" vira aspas e quebra o script.
    for ps1 in MSIX.glob("*.ps1"):
        assert ps1.read_bytes().startswith(b"\xef\xbb\xbf"), ps1.name
