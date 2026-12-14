(async()=>{
  const byId=id=>document.getElementById(id);
  const feedback=byId('payment-feedback');
  const confirm=byId('confirm-payment');
  let method='saldo';
  let dates=[];
  let price=500;
  let valid=false;
  let cartKey='';
  let validationMessage='';

  function choose(selected){
    method=selected;
    for(const [id,name] of [['method-wallet','saldo'],['method-pix','pix'],['method-card','cartao']]){
      const btn=byId(id);btn.classList.toggle('selected',name===selected);
      btn.setAttribute('aria-pressed',String(name===selected));
    }
    confirm.disabled=method!=='saldo'||!valid;
    confirm.textContent='Confirmar';
    if(method!=='saldo')feedback.textContent='Esta forma de pagamento está indisponível no momento.';
    else feedback.textContent=valid?'':validationMessage;
  }
  byId('method-wallet').addEventListener('click',()=>choose('saldo'));
  byId('method-pix').addEventListener('click',()=>choose('pix'));
  byId('method-card').addEventListener('click',()=>choose('cartao'));

  try{
    const [overview,dayResponse,ticketResponse]=await Promise.all([
      API.call('overview'),API.call('days'),API.call('tickets')
    ]);
    cartKey=`ifnmg_carrinho_${overview.user.id}`;
    let raw=[];
    try {raw=JSON.parse(sessionStorage.getItem(cartKey)||'[]');}catch{}
    dates=Array.isArray(raw)?raw.filter(d=>typeof d==='string'):[];
    dates=[...new Set(dates)];
    price=overview.price_cents;
    const chosenDays=dates.map(date=>dayResponse.days.find(day=>day.date===date));
    const invalid=chosenDays.some(day=>!day||!day.available)||
      dates.some(date=>ticketResponse.tickets.some(t=>t.date===date&&t.status!=='CANCELADO'));
    const total=dates.length*price;
    const enough=overview.balance_cents>=total;
    valid=Boolean(dates.length&&dates.length<=5&&!invalid&&enough);
    byId('header-balance').textContent=API.money(overview.balance_cents);
    byId('available-balance').textContent=API.money(overview.balance_cents);
    byId('order-total').textContent=API.money(total);
    if(!dates.length)validationMessage='Adicione tickets ao carrinho antes de finalizar.';
    else if(invalid)validationMessage='Um dos dias não está mais disponível ou já foi comprado. Revise o carrinho.';
    else if(!enough)validationMessage=`Saldo insuficiente: faltam ${API.money(total-overview.balance_cents)}. Não há crédito suficiente para finalizar o pedido.`;
    else if(dates.length>5)validationMessage='Selecione no máximo 5 dias.';
    choose('saldo');
  }catch(error){feedback.textContent=error.message;valid=false;confirm.disabled=true;}

  confirm.addEventListener('click',async()=>{
    if(!valid||method!=='saldo')return;
    confirm.disabled=true;
    feedback.textContent='Confirmando todos os tickets...';
    try{
      const result=await API.call('tickets/checkout',{method:'POST',body:{dates}});
      sessionStorage.removeItem(cartKey);
      const count=result.tickets.length;
      byId('result-text').textContent=`${count} ${count===1?'ticket confirmado':'tickets confirmados'}! Saldo restante: ${API.money(result.balance_cents)}.`;
      byId('result-dialog').showModal();
    }catch(error){
      feedback.textContent=error.message;
      confirm.disabled=false;
    }
  });
})();
