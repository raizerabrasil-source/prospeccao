/* ======================= edit19: recuperação de senha, leads de landing page, contratos, Inbox Wix, mídias ======================= */

/* ----- 🔑 Recuperação de senha do painel -----
   O painel (já aberto, com a senha atual) guarda aqui a chave do painel embrulhada por uma chave de recuperação.
   "Esqueci a senha" manda ao e-mail DONO deste script um link de uso único (vale 1 hora). */
function _dono() { return Session.getEffectiveUser().getEmail() || 'raizerabrasil@gmail.com'; }
function _aleatorio() { return Utilities.base64EncodeWebSafe(Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, Utilities.getUuid() + Utilities.getUuid() + Date.now())).replace(/=+$/, ''); }
function recChave() { const k = _aleatorio(); props().setProperty('REC_KEY', k); props().deleteProperty('REC_EXP'); return {rec: k}; }
function recSalvar(blob) {
  if (!blob || !blob.w || !blob.salt || !blob.iv) throw new Error('dados de recuperação incompletos');
  props().setProperty('REC_BLOB', JSON.stringify({salt: blob.salt, iv: blob.iv, w: blob.w, it: blob.it || 200000, em: new Date().toISOString()}));
  return {ativado: true, email: _dono().replace(/^(.{3}).*(@.*)$/, '$1•••$2')};
}
function recStatus() { const b = props().getProperty('REC_BLOB'); return {ativo: !!b, email: _dono().replace(/^(.{3}).*(@.*)$/, '$1•••$2'), em: b ? JSON.parse(b).em : ''}; }
function senhaRecuperar(painelUrl) {
  const p = props(), agora = Date.now();
  if (!p.getProperty('REC_BLOB') || !p.getProperty('REC_KEY')) return {ok: false, erro: 'A recuperação por e-mail ainda não foi ativada no painel (Controle dos agentes → Trocar a senha → Ativar recuperação).'};
  const hist = JSON.parse(p.getProperty('REC_ENVIOS') || '[]').filter(function (t) { return agora - t < 3600000; });
  if (hist.length >= 3) return {ok: false, erro: 'Já enviamos 3 e-mails na última hora. Confira a sua caixa de entrada (e o spam) ou tente mais tarde.'};
  hist.push(agora); p.setProperty('REC_ENVIOS', JSON.stringify(hist));
  p.setProperty('REC_EXP', String(agora + 3600000));
  const base = /^https:\/\/raizerabrasil-source\.github\.io\//.test(painelUrl || '') ? String(painelUrl).split(/[?#]/)[0] : 'https://raizerabrasil-source.github.io/prospeccao/painel/';
  const link = base + '?rec=' + encodeURIComponent(p.getProperty('REC_KEY'));
  const html = '<div style="font-family:Segoe UI,Arial,sans-serif;max-width:520px;margin:auto;border:1px solid #E4E7E0;border-radius:12px;overflow:hidden">' +
    '<div style="background:#1F4214;color:#fff;padding:18px 22px;font-size:18px;font-weight:600">Raizêra · Recuperar a senha do painel</div>' +
    '<div style="padding:22px;color:#1B2416;font-size:15px;line-height:1.5">Recebemos um pedido para entrar no painel sem a senha.<br><br>' +
    '<a href="' + link + '" style="display:inline-block;background:#1F4214;color:#fff;text-decoration:none;padding:12px 22px;border-radius:8px;font-weight:600">Entrar e criar uma nova senha</a><br><br>' +
    'O link vale por <b>1 hora</b> e funciona <b>uma única vez</b>. Ao abrir, o painel pede para você criar a nova senha.<br><br>' +
    '<span style="color:#56614F;font-size:13px">Se não foi você, ignore este e-mail: a sua senha continua a mesma.</span></div></div>';
  MailApp.sendEmail({to: _dono(), subject: 'Raizêra · link para recuperar a senha do painel', htmlBody: html, name: 'Painel Raizêra'});
  return {ok: true, email: _dono().replace(/^(.{3}).*(@.*)$/, '$1•••$2')};
}
function recBlob(rec) {
  const p = props(), k = p.getProperty('REC_KEY'), exp = Number(p.getProperty('REC_EXP') || 0), b = p.getProperty('REC_BLOB');
  if (!rec || !k || rec !== k) return {ok: false, erro: 'Link inválido ou já usado. Peça um novo em "Esqueci a senha".'};
  if (!exp || Date.now() > exp) return {ok: false, erro: 'Este link expirou (vale 1 hora). Peça um novo em "Esqueci a senha".'};
  p.deleteProperty('REC_EXP');   // uso único: o mesmo link não abre de novo
  return {ok: true, blob: JSON.parse(b)};
}

