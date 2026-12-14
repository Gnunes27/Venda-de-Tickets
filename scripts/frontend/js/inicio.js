/*
 * Tela inicial do aluno: apenas consulta e seleção de datas.
 * O browser pode ser alterado pelo usuário, portanto saldo, limite diário e validade
 * dos tickets são sempre revalidados pelo servidor gRPC durante o pagamento.
 */
const el = id => document.getElementById(id);
let dias = [], tickets = [], resumo = null;
let selecionados = new Set(), diaCardapio = '';
const nomes = ['Domingo','Segunda-feira','Terça-feira','Quarta-feira','Quinta-feira','Sexta-feira','Sábado'];

function nomeDia(iso) {
  const [ano, mes, dia] = iso.split('-').map(Number);
  return nomes[new Date(ano,mes-1,dia).getDay()];
}
function chaveCarrinho() { return `ifnmg_carrinho_${resumo.user.id}`; }
function salvarCarrinho() {
  // A sessão do navegador guarda a escolha até o usuário concluir o pagamento.
  sessionStorage.setItem(chaveCarrinho(), JSON.stringify([...selecionados]));
}
function mensagem(texto, erro=false) {
  const caixa=el('buy-message'); caixa.textContent=texto;
  caixa.className='status-message '+(erro?'error':'success');
}

function atualizarResumoSelecao() {
  const quantidade=selecionados.size;
  el('days-dropdown-label').textContent=quantidade
    ? `${quantidade} ${quantidade===1?'dia selecionado':'dias selecionados'} · ${quantidade} ${quantidade===1?'ticket':'tickets'}`
    : 'Selecione os dias e a quantidade';
  el('go-to-cart').disabled=quantidade===0;
  el('cart-nav-count').textContent=`(${quantidade})`;
  salvarCarrinho();
}
function mostrarDias() {
  const lista=el('week-list'); lista.replaceChildren();
  for(const dia of dias) {
    const jaComprou=tickets.some(t=>t.date===dia.date&&t.status!=='CANCELADO');
    const podeSelecionar=dia.available&&!jaComprou;
    if(!podeSelecionar) selecionados.delete(dia.date);
    const label=document.createElement('label');label.className='week-row'+(!podeSelecionar?' unavailable':'');
    const diaNome=document.createElement('span');diaNome.className='week-name';diaNome.textContent=nomeDia(dia.date);
    const data=document.createElement('span');data.className='week-date';data.textContent=API.date(dia.date);
    const quantidade=document.createElement('span');quantidade.className='week-quantity';
    quantidade.textContent=podeSelecionar?'1 ticket':jaComprou?'Adquirido':'Indisponível';
    const campo=document.createElement('input');campo.type='checkbox';campo.value=dia.date;
    campo.checked=selecionados.has(dia.date);campo.disabled=!podeSelecionar;
    campo.setAttribute('aria-label',`Selecionar um ticket para ${nomeDia(dia.date)} ${API.date(dia.date)}`);
    campo.addEventListener('change',()=>{
      campo.checked ? selecionados.add(dia.date) : selecionados.delete(dia.date);
      atualizarResumoSelecao();
    });
    label.append(diaNome,data,quantidade,campo);lista.append(label);
  }
  atualizarResumoSelecao();
}
function mostrarCardapio() {
  const card=dias.find(d=>d.date===diaCardapio);
  const botoes=el('menu-days');botoes.replaceChildren();
  for(const dia of dias) {
    const botao=document.createElement('button');botao.type='button';botao.className='menu-day';
    botao.textContent=`${nomeDia(dia.date)} ${API.date(dia.date).split(' ').slice(-1)[0]}`;botao.setAttribute('aria-pressed',String(dia.date===diaCardapio));
    botao.addEventListener('click',()=>{diaCardapio=dia.date;mostrarCardapio();});botoes.append(botao);
  }
  if(!card){el('menu-caption').textContent='Nenhum cardápio disponível.';el('menu-items').replaceChildren();return;}
  el('today-label').textContent=`${nomeDia(card.date)} · ${API.date(card.date)}`;
  el('lunch-time').textContent=`· Almoço às ${card.lunch_time}`;
  el('menu-caption').textContent=card.published
    ? `Cardápio de ${API.date(card.date)}`
    : `O cardápio de ${API.date(card.date)} ainda não foi divulgado.`;
  el('menu-price').textContent=API.money(resumo.price_cents);
  el('menu-photo').hidden=!card.published;
  const lista=el('menu-items');lista.replaceChildren();
  if (!card.published) {
    const aviso=document.createElement('p');
    aviso.className='menu-awaiting';
    aviso.textContent='Aguarde a publicação do cardápio pela administração.';
    lista.append(aviso);
    return;
  }
  for(const [titulo,valor] of [['Prato principal',card.principal],['Acompanhamento',card.acompanhamento],
    ['Salada',card.salada],['Sobremesa',card.sobremesa]]) {
    const linha=document.createElement('div'),termo=document.createElement('dt'),desc=document.createElement('dd');
    linha.className='menu-entry';termo.textContent=titulo+':';desc.textContent=valor||'Não informado';
    linha.append(termo,desc);lista.append(linha);
  }
}
async function carregar() {
  const [o,d,t]=await Promise.all([API.call('overview'),API.call('days'),API.call('tickets')]);
  if(o.user.role==='ADMIN'){location.href='admin.html';return;}
  resumo=o;dias=d.days;tickets=t.tickets;
  el('student-name').textContent=o.user.name;
  el('header-balance').textContent=API.money(o.balance_cents);
  el('tickets-count').textContent=`(${tickets.filter(t=>t.status==='ATIVO').length})`;
  if(!diaCardapio||!dias.some(day=>day.date===diaCardapio))diaCardapio=dias[0]?.date||'';
  let guardado=[];
  try {guardado=JSON.parse(sessionStorage.getItem(chaveCarrinho())||'[]');}catch{}
  selecionados=new Set(Array.isArray(guardado)?guardado.filter(date=>typeof date==='string'):[]);
  mostrarCardapio();mostrarDias();
}
// O botão principal leva ao checkout. O servidor compra todos os dias numa só transação.
el('go-to-cart').addEventListener('click',()=>{
  if(!selecionados.size)return;
  salvarCarrinho();location.href='pagamento.html';
});
el('go-cart').addEventListener('click',()=>{
  // Permite rever o carrinho também pelo cabeçalho.
  location.href='pagamento.html';
});
// ---------------------------------------------------------------
// MEUS TICKETS: janela azul aberta pelo botão da barra superior.
// O backend continua sendo a fonte dos dados e valida a devolução.
// ---------------------------------------------------------------
const janelaTickets = el('tickets-dialog');
const janelaDevolucao = el('cancel-dialog');
let idTicketDevolver = null;

