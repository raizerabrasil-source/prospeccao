"""Escolhe a arte (banner) de cada bloco de 30 primeiros e-mails.

Arquivos em prospeccao/artes/: bloco-01-pt.png, bloco-01-en.png, bloco-02-pt.png ...
O bloco 1 usa a arte 01, o bloco 2 a arte 02 e assim por diante; acabando as artes, volta para a 01.
Para trocar por artes da sua marca, substitua os arquivos (PNG, 1200x600, até ~150 KB) mantendo os nomes.
"""
from pathlib import Path

from . import config


def bloco_de(enviados_iniciais: int) -> int:
    """Número do bloco (1, 2, 3...) do próximo primeiro e-mail."""
    return enviados_iniciais // max(1, config.TAMANHO_BLOCO) + 1


def escolher(bloco: int, idioma: str) -> Path | None:
    """Arte do bloco no idioma do contato; sem arte nesse idioma, usa a versão em inglês (nunca a de outro idioma)."""
    artes = []
    for cand in (idioma, idioma.split("-")[0], "en"):
        artes = sorted(config.ARTES_DIR.glob(f"*-{cand}.png"))
        if artes:
            break
    artes = artes or sorted(config.ARTES_DIR.glob("*.png"))
    return artes[(bloco - 1) % len(artes)] if artes else None
