"""Fila de prospecção por pares de países.

Regra: o agente trabalha com DOIS países por vez. Para cada país coleta META_POR_PAIS (50) distribuidoras e importadores
com e-mail público. Só quando TODOS os contatos desse par já foram contatados (nenhum com status "novo") é que o par
seguinte é aberto e a coleta recomeça. Se um par demorar mais de FILA_DIAS_MAX dias, é dado como concluído.

Ordem dos países: empresa.json -> "ordem_paises" (lista), senão os "mercados" na ordem em que aparecem e, depois, todos os
demais países de regime "livre" em ordem alfabética. Países "restritos" (ex.: Alemanha, Japão) só entram pelo CSV, com consentimento.

Estado em crm["fila"] = {par, fase ("coletando"|"enviando"), desde, concluidos, historico}
"""
from datetime import timedelta

from . import config, estado, paises

POR_PAR = 2


def ordem() -> list[str]:
    emp = config.EMPRESA
    base = list(emp.get("ordem_paises") or []) or [c for c in (emp.get("mercados") or {}) if not c.startswith("_")]
    vistos, saida = set(), []
    resto = sorted(paises.NOMES, key=lambda c: paises.NOMES[c])
    for cod in base + resto:
        cod = paises.normalizar(cod) or str(cod).upper()
        if cod in vistos or cod == "BR" or cod not in paises.NOMES or paises.politica(cod) != "livre":
            continue
        vistos.add(cod)
        saida.append(cod)
    return saida


def estado_da_fila(crm: dict) -> dict:
    return crm.setdefault("fila", {"par": [], "fase": "nova", "desde": "", "concluidos": [], "historico": []})


def contatos_do_pais(crm: dict, cod: str) -> list[dict]:
    return [c for c in crm["contatos"].values() if paises.codigo_do_contato(c) == cod]


def pendentes_de_envio(crm: dict, par: list[str]) -> int:
    return sum(1 for cod in par for c in contatos_do_pais(crm, cod) if c["status"] == "novo")


def proximos(crm: dict, n: int = 4) -> list[str]:
    f = estado_da_fila(crm)
    feitos = set(f["concluidos"]) | set(f["par"])
    return [c for c in ordem() if c not in feitos][:n]


def avancar(crm: dict) -> dict:
    """Decide em que ponto a fila está e abre o próximo par só se a lista de envio do par atual acabou."""
    f = estado_da_fila(crm)
    if f["par"] and f["fase"] in ("coletando", "enviando"):
        parados = pendentes_de_envio(crm, f["par"])
        passou = bool(f["desde"]) and estado.agora() - estado.datetime.fromisoformat(f["desde"]) > timedelta(days=config.FILA_DIAS_MAX)
        if f["fase"] == "enviando" and (parados == 0 or passou):
            f["concluidos"] += [c for c in f["par"] if c not in f["concluidos"]]
            f["historico"].append({"par": f["par"], "fim": estado.iso(), "motivo": "prazo" if parados else "lista de envio concluída"})
            estado.evento(crm, "fila_par_concluido", detalhe=" + ".join(f["par"]) + (" (prazo)" if parados else ""))
            f["par"], f["fase"] = [], "nova"
        else:
            return f
    if f["fase"] == "nova" or not f["par"]:
        par = proximos(crm, POR_PAR)
        if not par:
            print("Fila: todos os países elegíveis já foram trabalhados.")
            return f
        f.update(par=par, fase="coletando", desde=estado.iso())
        estado.evento(crm, "fila_par_aberto", detalhe=" + ".join(par))
        print(f"Fila: novo par de países aberto: {' + '.join(paises.nome(c) for c in par)}.")
    return f


def resumo(crm: dict) -> dict:
    f = estado_da_fila(crm)
    por_pais = {}
    for cod in f["par"]:
        cs = contatos_do_pais(crm, cod)
        por_pais[cod] = {"coletados": len(cs), "meta": config.META_POR_PAIS,
                         "enviados": sum(1 for c in cs if c.get("enviados")), "pendentes": sum(1 for c in cs if c["status"] == "novo")}
    return {"par": f["par"], "fase": f["fase"], "desde": f["desde"], "meta": config.META_POR_PAIS, "por_pais": por_pais,
            "concluidos": f["concluidos"], "proximos": proximos(crm, 4), "pendentes_envio": pendentes_de_envio(crm, f["par"])}