/* ----- 🛬 Leads das landing pages (público, sem chave) ----- */
function _limpa(x, n) { return String(x == null ? '' : x).replace(/[<>]/g, '').replace(/^[=+\-@]/, "'").trim().slice(0, n || 300); }
function lpLead(d) {
  if (d.site_url) return {ok: true};   // armadilha para robôs (campo escondido)
  const email = _limpa(d.email, 120), nome = _limpa(d.nome, 120), empresa = _limpa(d.empresa, 160), tel = _limpa(d.telefone, 40);
  if (!email && !tel) return {ok: false, erro: 'Informe e-mail ou WhatsApp.'};
  if (email && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) return {ok: false, erro: 'E-mail inválido.'};
  const p = props(), agora = Date.now(), hist = JSON.parse(p.getProperty('LP_ENVIOS') || '[]').filter(function (t) { return agora - t < 3600000; });
  if (hist.length > 120) return {ok: false, erro: 'Muitos envios agora. Tente em alguns minutos.'};
  hist.push(agora); p.setProperty('LP_ENVIOS', JSON.stringify(hist));
  const ss = cad(), cli = lerTab(ss, 'clientes');
  const ja = cli.find(function (c) { return (email && String(c.email).toLowerCase() === email.toLowerCase()) || (tel && String(c.telefone).replace(/\D/g, '') === tel.replace(/\D/g, '')); });
  const origem = 'Landing page · ' + _limpa(d.pagina, 60), msg = _limpa(d.mensagem, 1000), prod = _limpa(d.produtos, 200);
  if (ja) {
    ja.obs = (ja.obs ? ja.obs + '\n' : '') + hoje() + ' · voltou pela ' + origem + (msg ? ': ' + msg : '');
    if (!ja.status || ja.status === 'Perdido') ja.status = 'Novo';
  } else {
    cli.push({id: novoId('c'), empresa: empresa || nome || email, contato: nome, email: email, telefone: tel, pais: _limpa(d.pais, 60) || (d.idioma === 'en' ? '' : 'Brasil'),
      cidade: _limpa(d.cidade, 80), tipo: _limpa(d.tipo, 80), produtos: prod, volume: _limpa(d.volume, 80), status: 'Novo', origem: origem, rep: '', reuniao: '', obs: msg, criado: hoje()});
  }
  gravarTab(ss, 'clientes', camposDe('clientes'), cli);
  try {
    MailApp.sendEmail({to: _dono(), subject: '🌿 Novo lead da landing page: ' + (empresa || nome || email),
      htmlBody: '<p><b>' + (empresa || nome) + '</b> (' + (email || tel) + ') pediu contato pela <b>' + origem + '</b>.</p><p>Produtos: ' + (prod || '—') + '<br>Mensagem: ' + (msg || '—') + '</p><p>Já está em Clientes no painel, com status Novo.</p>', name: 'Painel Raizêra'});
  } catch (e) {}
  return {ok: true};
}

