/*
 * Camada HTTP comum às telas. É o ÚNICO ponto em que o navegador usa fetch.
 * O navegador nunca acessa o banco diretamente e não conhece o stub gRPC.
 * As URLs são relativas para funcionar no servidor Flask local.
 */
window.API = (() => {
  async function call(path, options={}) {
    const method = options.method || 'GET';
    const headers = {};
    if (method !== 'GET') {
      // Token anti-CSRF é entregue pelo próprio backend e validado na sessão.
      const tokenResp = await fetch('api/csrf', {credentials:'same-origin'});
      if (!tokenResp.ok) throw Error('Não foi possível iniciar a requisição.');
      const token = await tokenResp.json();
      headers['X-CSRF-Token'] = token.csrf;
      headers['Content-Type'] = 'application/json';
    }
    let response;
    try {
      response = await fetch('api/'+path, {
        method, credentials:'same-origin',headers,
        body:method === 'GET' ? undefined : JSON.stringify(options.body || {})
      });
    } catch (_) {
      throw Error('Sem conexão com o servidor. Confira sua internet.');
    }
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
      if (response.status === 401 && !['login','register'].includes(path)) {
        location.href='index.html';
      }
      throw Error(result.error || 'Não foi possível concluir a operação.');
    }
    return result;
  }
  const money = cents => Number(cents/100).toLocaleString('pt-BR', {style:'currency',currency:'BRL'});
  const date = iso => {
    // NÃO usar new Date('YYYY-MM-DD'): o UTC pode mudar o dia no Brasil.
    const [y,m,d]=iso.split('-').map(Number);
    return new Date(y,m-1,d).toLocaleDateString('pt-BR',{weekday:'short',day:'2-digit',month:'2-digit'});
  };
  return {call,money,date};
})();
