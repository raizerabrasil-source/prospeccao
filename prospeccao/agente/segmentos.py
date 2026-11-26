"""Segmentos de prospecção (lidos do empresa.json): o que buscar no Google, quais CNAEs puxar da Receita,
os produtos e o ângulo da conversa. Textos podem ser simples ou {"pt": "...", "en": "..."}."""
from . import config, idiomas, paises

SEGMENTOS = dict(config.EMPRESA.get("segmentos") or {"geral": {"nome": "Empresas", "buscas": [], "cnae": [], "angulo": ""}})
PADRAO = next(iter(SEGMENTOS))   # segmento usado quando o contato não tem um definido

def idioma_do_contato(c: dict) -> str:
    """Idioma do e-mail: o campo idioma do contato, se for conhecido; senão o idioma do país (en onde não há tradução)."""
    if idiomas.conhecido(c.get("idioma")):
        return c["idioma"]
    return paises.idioma_de(paises.codigo_do_contato(c))


def campo(chave: str, campo_: str, idioma: str = "pt") -> str:
    """Lê um campo do segmento (nome, angulo, produtos) já no idioma pedido."""
    seg = SEGMENTOS.get(chave or PADRAO, SEGMENTOS[PADRAO])
    return config.por_idioma(seg.get(campo_, ""), idioma)


def segmento_por_cnae(cnae: str) -> str | None:
    """Escolhe o segmento pelo CNAE principal (o prefixo mais específico vence)."""
    melhor, tam = None, 0
    for chave, s in SEGMENTOS.items():
        for p in s.get("cnae", []):
            p = str(p)
            if p and not p.startswith("[") and cnae.startswith(p) and len(p) > tam:
                melhor, tam = chave, len(p)
    return melhor