/* ----- ⚖️ Contratos do Drive para o Jurídico ----- */
const CAMPOS_CONTRATOS = [['id', 'ID'], ['parte', 'Outra parte (empresa ou pessoa)'], ['tipo', 'Tipo'], ['objeto', 'Objeto (o que foi combinado)'], ['valor', 'Valor'], ['inicio', 'Início'], ['fim', 'Vencimento'], ['status', 'Status'], ['link', 'Link do arquivo assinado'], ['obs', 'Observações']];
function _tipoContrato(n) {
  n = _sa(n);
  if (/confidencial|nda|sigilo/.test(n)) return 'Acordo de confidencialidade (NDA, PT/EN)';
  if (/represent/.test(n)) return 'Representação comercial';
  if (/private|white label|fabrica|terceiriz|industrializ/.test(n)) return 'Fabricação white label / private label';
  if (/produtor|comunidade|cooperativ|extrativ|associa/.test(n)) return 'Fornecimento com produtor ou comunidade';
  if (/amostra|sample/.test(n)) return 'Termo de envio de amostras (EN)';
  if (/sales|purchase|export|import|internacional|contract of/.test(n)) return 'Compra e venda internacional (EN)';
  if (/compra|venda|fornec/.test(n)) return 'Compra e venda / fornecimento no Brasil';
  return 'Outro';
}
function _categoriaContrato(n) {
  n = _sa(n);
  return /aditivo|adendo/.test(n) ? 'Aditivo' : /distrato|rescis/.test(n) ? 'Distrato' : /procura/.test(n) ? 'Procuração' : /social|societ|estatuto|alteracao contratual/.test(n) ? 'Societário' :
    /aluguel|locac|comodato/.test(n) ? 'Imóvel / locação' : /trabalh|clt|estagio|prestacao de servico|prestador/.test(n) ? 'Pessoas / serviços' : /termo/.test(n) ? 'Termo' : 'Contrato';
}
function registrarContratos() {
  const a = _arquivosRaizera(), ss = cad(), cs = lerTab(ss, 'contratos'), tem = {}, linhas = [];
  cs.forEach(function (c) { if (c.link) tem[c.link] = 1; });
  let n = 0;
  a.forEach(function (x) {
    if (NAO_MEXER.test(x.n) || /^image\/|^video\//.test(x.m)) return;
    const juridico = /^1- Jur|Jur[ií]dico/i.test(x.c);
    const nome = /contrat|acordo|termo de|aditivo|adendo|distrato|procura[cç]|nda|confidencial|agreement|contract|memorando|mou\b|estatuto|contrato social/i.test(x.n);
    if (!nome && !(juridico && /pdf|document|word|officedocument/.test(x.m))) return;
    const url = x.f.getUrl(); if (tem[url]) return;
    const limpo = x.n.replace(/\.[a-z0-9]{2,5}$/i, '');
    const parte = (limpo.match(/(?:com|with|[-–_])\s*([A-Z][\wÀ-ú&.\s]{2,40})$/) || [])[1] || '';
    cs.push({id: novoId('k'), parte: parte.trim() || limpo.slice(0, 60), tipo: _tipoContrato(x.n), objeto: limpo, valor: '', inicio: Utilities.formatDate(x.d, 'America/Sao_Paulo', 'yyyy-MM-dd'), fim: '',
      status: /assinad|signed|final/i.test(x.n) ? 'Assinado / vigente' : /minuta|rascunho|draft|modelo/i.test(x.n) ? 'Rascunho' : 'Em revisão (advogado)', link: url,
      obs: 'Categoria: ' + _categoriaContrato(x.n) + ' · Drive: ' + x.c});
    tem[url] = 1; n++; linhas.push('Contrato: ' + x.n + ' (' + x.c + ')');
  });
  gravarTab(ss, 'contratos', _garantirCampos('contratos', CAMPOS_CONTRATOS), cs);
  const url = _relatorioOrg('Jurídico: ' + n + ' contrato(s) do Drive levados ao painel', linhas);
  Logger.log('CONTRATOS ' + n + ' | total ' + cs.length + ' | relatório ' + url);
  return {novos: n, total: cs.length};
}

/* ----- 💬 Inbox do site Wix → atendimento (pelas notificações do Wix no Gmail) ----- */
const CAMPOS_SITE = [['id', 'ID'], ['data', 'Data'], ['nome', 'Nome'], ['email', 'E-mail'], ['telefone', 'Telefone'], ['assunto', 'Assunto'], ['mensagem', 'Mensagem'], ['status', 'Status'], ['link', 'Abrir no Wix / e-mail'], ['msgid', 'ID do e-mail']];
function importarInboxWix() {
  const ss = cad(), l = lerTab(ss, 'site_inbox'), tem = {};
  l.forEach(function (o) { tem[o.msgid] = 1; });
  let n = 0;
  const fios = GmailApp.search('(from:wix.com OR from:wixforms.com OR from:wixemails.com OR from:wixanswers.com OR subject:"Wix") newer_than:120d -in:spam', 0, 100);
  fios.forEach(function (fio) {
    fio.getMessages().forEach(function (m) {
      const id = m.getId(); if (tem[id]) return;
      const assunto = m.getSubject(), txt = m.getPlainBody().replace(/\r/g, '');
      if (!/mensage|message|formul|form|contato|contact|chat|lead|inbox|novo envio|new submission/i.test(assunto + ' ' + txt.slice(0, 400))) return;
      const pega = function (re) { const r = txt.match(re); return r ? r[1].trim().slice(0, 200) : ''; };
      const email = pega(/(?:e-?mail|email)\s*[:\n]\s*([^\s@]+@[^\s@]+\.[^\s]+)/i) || ((txt.match(/[\w.+-]+@[\w-]+\.[\w.]+/g) || []).filter(function (e) { return !/wix|raizera/i.test(e); })[0] || '');
      const nome = pega(/(?:nome|name|first name)\s*[:\n]\s*([^\n]+)/i);
      const tel = pega(/(?:telefone|phone|whatsapp|celular)\s*[:\n]\s*([+\d()\s.\-]{8,})/i);
      const msg = pega(/(?:mensagem|message|comentário|comments?)\s*[:\n]\s*([\s\S]{1,1200}?)(?:\n\s*\n|$)/i) || txt.slice(0, 600);
      const lk = (txt.match(/https:\/\/(?:manage\.wix\.com|www\.wix\.com)\/[^\s)>\]]+/) || [])[0] || ('https://mail.google.com/mail/u/0/#inbox/' + id);
      l.push({id: novoId('s'), data: Utilities.formatDate(m.getDate(), 'America/Sao_Paulo', 'yyyy-MM-dd HH:mm'), nome: nome, email: email, telefone: tel, assunto: assunto.slice(0, 160), mensagem: msg, status: 'Novo', link: lk, msgid: id});
      tem[id] = 1; n++;
    });
  });
  l.sort(function (a, b) { return String(b.data).localeCompare(String(a.data)); });
  gravarTab(ss, 'site_inbox', _garantirCampos('site_inbox', CAMPOS_SITE), l);
  Logger.log('WIX ' + n + ' mensagem(ns) nova(s) | total ' + l.length);
  return {novos: n, total: l.length};
}
function instalarGatilhoWix() {
  ScriptApp.getProjectTriggers().forEach(function (t) { if (t.getHandlerFunction() === 'importarInboxWix') ScriptApp.deleteTrigger(t); });
  ScriptApp.newTrigger('importarInboxWix').timeBased().everyHours(1).create();
  importarInboxWix();
  Logger.log('GATILHO WIX instalado: confere a Inbox do site a cada 1 hora');
}