function textoDataTicket(dataISO) {
  // Formato usado no cartão: "Terça-feira 15/12".
  const partes = dataISO.split('-');
  return `${nomeDia(dataISO)} ${partes[2]}/${partes[1]}`;
}

function mostrarTicketsNaJanela() {
  const lista = el('tickets-modal-list');
  lista.replaceChildren();
  const ordenados = [...tickets].sort((a,b)=>{
    // Exibimos os tickets ativos primeiro e, depois, o histórico.
    const ativoA = a.status === 'ATIVO' ? 0 : 1;
    const ativoB = b.status === 'ATIVO' ? 0 : 1;
    return ativoA-ativoB || a.date.localeCompare(b.date);
  });
  if (!ordenados.length) {
    const vazio = document.createElement('p');
    vazio.className = 'tickets-modal-empty';
    vazio.textContent = 'Você ainda não possui tickets.';
    lista.append(vazio);
    return;
  }
  for (const ticket of ordenados) {
    const linha = document.createElement('article');
    linha.className = 'tickets-modal-item';
    const dados = document.createElement('div');
    dados.className = 'tickets-modal-item-text';
    const data = document.createElement('strong');
    data.textContent = textoDataTicket(ticket.date);
    const detalhe = document.createElement('span');
    const estado = {
      ATIVO:'Ativo', UTILIZADO:'Utilizado', CANCELADO:'Cancelado'
    }[ticket.status] || ticket.status;
    detalhe.textContent = `Ticket #${ticket.id} · ${estado} · ${API.money(ticket.price_cents)}`;
    if(ticket.rescheduled_count>0 && ticket.status==='ATIVO') {
      const aviso=document.createElement('span');
      aviso.className='ticket-rescheduled';
      aviso.textContent=`Reagendado automaticamente de ${API.date(ticket.original_date)} (${ticket.rescheduled_count} semana(s))`;
      dados.append(aviso);
    }
    if(ticket.cancel_reason==='REMARCACAO_IMPOSSIVEL') {
      const aviso=document.createElement('span');
      aviso.textContent='Não foi possível reagendar. O valor foi devolvido ao saldo.';
      dados.append(aviso);
    }
    dados.append(data,detalhe);
    linha.append(dados);
    if(ticket.status === 'ATIVO') {
      // Link real para manter uma confirmação no Flask caso o JavaScript falhe.
      const botao = document.createElement('a');
      botao.className = 'ticket-return-button';
      botao.href = `/tickets/${ticket.id}/cancelar`;
      botao.textContent = 'Devolver';
      botao.setAttribute('aria-label',`Devolver ticket de ${textoDataTicket(ticket.date)}`);
      botao.addEventListener('click',evento=>{
        evento.preventDefault();
        idTicketDevolver = ticket.id;
        el('cancel-date').textContent = textoDataTicket(ticket.date);
        el('cancel-error').textContent = '';
        janelaDevolucao.showModal();
      });
      linha.append(botao);
    }
    lista.append(linha);
  }
}

