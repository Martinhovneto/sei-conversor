"""Gera sei_conversor/recursos/icone.png e icone.ico (rodar só quando mudar o ícone)."""

from pathlib import Path

import pymupdf
from PIL import Image

RECURSOS = Path(__file__).resolve().parent.parent / "sei_conversor" / "recursos"
T = 256

doc = pymupdf.open()
pg = doc.new_page(width=T, height=T)
azul, branco, amarelo = (0.07, 0.30, 0.62), (1, 1, 1), (1.0, 0.78, 0.18)
pg.draw_rect(pymupdf.Rect(8, 8, T - 8, T - 8), color=None, fill=azul, radius=0.18)
# folha
folha = pymupdf.Rect(58, 36, 198, 220)
pg.draw_rect(folha, color=None, fill=branco, radius=0.06)
for i, y in enumerate(range(128, 206, 18)):
    pg.draw_line((78, y), (178 if i % 2 == 0 else 150, y), color=(0.55, 0.62, 0.72), width=7)
fonte = pymupdf.Font("hebo")
larg = fonte.text_length("SEI", fontsize=50)
pg.insert_text((128 - larg / 2, 104), "SEI", fontname="hebo", fontsize=50, color=azul)
# selo "MD"
pg.draw_circle((190, 196), 40, color=None, fill=amarelo)
larg = fonte.text_length("MD", fontsize=28)
pg.insert_text((190 - larg / 2, 206), "MD", fontname="hebo", fontsize=28, color=azul)
pix = pg.get_pixmap(dpi=72 * 4, alpha=True)  # 1024 px
png = RECURSOS / "icone.png"
pix.save(str(png))
img = Image.open(png)
img.resize((512, 512), Image.LANCZOS).save(png)
img.save(RECURSOS / "icone.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("ok", png)
