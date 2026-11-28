"""Configurações do agente de prospecção (lidas dos segredos e variáveis do GitHub)."""
import json
import os
from pathlib import Path

for _n in ("ANTHROPIC_API_KEY", "GOOGLE_MAPS_KEY", "SMTP_SENHA", "PAINEL_SENHA"):
    if os.getenv(_n):
        os.environ[_n] = os.environ[_n].strip().strip('"').strip("'")

RAIZ = Path(__file__).resolve().parent.parent


def por_idioma(valor, idioma: str = "pt") -> str:
    """Campos do empresa.json podem ser texto simples ou {"pt": "...", "en": "...", "de": "..."}.
    Ordem de busca: idioma exato, idioma base (pt-PT -> pt), inglês (exceto para português) e português."""
    if isinstance(valor, dict):
        ordem = [idioma, idioma.split("-")[0]] + ([] if idioma.startswith("pt") else ["en"]) + ["pt"]
        for k in ordem:
            if valor.get(k):
                return str(valor[k]).strip()
        return str(next(iter(valor.values()), "")).strip()
    return str(valor or "").strip()

MARCA = (RAIZ / "marca.md").read_text(encoding="utf-8")
# Dados da empresa (preencha prospeccao/empresa.json)
EMPRESA = json.loads((RAIZ / "empresa.json").read_text(encoding="utf-8"))
NOME = EMPRESA.get("nome", "Empresa")
SEGMENTO = por_idioma(EMPRESA.get("segmento", ""), "en")      # usado nas instruções (em inglês) enviadas ao Claude
PRODUTOS = EMPRESA.get("produtos", "")
ASSISTENTE = EMPRESA.get("assistente_nome") or "Assistente"
SIMULAR = (os.getenv("SIMULAR") or "0") == "1"

# Claude
ANTHROPIC_API_KEY = (os.getenv("ANTHROPIC_API_KEY") or "")
MODELO_CRIATIVO = (os.getenv("MODELO_CRIATIVO") or "claude-sonnet-5-5")
MODELO_RAPIDO = (os.getenv("MODELO_RAPIDO") or "claude-haiku-5-5")

# Coleta
GOOGLE_MAPS_KEY = (os.getenv("GOOGLE_MAPS_KEY") or "")
BUSCAS_GOOGLE_POR_MES = int((os.getenv("BUSCAS_GOOGLE_POR_MES") or "900"))   # cota grátis: 1.000/mês
CIDADE = (os.getenv("CIDADE") or EMPRESA.get("cidade", ""))
UF = (os.getenv("UF") or EMPRESA.get("uf", ""))
MUNICIPIO_RECEITA = (os.getenv("MUNICIPIO_RECEITA") or str(EMPRESA.get("municipio_receita", "")))   # código da Receita (TOM)
# Abrangência da coleta de CNPJ no Brasil: "nacional", uma lista de UFs (["SP","MG"]) ou "municipio" (só o código acima)
CNPJ_ABRANGENCIA = EMPRESA.get("cnpj_abrangencia") or "municipio"
if os.getenv("CNPJ_ABRANGENCIA"):
    CNPJ_ABRANGENCIA = os.getenv("CNPJ_ABRANGENCIA")
RECEITA_BASE = (os.getenv("RECEITA_BASE") or "https://arquivos.receitafederal.gov.br/public.php/webdav")
RECEITA_TOKEN = (os.getenv("RECEITA_TOKEN") or "YggdBLfdninEJX9")   # compartilhamento público da Receita (WebDAV)

# E-mail (preenchidos quando o domínio e a caixa de e-mail existirem)
EMAIL_REMETENTE = (os.getenv("EMAIL_REMETENTE") or EMPRESA.get("email_remetente", ""))
NOME_REMETENTE = (os.getenv("NOME_REMETENTE") or f"{ASSISTENTE} | {NOME}")
SMTP_HOST = (os.getenv("SMTP_HOST") or "smtp.hostinger.com")
SMTP_PORTA = int((os.getenv("SMTP_PORTA") or "465"))
IMAP_HOST = (os.getenv("IMAP_HOST") or "imap.hostinger.com")
IMAP_PORTA = int((os.getenv("IMAP_PORTA") or "993"))
SMTP_USUARIO = os.getenv("SMTP_USUARIO") or EMAIL_REMETENTE
SMTP_SENHA = (os.getenv("SMTP_SENHA") or "")

