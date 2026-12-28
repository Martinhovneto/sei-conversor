# -*- mode: python ; coding: utf-8 -*-
# Gera "dist/SEI Conversor/" com dois executáveis que compartilham as bibliotecas:
#   - "SEI Conversor" (janela)  - sei-conversor (linha de comando)
# No macOS também gera "dist/SEI Conversor.app".
import sys
from pathlib import Path

RAIZ = Path(SPECPATH).parent
sys.path.insert(0, str(RAIZ))
from sei_conversor import __version__  # noqa: E402

RECURSOS = RAIZ / "sei_conversor" / "recursos"
ICONE = str(RECURSOS / ("icone.ico" if sys.platform == "win32" else "icone.png"))

a = Analysis(
    [str(RAIZ / "packaging" / "entrada_gui.py"), str(RAIZ / "packaging" / "entrada_cli.py")],
    pathex=[str(RAIZ)],
    datas=[(str(RECURSOS), "sei_conversor/recursos")],
    hiddenimports=["markdownify", "bs4"],
    # Nada disso é usado; evita que entre no instalador por import opcional.
    excludes=["pymupdf.layout", "pymupdf_layout", "pymupdf4llm", "onnxruntime", "numpy", "networkx",
              "PIL", "matplotlib", "pandas", "pytest", "IPython", "lxml", "html5lib", "tiktoken", "jsonschema"],
    noarchive=False,
)
pyz = PYZ(a.pure)

def _scripts(sem):
    return [s for s in a.scripts if s[0] != sem]

exe_gui = EXE(
    pyz, _scripts("entrada_cli"), [],
    exclude_binaries=True, name="SEI Conversor", console=False, icon=ICONE,
    upx=False, argv_emulation=False,
)
exe_cli = EXE(
    pyz, _scripts("entrada_gui"), [],
    exclude_binaries=True, name="sei-conversor", console=True, icon=ICONE,
    upx=False,
)
coll = COLLECT(exe_gui, exe_cli, a.binaries, a.datas, upx=False, name="SEI Conversor")

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="SEI Conversor.app",
        icon=ICONE,
        bundle_identifier="io.github.martinhovneto.seiconversor",
        version=__version__,
        info_plist={
            "CFBundleName": "SEI Conversor",
            "CFBundleDisplayName": "SEI Conversor",
            "CFBundleShortVersionString": __version__,
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "11.0",
            "CFBundleDocumentTypes": [
                {"CFBundleTypeName": "PDF", "CFBundleTypeRole": "Viewer", "LSHandlerRank": "Alternate",
                 "LSItemContentTypes": ["com.adobe.pdf"]},
                {"CFBundleTypeName": "ZIP", "CFBundleTypeRole": "Viewer", "LSHandlerRank": "Alternate",
                 "LSItemContentTypes": ["public.zip-archive"]},
            ],
        },
    )
