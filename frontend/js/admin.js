/* Administração: os papéis ADMIN são novamente verificados pelo serviço gRPC. */
const id=x=>document.getElementById(x);
let days=[];
function fill(date){
  const day=days.find(x=>x.date===date);if(!day)return;
  for(const [element,key] of [['admin-main','principal'],['admin-side','acompanhamento'],
    ['admin-salad','salada'],['admin-dessert','sobremesa'],['admin-lunch','lunch_time'],
    ['admin-capacity','capacity']])id(element).value=(!day.published && ['principal','acompanhamento','salada','sobremesa'].includes(key)) ? '' : day[key];
  id('admin-enabled').checked=day.enabled;
  id('admin-publication').textContent=day.published?'Publicado':'Não publicado';
}
async function load(){
  const [profile,result,stats]=await Promise.all([API.call('overview'),API.call('admin/days'),API.call('admin/stats')]);
  if(profile.user.role!=='ADMIN'){location.href='tela_inicial.html';return;}
  id('admin-name').textContent=profile.user.name;
  id('stat-users').textContent=stats.users;
  id('stat-active').textContent=stats.tickets_active;
  id('stat-cancelled').textContent=stats.tickets_cancelled;
  days=result.days;
  id('admin-date').replaceChildren();
  for(const day of days){
    const opt=document.createElement('option');opt.value=day.date;opt.textContent=API.date(day.date);
    id('admin-date').append(opt);
  }
  fill(days[0]?.date);
}
id('admin-date').addEventListener('change',event=>fill(event.target.value));
id('day-form').addEventListener('submit',async event=>{
  event.preventDefault();
  const date=id('admin-date').value;
  try{
    await API.call(`admin/days/${date}`,{method:'PUT',body:{
      principal:id('admin-main').value,acompanhamento:id('admin-side').value,
      salada:id('admin-salad').value,sobremesa:id('admin-dessert').value,
      lunch_time:id('admin-lunch').value,capacity:Number(id('admin-capacity').value),
      enabled:id('admin-enabled').checked
    }});
      id('admin-feedback').textContent='Alterações salvas.';
    id('admin-feedback').dataset.kind='success';
    await load();id('admin-date').value=date;fill(date);
  }catch(error){id('admin-feedback').textContent=error.message;id('admin-feedback').dataset.kind='error';}
});
id('use-ticket-form').addEventListener('submit',async event=>{
  event.preventDefault();
  const idTicket=Number(id('ticket-number').value);
  if(!Number.isInteger(idTicket)||idTicket<=0){
    id('use-feedback').textContent='Informe um número de ticket válido.';return;
  }
  try {
    const r=await API.call(`admin/tickets/${idTicket}/utilizar`,{method:'POST'});
    id('use-feedback').textContent=r.message;
    id('use-feedback').dataset.kind='success';
    id('ticket-number').value='';
    await load();
  } catch(erro) {id('use-feedback').textContent=erro.message;id('use-feedback').dataset.kind='error';}
});
// Mesma confirmação de saída utilizada na página inicial.
const dialogLogout=id('logout-dialog');
id('logout').addEventListener('click',()=>{
  id('logout-error').textContent='';
  dialogLogout.showModal();
});
id('logout-back').addEventListener('click',()=>dialogLogout.close());
id('logout-accept').addEventListener('click',async()=>{
  const button=id('logout-accept');
  button.disabled=true;
  try {
    await API.call('logout',{method:'POST'});
    location.href='index.html';
  } catch(error) {
    id('logout-error').textContent=error.message;
    button.disabled=false;
  }
});
load().catch(error=>id('admin-feedback').textContent=error.message);
