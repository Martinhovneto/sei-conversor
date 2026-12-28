"""Gera os logos do MSIX (pasta Assets) a partir de sei_conversor/recursos/icone.png.

Uso: python packaging/msix/gerar_assets.py sei_conversor/recursos/icone.png <pasta>/Assets [<pasta_loja>]
Tamanhos: tabela "How icon sizes relate to the MSIX manifest" e lista "App icon" de
https://learn.microsoft.com/en-us/windows/apps/design/iconography/app-icon-construction
O arquivo sem qualificador vale como 100% (o WACK trata "sem Scale nem TargetSize" como Scale-100).
"""
import sys
from pathlib import Path

from PIL import Image

LIMITE_BYTES = 204_800  # WACK: "The image file {filename} must be smaller than 204800 bytes."
FRACAO_TILE = 0.6       # quanto do lado menor o ícone ocupa nos tiles (escolha de design, não regra)

# nome -> (ícone ocupa a tela toda?, {sufixo: (largura, altura)})
LOGOS = {
    "Square44x44Logo": (True, {"": (44, 44), ".scale-125": (55, 55), ".scale-150": (66, 66),
                               ".scale-200": (88, 88), ".scale-400": (176, 176)}),
    "StoreLogo": (True, {"": (50, 50), ".scale-125": (63, 63), ".scale-150": (75, 75),
                         ".scale-200": (100, 100), ".scale-400": (200, 200)}),
    "Square71x71Logo": (False, {"": (71, 71), ".scale-125": (89, 89), ".scale-150": (107, 107),
                                ".scale-200": (142, 142), ".scale-400": (284, 284)}),
    "Square150x150Logo": (False, {"": (150, 150), ".scale-125": (188, 188), ".scale-150": (225, 225),
                                  ".scale-200": (300, 300), ".scale-400": (600, 600)}),
    "Wide310x150Logo": (False, {"": (310, 150), ".scale-125": (388, 188), ".scale-150": (465, 225),
                                ".scale-200": (620, 300), ".scale-400": (1240, 600)}),
    # scale-400 (1240 px) omitido: o ícone teria de ser ampliado além dos 512 px do PNG de origem.
    "Square310x310Logo": (False, {"": (310, 310), ".scale-125": (388, 388), ".scale-150": (465, 465),
                                  ".scale-200": (620, 620)}),
}
TARGETSIZES = (16, 20, 24, 30, 32, 36, 40, 48, 60, 64, 72, 80, 96, 256)
ALTFORMS = ("", "_altform-unplated", "_altform-lightunplated")


def compor(icone: Image.Image, w: int, h: int, cheio: bool) -> Image.Image:
    lado = min(w, h) if cheio else round(min(w, h) * FRACAO_TILE)
    if lado > icone.width:
        raise SystemExit(f"{w}x{h} ampliaria o ícone de {icone.width}px")
    tela = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    tela.alpha_composite(icone.resize((lado, lado), Image.LANCZOS), ((w - lado) // 2, (h - lado) // 2))
    return tela


def main(origem: str, destino: str, loja: str | None = None) -> None:
    icone = Image.open(origem).convert("RGBA")
    pasta = Path(destino)
    pasta.mkdir(parents=True, exist_ok=True)
    esperado: dict[Path, tuple[int, int]] = {}
    for nome, (cheio, variantes) in LOGOS.items():
        for sufixo, (w, h) in variantes.items():
            p = pasta / f"{nome}{sufixo}.png"
            compor(icone, w, h, cheio).save(p, optimize=True)
            esperado[p] = (w, h)
    for t in TARGETSIZES:
        img = compor(icone, t, t, True)
        for alt in ALTFORMS:
            p = pasta / f"Square44x44Logo.targetsize-{t}{alt}.png"
            img.save(p, optimize=True)
            esperado[p] = (t, t)
    if loja:  # "1:1 App tile icon (300 x 300)" do Partner Center: fica FORA do pacote
        Path(loja).mkdir(parents=True, exist_ok=True)
        compor(icone, 300, 300, True).save(Path(loja) / "icone-loja-300.png", optimize=True)
    for p, tam in esperado.items():
        with Image.open(p) as im:
            assert im.size == tam, (p, im.size, tam)
        assert p.stat().st_size < LIMITE_BYTES, (p, p.stat().st_size)
        assert p.name.isascii()
    print(f"{len(esperado)} imagens em {pasta} (maior: {max(p.stat().st_size for p in esperado)} bytes)")


if __name__ == "__main__":
    main(*sys.argv[1:4])
