"""Dados por idioma: nome (para o Claude), rodapé de descadastro, palavras de saída e de resposta automática.

Idioma sem rodapé próprio usa o rodapé em inglês. Para acrescentar um idioma, inclua-o em NOMES e em RODAPES
e ligue os países a ele em paises.IDIOMAS_DOS_PAISES.
"""
import re

NOMES = {
    "pt": "Brazilian Portuguese", "pt-PT": "European Portuguese", "en": "English", "es": "Spanish", "fr": "French",
    "de": "German", "it": "Italian", "nl": "Dutch", "sv": "Swedish", "da": "Danish", "no": "Norwegian", "fi": "Finnish",
    "pl": "Polish", "cs": "Czech", "hu": "Hungarian", "ro": "Romanian", "el": "Greek", "tr": "Turkish", "ru": "Russian",
    "ja": "Japanese", "zh": "Simplified Chinese", "ko": "Korean", "ar": "Arabic", "id": "Indonesian", "vi": "Vietnamese",
}

_EN = ("We found your business contact in public or professional sources. "
       "If you prefer not to receive further messages, just reply STOP.")

RODAPES = {
    "pt": "Encontramos seu contato em fontes públicas da empresa. Se não quiser receber mais mensagens, é só responder SAIR.",
    "pt-PT": "Encontrámos o seu contacto profissional em fontes públicas ou profissionais. Se não pretende receber mais mensagens, basta responder SAIR.",
    "en": _EN,
    "es": "Encontramos su contacto profesional en fuentes públicas o profesionales. Si no desea recibir más mensajes, responda BAJA.",
    "fr": "Nous avons trouvé vos coordonnées professionnelles dans des sources publiques ou professionnelles. Si vous ne souhaitez plus recevoir de messages, répondez simplement STOP.",
    "de": "Wir haben Ihre geschäftliche Kontaktadresse in öffentlichen bzw. beruflichen Quellen gefunden. Wenn Sie keine weiteren Nachrichten wünschen, antworten Sie einfach mit STOPP.",
    "it": "Abbiamo trovato il suo contatto professionale in fonti pubbliche o professionali. Se non desidera ricevere altri messaggi, risponda semplicemente STOP.",
    "nl": "Wij vonden uw zakelijke contactgegevens in openbare of professionele bronnen. Wilt u geen berichten meer ontvangen, antwoord dan gewoon STOP.",
    "sv": "Vi hittade era affärskontaktuppgifter i offentliga eller yrkesmässiga källor. Vill ni inte ha fler meddelanden, svara bara STOPP.",
    "da": "Vi fandt jeres erhvervskontakt i offentlige eller professionelle kilder. Ønsker I ikke flere beskeder, så svar blot STOP.",
    "no": "Vi fant bedriftens kontaktinformasjon i offentlige eller profesjonelle kilder. Ønsker dere ikke flere meldinger, svar bare STOPP.",
    "fi": "Löysimme yrityksenne yhteystiedot julkisista tai ammatillisista lähteistä. Jos ette halua enää viestejä, vastatkaa vain STOP.",
    "pl": "Znaleźliśmy Państwa służbowe dane kontaktowe w źródłach publicznych lub zawodowych. Jeśli nie chcą Państwo otrzymywać kolejnych wiadomości, prosimy o odpowiedź STOP.",
    "cs": "Vaše pracovní kontaktní údaje jsme našli ve veřejných nebo profesních zdrojích. Pokud již nechcete dostávat další zprávy, odpovězte prosím STOP.",
    "hu": "Az Önök üzleti elérhetőségét nyilvános vagy szakmai forrásokban találtuk meg. Ha nem kíván több üzenetet kapni, kérjük, válaszoljon STOP szóval.",
    "ro": "Am găsit datele dumneavoastră profesionale de contact în surse publice sau profesionale. Dacă nu doriți să mai primiți mesaje, răspundeți simplu STOP.",
    "el": "Βρήκαμε τα επαγγελματικά στοιχεία επικοινωνίας σας σε δημόσιες ή επαγγελματικές πηγές. Αν δεν επιθυμείτε να λαμβάνετε άλλα μηνύματα, απαντήστε απλώς STOP.",
    "tr": "İş iletişim bilgilerinizi kamuya açık veya mesleki kaynaklarda bulduk. Başka mesaj almak istemiyorsanız lütfen DUR (STOP) yazarak yanıtlayın.",
    "ru": "Мы нашли ваши деловые контакты в открытых или профессиональных источниках. Если вы не хотите получать дальнейшие сообщения, просто ответьте СТОП.",
    "ja": "貴社のビジネス連絡先は、公開情報または業務上の情報源で確認いたしました。今後のご連絡が不要な場合は「STOP」とご返信ください。",
    "zh": "我们从公开或专业渠道获得了贵公司的商务联系方式。如不希望再收到我们的邮件，请直接回复“STOP”。",
    "ko": "귀사의 비즈니스 연락처는 공개 또는 업무용 출처에서 확인했습니다. 더 이상 메시지를 원하지 않으시면 'STOP'이라고 회신해 주세요.",
    "ar": "عثرنا على بيانات الاتصال المهنية الخاصة بكم في مصادر عامة أو مهنية. إذا كنتم لا ترغبون في تلقي رسائل أخرى، يُرجى الرد بكلمة STOP.",
    "id": "Kami menemukan kontak bisnis Anda dari sumber publik atau profesional. Jika Anda tidak ingin menerima pesan lagi, cukup balas STOP.",
    "vi": "Chúng tôi tìm thấy thông tin liên hệ kinh doanh của quý công ty từ các nguồn công khai hoặc chuyên ngành. Nếu quý vị không muốn nhận thêm thư, vui lòng trả lời STOP.",
}

