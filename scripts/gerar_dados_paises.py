"""Gera prospeccao/agente/dados_paises.json (lista ISO 3166 e fusos de cada país) a partir do tzdata do sistema.

Rode de novo só se quiser atualizar a lista:  python3 scripts/gerar_dados_paises.py
O agente lê o JSON pronto, então não depende de nenhum arquivo do sistema em tempo de execução
(só do banco de fusos horários, garantido pelo pacote `tzdata` do requirements.txt).
"""
import json
from pathlib import Path

TZ = Path("/usr/share/zoneinfo")
SAIDA = Path(__file__).resolve().parent.parent / "prospeccao" / "agente" / "dados_paises.json"


def linhas(nome: str):
    for l in (TZ / nome).read_text(encoding="utf-8").splitlines():
        if l and not l.startswith("#"):
            yield l.split("\t")


iso = {p[0]: p[1] for p in linhas("iso3166.tab") if len(p) >= 2}
zonas: dict[str, list[str]] = {}
for p in linhas("zone.tab"):
    if len(p) >= 3:
        zonas.setdefault(p[0], []).append(p[2])

# Kosovo não consta na ISO 3166 oficial, mas é usado por empresas e pelo Google Maps
iso.setdefault("XK", "Kosovo")
zonas.setdefault("XK", ["Europe/Belgrade"])

SAIDA.write_text(json.dumps({"iso": iso, "zonas": zonas}, ensure_ascii=False, sort_keys=True, indent=0), encoding="utf-8")
print(f"{len(iso)} países, {sum(len(v) for v in zonas.values())} fusos -> {SAIDA}")