async function abrirMeusTickets() {
  el('tickets-feedback').textContent='';
  if(!janelaTickets.open)janelaTickets.showModal();
  el('tickets-modal-list').textContent='Carregando tickets...';
  try {
    const resposta = await API.call('tickets');
    tickets = resposta.tickets;
    el('tickets-count').textContent = `(${tickets.filter(t=>t.status==='ATIVO').length})`;
    mostrarTicketsNaJanela();
  } catch(erro) {
    el('tickets-modal-list').textContent='';
    el('tickets-feedback').textContent=erro.message;
  }
}

el('my-tickets').addEventListener('click', abrirMeusTickets);
el('close-tickets').addEventListener('click',()=>janelaTickets.close());
el('cancel-back').addEventListener('click',()=>janelaDevolucao.close());
el('cancel-accept').addEventListener('click',async()=>{
  if(idTicketDevolver===null)return;
  const botao=el('cancel-accept');
  botao.disabled=true;
  el('cancel-error').textContent='';
  try {
    // O servidor exige confirmed=true, verifica o dono, o prazo e o status.
    const resultado=await API.call(`tickets/${idTicketDevolver}/cancel`,{
      method:'POST', body:{confirmed:true}
    });
    const [novosTickets,novosDias]=await Promise.all([
      API.call('tickets'),API.call('days')
    ]);
    tickets=novosTickets.tickets;
    dias=novosDias.days;
    resumo.balance_cents=resultado.balance_cents;
    el('header-balance').textContent=API.money(resultado.balance_cents);
    el('tickets-count').textContent=`(${tickets.filter(t=>t.status==='ATIVO').length})`;
    mostrarDias();
    mostrarTicketsNaJanela();
    janelaDevolucao.close();
    idTicketDevolver=null;
    el('tickets-feedback').textContent='Ticket devolvido com sucesso. O saldo foi atualizado.';
  } catch(erro) {
    el('cancel-error').textContent=erro.message;
  } finally {
    botao.disabled=false;
  }
});

// ---------------------------------------------------------------
// SAIR: aviso vermelho em HTML no lugar do window.confirm().
// A sessão só é encerrada se o aluno confirmar.
// ---------------------------------------------------------------
const janelaSair=el('logout-dialog');
el('logout').addEventListener('click',()=>{
  el('logout-error').textContent='';
  janelaSair.showModal();
});
el('logout-back').addEventListener('click',()=>janelaSair.close());
el('logout-accept').addEventListener('click',async()=>{
  const botao=el('logout-accept');
  botao.disabled=true;
  try {
    await API.call('logout',{method:'POST'});
    if(resumo)sessionStorage.removeItem(chaveCarrinho());
    location.href='index.html';
  } catch(erro) {
    el('logout-error').textContent=erro.message;
    botao.disabled=false;
  }
});

carregar().then(()=>{
  // Compatibilidade com links antigos /meus-tickets -> #meus-tickets.
  if(location.hash==='#meus-tickets')abrirMeusTickets();
}).catch(erro=>mensagem(erro.message,true));