/* ----- 🖼 Mídias: nomes por produto, tema e ordem; galeria sem repetidos ----- */
function _temaDe(t) {
  t = _sa(t);
  return /logo|marca|brand|identidade/.test(t) ? 'Marca' : /colheit|harvest|coleta|extrativ/.test(t) ? 'Colheita' : /secagem|benefici|despolp|fermenta|torra|process|quebra/.test(t) ? 'Beneficiamento' :
    /fabric|industri|produc|maquina|usina/.test(t) ? 'Produção' : /embala|rotulo|pacote|saco|bag|produto final|packshot|gondola|prateleira/.test(t) ? 'Produto final' :
    /floresta|forest|mata|agroflorest|plantio|muda|arvore|natureza|rio/.test(t) ? 'Floresta' : /comunidad|produtor|familia|ribeirinh|indigen|cooperativ|associa/.test(t) ? 'Comunidade' :
    /feira|evento|expo|congresso|stand|rodada/.test(t) ? 'Eventos' : /oficina|curso|treinament|workshop|aula/.test(t) ? 'Oficinas' : /receita|xicara|bebida|drink|bolo|chocolate|preparo|smoothie/.test(t) ? 'Receitas' :
    /site|web|banner|post|story|instagram|campanha|anuncio|flyer|arte/.test(t) ? 'Artes e posts' : /container|porto|navio|caminhao|logistic|armazem/.test(t) ? 'Logística' : 'Geral';
}
function organizarMidias() {
  const t0 = Date.now(), a = _arquivosRaizera(), linhas = [];
  const grupos = {};
  a.forEach(function (x) {
    if (NAO_MEXER.test(x.n) || !/^image\/|^video\//.test(x.m) || !/^3 - Marketing|^2 - Produtos|^8 - Web|^14 - Oficinas/.test(x.c)) return;
    try { if (x.f.isTrashed()) return; } catch (e) { return; }
    const txt = x.n + ' ' + x.c, prod = _produtoDe(txt) || 'Raizêra', tema = _temaDe(txt), tipo = /^video/.test(x.m) ? 'vídeo' : 'foto';
    const g = prod + '|' + tema; (grupos[g] = grupos[g] || []).push({x: x, prod: prod, tema: tema, tipo: tipo});
  });
  let ren = 0, ja = 0, parou = false;
  const midias = [];
  Object.keys(grupos).sort().forEach(function (g) {
    const l = grupos[g].sort(function (p, q) { return p.x.d - q.x.d || String(p.x.n).localeCompare(String(q.x.n)); });
    l.forEach(function (it, i) {
      const ext = (it.x.n.match(/\.[A-Za-z0-9]{2,5}$/) || [''])[0].toLowerCase();
      const novo = it.prod + ' – ' + it.tema + ' – ' + ('00' + (i + 1)).slice(-3) + ext;
      if (it.x.n !== novo && !parou) {
        if (Date.now() - t0 > 300000) { parou = true; }
        else { try { it.x.f.setName(novo); it.x.n = novo; ren++; linhas.push(it.x.c + ': → ' + novo); } catch (e) { linhas.push('Não renomeou ' + it.x.n + ': ' + e); } }
      } else if (it.x.n === novo) ja++;
      midias.push({id: novoId('m'), nome: it.x.n, tipo: it.tipo === 'vídeo' ? 'Vídeo' : it.tema === 'Marca' ? 'Logo / marca' : 'Foto', produto: it.prod === 'Raizêra' ? '' : it.prod, pasta: it.tema + ' · ' + it.x.c,
        link: it.x.f.getUrl(), arquivo: it.x.f.getId(), criado: Utilities.formatDate(it.x.d, 'America/Sao_Paulo', 'yyyy-MM-dd')});
    });
  });
  props().setProperty('CAMPOS_midias', JSON.stringify(CAMPOS_MIDIAS));
  gravarTab(cad(), 'midias', CAMPOS_MIDIAS, midias);
  const url = _relatorioOrg('Mídias: ' + ren + ' renomeada(s) por produto, tema e ordem' + (parou ? ' (rode de novo para terminar)' : ''), linhas);
  Logger.log('MIDIAS renomeadas ' + ren + ' | já certas ' + ja + ' | na galeria ' + midias.length + (parou ? ' | PAROU NO TEMPO, rode de novo' : '') + ' | relatório ' + url);
}
