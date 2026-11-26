"""Importa contatos de qualquer país de um CSV para a base do agente, aplicando as regras de cada país.

Colunas: empresa, email, pais, segmento, site, fonte, consentimento, idioma (opcional)
 - pais: código de 2 letras (DE, JP, MX...) ou o nome do país em português, inglês, espanhol, alemão ou francês.
 - segmento: uma chave do empresa.json (vazio = segmento padrão).
 - fonte: ONDE você achou o contato (lista de expositores de feira, associação, site da empresa...). Obrigatória:
   é o registro que justifica o contato (LGPD/GDPR).
 - consentimento: 'sim' só se a empresa/pessoa autorizou receber contato. Obrigatório nos países restritos (paises.py).
 - idioma: força o idioma do e-mail (ex.: 'es'); vazio = idioma do país.
Regras aplicadas (conservadoras; ajustáveis, veja paises.py):
 - e-mails gratuitos (gmail, hotmail...) são descartados;
 - país bloqueado (sanções) é descartado sempre;
 - país restrito entra só com consentimento=sim;
 - UE/EEE/Reino Unido: só endereços de função (info@, sales@, purchasing@...), exceto com consentimento=sim.
"""
import csv
import hashlib
from collections import Counter
from pathlib import Path

from . import config, estado, idiomas, paises
from .coleta import EMAIL_RE, GRATUITOS, adicionar, e_generico
from .segmentos import PADRAO, SEGMENTOS, idioma_do_contato

SIM = ("sim", "s", "yes", "y", "ja", "oui", "si", "sí", "true", "1")


def executar(caminho: str) -> None:
    arq = Path(caminho)
    if not arq.exists():
        raise SystemExit(f"Arquivo não encontrado: {caminho}. Veja o modelo em prospeccao/importar/modelo-contatos.csv")
    crm = estado.carregar()
    cont, por_pais = Counter(), Counter()
    with arq.open(encoding="utf-8-sig", newline="") as f:
        amostra = f.read(2048)
        f.seek(0)
        sep = ";" if amostra.count(";") > amostra.count(",") else ","
        for lin in csv.DictReader(f, delimiter=sep):
            lin = {(k or "").strip().lower(): (v or "").strip() for k, v in lin.items()}
            email = (lin.get("email") or "").lower().rstrip(".")
            if not EMAIL_RE.fullmatch(email):
                cont["email_invalido"] += 1
                continue
            if email.split("@")[1] in GRATUITOS:
                cont["email_gratuito"] += 1
                continue
            if not lin.get("fonte"):
                cont["sem_fonte"] += 1
                continue
            cod = paises.normalizar(lin.get("pais", "") or "BR")
            if not cod:
                cont["pais_desconhecido"] += 1
                continue
            consentimento = lin.get("consentimento", "").lower() in SIM
            pol = paises.politica(cod)
            if pol == "bloqueado":
                cont["pais_bloqueado"] += 1
                continue
            if pol == "restrito" and not consentimento:
                cont["pais_exige_consentimento"] += 1
                continue
            if not consentimento and (paises.exige_generico(cod) or config.SOMENTE_EMAIL_GENERICO) and not e_generico(email):
                cont["europa_so_endereco_de_funcao"] += 1
                continue
            seg = lin.get("segmento") if lin.get("segmento") in SEGMENTOS else PADRAO
            if lin.get("segmento") and lin["segmento"] not in SEGMENTOS:
                cont["segmento_desconhecido_usou_padrao"] += 1
            idc = "imp-" + hashlib.sha1(email.encode()).hexdigest()[:12]
            c = {"pais": cod, "site": lin.get("site", ""), "origem": lin["fonte"][:160], "consentimento": consentimento}
            if idiomas.conhecido(lin.get("idioma")):
                c["idioma"] = lin["idioma"]
            if adicionar(crm, idc, email, lin.get("empresa", ""), seg, "importado", **c):
                cont["importados"] += 1
                por_pais[cod] += 1
            else:
                cont["duplicado_ou_bloqueado"] += 1
    estado.evento(crm, "importacao", "", f"{cont['importados']} novos")
    estado.salvar(crm)
    ativos = [c for c in crm["contatos"].values() if c["status"] in estado.STATUS_ATIVOS]
    br = sum(1 for c in ativos if paises.codigo_do_contato(c) == "BR")
    print("Importação concluída:")
    for k, v in cont.items():
        print(f"  {k}: {v}")
    if por_pais:
        print("  novos por país: " + ", ".join(f"{paises.nome(k)} {v}" for k, v in por_pais.most_common()))
    if ativos:
        print(f"Base ativa: {len(ativos)} contatos em {len({paises.codigo_do_contato(c) for c in ativos})} países — "
              f"Brasil {br} ({br / len(ativos):.0%}) | exterior {len(ativos) - br} (meta de Brasil: {config.PROPORCAO_BRASIL:.0%}).")
