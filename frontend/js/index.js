/* Login e cadastro reais: enviam informações ao Flask, que chama o gRPC. */
function showTab(tab) {
  const login = tab === 'login';
  document.getElementById('panel-login').hidden=!login;
  document.getElementById('panel-register').hidden=login;
  for(const [id,active] of [['btn-login',login],['btn-register',!login]]) {
    const button=document.getElementById(id);
    button.classList.toggle('active',active);
    button.setAttribute('aria-selected',String(active));
  }
}
for(const [id,tab] of [['btn-login','login'],['btn-register','register'],
                       ['switch-login','login'],['switch-register','register']]) {
  document.getElementById(id).addEventListener('click',()=>showTab(tab));
}

document.getElementById('login-form').addEventListener('submit',async event=>{
  event.preventDefault();
  const feedback=document.getElementById('login-feedback');
  const button=event.currentTarget.querySelector('[type=submit]');
  button.disabled=true;
  feedback.textContent='';
  try {
    await API.call('login',{method:'POST',body:{
      identifier:document.getElementById('login-email').value,
      password:document.getElementById('login-password').value
    }});
    // A escolha da página é feita pelo servidor, que confere o perfil no gRPC.
    location.assign('./');
  } catch(error) {feedback.textContent=error.message;}
  finally {button.disabled=false;}
});

document.getElementById('register-form').addEventListener('submit',async event=>{
  event.preventDefault();
  const feedback=document.getElementById('register-feedback');
  const pass=document.getElementById('register-password').value;
  if (pass !== document.getElementById('register-password2').value) {
    feedback.textContent='As senhas não coincidem.';return;
  }
  const button=event.currentTarget.querySelector('[type=submit]');
  button.disabled=true;feedback.textContent='Criando conta...';
  try {
    const result=await API.call('register',{method:'POST',body:{
      name:document.getElementById('register-name').value,
      email:document.getElementById('register-email').value,password:pass
    }});
    showTab('login');
    document.getElementById('login-email').value=document.getElementById('register-email').value;
    document.getElementById('login-feedback').textContent='Conta criada com R$ 30,00 de saldo! Entre para continuar.';
    document.getElementById('welcome-name').textContent=(result.name||'Aluno').trim().split(/\s+/)[0];
    document.getElementById('welcome-dialog').showModal();
    event.currentTarget.reset();
  } catch(error) {feedback.textContent=error.message;}
  finally {button.disabled=false;}
});

// Ao fechar a mensagem, o aluno permanece na aba de login.
document.getElementById('welcome-close').addEventListener('click',()=>document.getElementById('welcome-dialog').close());