DIREITA_PARA_ESQUERDA = {"ar"}


def base(idioma: str) -> str:
    return (idioma or "en").split("-")[0]


def conhecido(idioma: str | None) -> bool:
    return bool(idioma) and (idioma in NOMES or base(idioma) in NOMES)


def nome(idioma: str) -> str:
    return NOMES.get(idioma) or NOMES.get(base(idioma)) or idioma


def rodape(idioma: str) -> str:
    return RODAPES.get(idioma) or RODAPES.get(base(idioma)) or _EN


# Mensagem curta que significa "não quero mais": se o e-mail recebido for só isso (ou quase), descadastra na hora,
# sem esperar o Claude classificar. Mensagens mais longas passam pelo Claude, que também reconhece o pedido.
PALAVRAS_SAIDA = [
    "sair", "parar", "cancelar", "descadastrar", "remover", "stop", "unsubscribe", "remove", "remove me", "opt out", "opt-out",
    "baja", "darse de baja", "desuscribir", "desuscribirme", "arrêter", "arreter", "désabonner", "desabonner", "désinscription",
    "stopp", "abmelden", "abbestellen", "austragen", "disiscrivi", "annulla", "cancellami", "uitschrijven", "stoppen",
    "avsluta", "avregistrera", "afmeld", "meld av", "peruuta", "wypisz", "wypisz mnie", "odhlásit", "leiratkozás", "dezabonare",
    "διαγραφή", "dur", "çık", "стоп", "отписаться", "отписка", "停止", "退订", "取消订阅", "配信停止", "解除", "수신거부", "수신 거부",
    "إلغاء الاشتراك", "توقف", "berhenti", "hủy đăng ký", "dừng",
]
DESCADASTRO_RE = re.compile(r"\W*(" + "|".join(re.escape(p) for p in sorted(PALAVRAS_SAIDA, key=len, reverse=True)) + r")\W*", re.I)

RESPOSTA_AUTOMATICA = (
    "resposta automática", "out of office", "automatic reply", "auto-reply", "autoreply", "estou ausente", "em férias",
    "abwesenheit", "automatische antwort", "respuesta automática", "fuera de la oficina", "réponse automatique",
    "absence du bureau", "risposta automatica", "fuori sede", "automatisch antwoord", "afwezig", "frånvaro", "fraværende",
    "automaattinen vastaus", "odpowiedź automatyczna", "自動返信", "自动回复", "外出", "자동 회신", "رد تلقائي",
)
