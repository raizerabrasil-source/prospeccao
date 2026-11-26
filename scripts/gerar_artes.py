"""Gera as artes (banners 1200x600) de cada bloco de 30 e-mails em prospeccao/artes/.
Uso: python3 scripts/gerar_artes.py   (precisa do Pillow: pip install pillow)
São artes TIPOGRÁFICAS de partida, sem logotipo. Para usar as artes da sua marca, substitua os PNGs mantendo os nomes
(bloco-01-pt.png, bloco-01-en.png ...). Mantenha cada arquivo abaixo de ~150 KB para não pesar no e-mail."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SAIDA = Path(__file__).resolve().parent.parent / "prospeccao" / "artes"
FONTE_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONTE_R = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
W, H = 1200, 600

# (arquivo, cor topo, cor base, cor destaque, título pt, título en, subtítulo pt, subtítulo en)
ARTES = [
    ("bloco-01", "#14532d", "#166534", "#fde68a", "Do Brasil para o seu portfólio", "From Brazil to your portfolio",
     "Café · Cacau · Açaí · Castanha-do-Pará · Guaraná", "Coffee · Cocoa · Açaí · Brazil Nuts · Guaraná"),
    ("bloco-02", "#3b2314", "#6f4e37", "#f3d9b1", "Café do Brasil", "Brazilian Coffee",
     "Fornecimento direto da origem", "Direct supply from origin"),
    ("bloco-03", "#3e2723", "#6d4c41", "#f5c9a1", "Amêndoas de Cacau do Brasil", "Brazilian Cocoa Beans",
     "Matéria-prima brasileira para a sua linha", "Brazilian raw material for your range"),
    ("bloco-04", "#3b0f5c", "#7b2d8e", "#f3d0ff", "Açaí do Brasil", "Açaí from Brazil",
     "Fichas técnicas e amostras sob consulta", "Spec sheets and samples on request"),
    ("bloco-05", "#4a3b1f", "#8a6d3b", "#fbe9b7", "Castanha-do-Pará", "Brazil Nuts",
     "Origem brasileira, fornecimento sob cotação", "Brazilian origin, supply on quotation"),
    ("bloco-06", "#7f1d1d", "#2e6b3a", "#fef3c7", "Guaraná do Brasil", "Guaraná from Brazil",
     "Ingrediente brasileiro para a sua operação", "Brazilian ingredient for your operation"),
]
RODAPE = {"pt": "Fichas técnicas, amostras e cotação personalizada", "en": "Spec sheets, samples and a tailored quotation"}


def gradiente(c1: str, c2: str) -> Image.Image:
    a = tuple(int(c1[i:i + 2], 16) for i in (1, 3, 5))
    b = tuple(int(c2[i:i + 2], 16) for i in (1, 3, 5))
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for x in range(W):
        t = x / (W - 1)
        d.line([(x, 0), (x, H)], fill=tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3)))
    return img


def quebrar(d, texto, fonte, largura):
    linhas, atual = [], ""
    for p in texto.split():
        teste = (atual + " " + p).strip()
        if d.textlength(teste, font=fonte) <= largura:
            atual = teste
        else:
            linhas.append(atual)
            atual = p
    return linhas + [atual]


def desenhar(arq, c1, c2, dest, titulo, sub, idioma):
    img = gradiente(c1, c2)
    d = ImageDraw.Draw(img)
    d.rectangle([70, 90, 82, 330], fill=dest)                          # barra de destaque
    ft, fs, fr = (ImageFont.truetype(FONTE_B, 76), ImageFont.truetype(FONTE_R, 38), ImageFont.truetype(FONTE_B, 30))
    y = 90
    for l in quebrar(d, titulo, ft, 980):
        d.text((115, y), l, font=ft, fill="white")
        y += 92
    y += 14
    for l in quebrar(d, sub, fs, 980):
        d.text((115, y), l, font=fs, fill=dest)
        y += 52
    d.rectangle([0, H - 90, W, H], fill="#111111")
    d.text((115, H - 62), RODAPE[idioma], font=fr, fill="white")
    img.save(SAIDA / f"{arq}-{idioma}.png", optimize=True)


if __name__ == "__main__":
    SAIDA.mkdir(parents=True, exist_ok=True)
    for arq, c1, c2, dest, tpt, ten, spt, sen in ARTES:
        desenhar(arq, c1, c2, dest, tpt, spt, "pt")
        desenhar(arq, c1, c2, dest, ten, sen, "en")
    print("Artes geradas em", SAIDA)
