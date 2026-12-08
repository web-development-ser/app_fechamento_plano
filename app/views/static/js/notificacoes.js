/* Sino de notificações: WebSocket em tempo real + consulta periódica de reserva + sessão expirada. */
(function () {
  var sino = document.getElementById("sino");
  if (!sino) return;
  var botao = sino.querySelector(".sino-botao");
  var contador = sino.querySelector(".sino-contador");
  var painel = sino.querySelector(".sino-painel");
  var lista = sino.querySelector(".sino-lista");
  var caixaPermissao = sino.querySelector(".sino-permissao");
  var meta = document.querySelector('meta[name="csrf-token"]');
  var csrf = meta ? meta.getAttribute("content") : "";
  var encerrado = false;
  var wsConectado = false;
  var maiorIdVisto = null;      // última notificação já mostrada (evita repetir aviso)
  var tituloOriginal = document.title;

  function url(nome) { return sino.getAttribute("data-url-" + nome); }

  function irLogin() {
    if (encerrado) return;
    encerrado = true;
    location.href = url("login") + "?expirou=1&next=" + encodeURIComponent(location.pathname + location.search);
  }

  function esc(t) {
    var d = document.createElement("div");
    d.textContent = t == null ? "" : String(t);
    return d.innerHTML;
  }

  function atualizarContador(n) {
    n = Number(n) || 0;
    contador.textContent = n > 99 ? "99+" : String(n);
    contador.hidden = n === 0;
    botao.setAttribute("aria-label", n ? n + " notificação(ões) não lida(s)" : "Notificações");
    // contador também no título da aba: visível mesmo com a aba em segundo plano
    document.title = n ? "(" + (n > 99 ? "99+" : n) + ") " + tituloOriginal : tituloOriginal;
  }

  function atualizarEstado() {
    botao.title = wsConectado ? "Notificações (tempo real conectado)"
                              : "Notificações (tempo real indisponível: verificando a cada 15 s)";
    sino.classList.toggle("sino-offline", !wsConectado);
  }

  function respostaJson(r) {
    if (r.status === 401) { irLogin(); throw new Error("sessao"); }
    return r.json();
  }

  function dataCurta(iso) {
    try { return new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }); } catch (e) { return ""; }
  }

  function carregarLista() {
    fetch(url("lista"), { credentials: "same-origin" }).then(respostaJson).then(function (d) {
      atualizarContador(d.nao_lidas);
      registrarVistos(d.itens);
      lista.innerHTML = d.itens.length ? d.itens.map(function (it) {
        return '<a class="sino-item' + (it.lida ? "" : " nao-lida") + '" href="' + esc(it.url || "#") +
          '" data-id="' + it.id + '"><strong>' + esc(it.titulo) + "</strong>" + esc(it.mensagem) +
          "<span>" + esc(dataCurta(it.criado_em)) + "</span></a>";
      }).join("") : '<p class="sub" style="margin:8px">Nenhuma notificação.</p>';
    }).catch(function () {});
  }

  function registrarVistos(itens) {
    itens.forEach(function (it) { if (maiorIdVisto === null || it.id > maiorIdVisto) maiorIdVisto = it.id; });
    if (maiorIdVisto === null) maiorIdVisto = 0;
  }

  // reserva sem WebSocket: busca as novas e mostra o aviso na tela para cada uma
  function avisarNovasPorConsulta() {
    var anterior = maiorIdVisto;
    fetch(url("lista"), { credentials: "same-origin" }).then(respostaJson).then(function (d) {
      atualizarContador(d.nao_lidas);
      if (anterior !== null) {
        d.itens.filter(function (it) { return !it.lida && it.id > anterior; }).reverse()
          .forEach(function (it) { mostrarToast(it); avisoDoAparelho(it); });
      }
      registrarVistos(d.itens);
    }).catch(function () {});
  }

  function postar(destino) {
    return fetch(destino, { method: "POST", credentials: "same-origin", headers: { "X-CSRF-Token": csrf } })
      .then(respostaJson);
  }

  function mostrarToast(n) {
    var caixa = document.getElementById("toasts");
    if (!caixa) return;
    var el = document.createElement("a");
    el.className = "toast";
    el.href = n.url || "#";
    el.innerHTML = "<strong>" + esc(n.titulo) + "</strong>" + esc(n.mensagem);
    caixa.appendChild(el);
    setTimeout(function () { el.remove(); }, 9000);
  }

  // aviso do sistema operacional: só em contexto seguro (HTTPS/localhost) e com permissão concedida
  function avisoDoAparelho(n) {
    if (!("Notification" in window) || !window.isSecureContext || Notification.permission !== "granted") return;
    try {
      var aviso = new Notification(n.titulo, { body: n.mensagem, tag: "tegad-" + n.id });
      aviso.onclick = function () { window.focus(); if (n.url) location.href = n.url; };
    } catch (e) { /* alguns celulares só permitem via service worker */ }
  }

  function atualizarCaixaPermissao() {
    var pode = "Notification" in window && window.isSecureContext && Notification.permission === "default";
    caixaPermissao.hidden = !pode;
  }

  // ---- painel ----
  botao.addEventListener("click", function (e) {
    e.stopPropagation();
    var abrir = painel.hidden;
    painel.hidden = !abrir;
    botao.setAttribute("aria-expanded", abrir ? "true" : "false");
    if (abrir) { atualizarCaixaPermissao(); carregarLista(); }
  });
  document.addEventListener("click", function (e) {
    if (!painel.hidden && !sino.contains(e.target)) { painel.hidden = true; botao.setAttribute("aria-expanded", "false"); }
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && !painel.hidden) { painel.hidden = true; botao.focus(); }
  });
  lista.addEventListener("click", function (e) {
    var item = e.target.closest(".sino-item");
    if (!item) return;
    e.preventDefault();
    var destino = item.getAttribute("href");
    postar(url("lista") + item.getAttribute("data-id") + "/lida")
      .catch(function () {}).then(function () { if (destino && destino !== "#") location.href = destino; else carregarLista(); });
  });
  sino.querySelector("[data-marcar-todas]").addEventListener("click", function () {
    postar(url("todas")).then(function () { carregarLista(); }).catch(function () {});
  });
  sino.querySelector("[data-ativar-notificacoes]").addEventListener("click", function () {
    Notification.requestPermission().then(atualizarCaixaPermissao);
  });

  // ---- tempo real (WebSocket) ----
  var tentativas = 0;
  function conectar() {
    if (encerrado || !("WebSocket" in window)) return;
    var protocolo = location.protocol === "https:" ? "wss:" : "ws:";
    var ws;
    try { ws = new WebSocket(protocolo + "//" + location.host + url("ws")); } catch (e) { return agendar(); }
    ws.onopen = function () { tentativas = 0; wsConectado = true; atualizarEstado(); };
    ws.onmessage = function (ev) {
      var d;
      try { d = JSON.parse(ev.data); } catch (e) { return; }
      if (d.tipo === "contagem") atualizarContador(d.nao_lidas);
      else if (d.tipo === "nova") {
        atualizarContador(d.nao_lidas);
        registrarVistos([d.notificacao]);
        mostrarToast(d.notificacao);
        avisoDoAparelho(d.notificacao);
        if (!painel.hidden) carregarLista();
      } else if (d.tipo === "sessao_expirada") irLogin();
    };
    ws.onclose = function () { wsConectado = false; atualizarEstado(); if (!encerrado) agendar(); };
  }
  function agendar() {
    tentativas += 1;
    setTimeout(conectar, Math.min(30000, 1000 * Math.pow(2, tentativas)));
  }

  // reserva: se o WebSocket estiver bloqueado (ex.: proxy da rede), consulta a cada 15 s e mostra os avisos;
  // com o WebSocket ativo, só confere a cada 60 s (sessão expirada / contador)
  var ultimaConsulta = 0;
  function consultarContagem() {
    var agora = Date.now();
    if (wsConectado && agora - ultimaConsulta < 60000) return;
    ultimaConsulta = agora;
    fetch(url("contagem"), { credentials: "same-origin" }).then(respostaJson).then(function (d) {
      var n = Number(d.nao_lidas) || 0;
      var atual = Number(contador.hidden ? 0 : contador.textContent) || 0;
      if (!wsConectado && (n > atual || maiorIdVisto === null)) avisarNovasPorConsulta();
      else atualizarContador(n);
    }).catch(function () {});
  }

  atualizarEstado();
  conectar();
  consultarContagem();
  setInterval(consultarContagem, 15000);
})();