# Ritmo e regras
# Assunto do primeiro e-mail (variável ASSUNTO_EMAIL no GitHub para trocar sem mexer no código)
def assunto_inicial(idioma: str = "pt", estrito: bool = False) -> str | None:
    """Assunto fixo do 1º e-mail no idioma do contato (empresa.json: texto ou {"pt":..., "en":..., "de":...}).
    estrito=True devolve None quando o idioma não tem assunto fixo (o assunto então é o que o Claude escreveu)."""
    if os.getenv("ASSUNTO_EMAIL"):
        return os.getenv("ASSUNTO_EMAIL").strip()
    v = EMPRESA.get("assunto_email")
    if isinstance(v, dict):
        for k in (idioma, idioma.split("-")[0]):
            if v.get(k):
                return str(v[k]).strip()
        if estrito:
            return None
    return por_idioma(v, idioma) or f"Uma ideia para a sua empresa - {NOME}"


ASSUNTO_EMAIL = assunto_inicial("pt")
LIMITE_DIA = int((os.getenv("LIMITE_DIA") or "30"))                    # teto diário (a meta é de 20 a 30 por dia)
LIMITE_MIN = int((os.getenv("LIMITE_MIN") or "20"))                    # piso do aquecimento: começa em 20 e sobe até LIMITE_DIA
META_POR_PAIS = int((os.getenv("META_POR_PAIS") or "50"))              # distribuidoras/importadores coletados por país
FILA_DIAS_MAX = int((os.getenv("FILA_DIAS_MAX") or "21"))              # um par de países que não termina em 21 dias é dado como concluído
PROPORCAO_BRASIL = float(os.getenv("PROPORCAO_BRASIL") or "0.2")      # 20% da base/envios: empresas brasileiras (e-mail em português)
TAMANHO_BLOCO = int(os.getenv("TAMANHO_BLOCO") or "30")               # uma arte nova a cada bloco de 30 primeiros e-mails
# Regras por país (bloqueados, restritos, só e-mail de função na Europa, janela de horário): veja paises.py.
LOTE_RODADA = int((os.getenv("LOTE_RODADA") or "5"))                   # e-mails por rodada (o agente roda de hora em hora)
INTERVALO_MIN_RODADA = int((os.getenv("INTERVALO_MIN_RODADA") or "40"))   # minutos mínimos entre duas rodadas de envio
SOMENTE_EMAIL_GENERICO = (os.getenv("SOMENTE_EMAIL_GENERICO") or "0") == "1"   # 1 = só info@, sales@, compras@ etc. (menos dado pessoal)
DIAS_FOLLOWUP = [3, 7]                    # 1º e 2º lembrete, em dias corridos após o envio anterior
LINK_AGENDA = (os.getenv("LINK_AGENDA") or EMPRESA.get("link_agenda", ""))  # link do Google Agenda / Cal.com para marcar reunião
LINK_SITE = (os.getenv("LINK_SITE") or EMPRESA.get("site", ""))
WHATSAPP = EMPRESA.get("whatsapp_legivel", "")
LINK_WHATSAPP = "https://wa.me/" + "".join(ch for ch in str(EMPRESA.get("whatsapp_numero", "")) if ch.isdigit())
RODAPE_EMPRESA = (os.getenv("RODAPE_EMPRESA") or EMPRESA.get("rodape", ""))
PALAVRAS_RESERVA = [p.strip().lower() for p in os.getenv(
    "PALAVRAS_RESERVA", "nova reserva,novo agendamento,agendamento:,novo evento,new booking,new event,agendamento confirmado,reserva confirmada,booked,compromisso reservado,compromisso agendado,appointment booked,appointment confirmed,new appointment").split(",")]
ARTES_DIR = RAIZ / "artes"

# Dados (branch "dados", pasta prospeccao/)
DADOS_DIR = Path(os.getenv("DADOS_DIR", RAIZ / "dados-local"))
PASTA = DADOS_DIR / "prospeccao"


def campos_pendentes() -> list[str]:
    """Campos do empresa.json e do marca.md que ainda estão com [colchetes] do modelo."""
    def _tem_colchete(v) -> bool:
        if isinstance(v, str):
            return "[" in v
        if isinstance(v, dict):
            return any(_tem_colchete(x) for x in v.values())
        if isinstance(v, list):
            return any(_tem_colchete(x) for x in v)
        return False
    pend = [k for k, v in EMPRESA.items() if not k.startswith("_") and _tem_colchete(v)]
    if "[" in MARCA.split("## Quem é a empresa", 1)[-1]:
        pend.append("marca.md")
    return pend


def exigir(*nomes: str) -> None:
    if SIMULAR:
        return
    if campos_pendentes():
        raise SystemExit("Antes de rodar, preencha os dados da empresa (troque os [colchetes]): "
                         + ", ".join(campos_pendentes()) + ". Arquivos: prospeccao/empresa.json e prospeccao/marca.md.")
    faltando = [n for n in nomes if not (os.getenv(n) or globals().get(n))]
    if faltando:
        raise SystemExit("Faltam configurações no GitHub: " + ", ".join(faltando)
                         + ". Veja o passo a passo em prospeccao/README.md.")
