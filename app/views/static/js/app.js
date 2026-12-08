(function () {
  // modal do atendimento: aplicar o status só a este item ou a todos os relacionados (mesmo Prog. Orig. + Doc.)
  document.querySelectorAll("form[data-relacionados]").forEach(function (form) {
    var dlg = document.getElementById(form.getAttribute("data-modal"));
    var campo = form.querySelector("input[name=aplicar]");
    if (!dlg || !campo || typeof dlg.showModal !== "function") return;  // sem suporte: salva só este item
    form.addEventListener("submit", function (e) {
      if (campo.value) return;  // escolha já feita
      e.preventDefault();
      e.stopImmediatePropagation();  // não bloqueia o botão Salvar enquanto o modal está aberto
      var sel = form.querySelector("select[name=status]");
      var alvo = dlg.querySelector("[data-status-escolhido]");
      if (alvo && sel) alvo.textContent = sel.value ? sel.value : "vazio (sem status)";
      dlg.showModal();
    });
    dlg.querySelectorAll("[data-aplicar]").forEach(function (b) {
      b.addEventListener("click", function () {
        campo.value = b.getAttribute("data-aplicar");
        form.setAttribute("data-enviando", "1");
        dlg.close();
        if (form.requestSubmit) form.requestSubmit(); else form.submit();
      });
    });
    var ver = dlg.querySelector("[data-ver-itens]");
    var lista = dlg.querySelector("[data-lista]");
    if (ver && lista) {
      ver.addEventListener("click", function () {
        lista.hidden = !lista.hidden;
        ver.setAttribute("aria-expanded", lista.hidden ? "false" : "true");
      });
    }
    dlg.querySelectorAll("[data-modal-fechar]").forEach(function (b) {
      b.addEventListener("click", function () { dlg.close(); });
    });
    dlg.addEventListener("close", function () {
      if (!form.hasAttribute("data-enviando")) campo.value = "";  // fechou sem escolher: nada é salvo
    });
  });

  // mostrar/ocultar senha
  document.querySelectorAll("[data-toggle-pass]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var input = document.getElementById(btn.getAttribute("data-toggle-pass"));
      var mostrar = input.type === "password";
      input.type = mostrar ? "text" : "password";
      btn.setAttribute("aria-label", mostrar ? "Ocultar senha" : "Mostrar senha");
      btn.innerHTML = '<i data-lucide="' + (mostrar ? "eye-off" : "eye") + '"></i>';
      if (window.lucide) window.lucide.createIcons();
    });
  });

  // flag "Estoque": bloqueia a seleção de outras localizações
  document.querySelectorAll("[data-bloqueia]").forEach(function (chk) {
    var alvo = document.querySelector(chk.getAttribute("data-bloqueia"));
    if (!alvo) return;
    var form = chk.form;
    var botao = form && form.querySelector("button[type=submit]");
    function aplicar() {
      var on = chk.checked;
      alvo.classList.toggle("bloqueado", on);
      alvo.setAttribute("aria-disabled", on ? "true" : "false");
      alvo.querySelectorAll("input[type=radio]").forEach(function (r) {
        r.disabled = on;
        if (on) r.checked = false;
      });
      if (botao && botao.getAttribute("data-sem-vaga") === "lotado") botao.disabled = !on;
    }
    chk.addEventListener("change", aplicar);
    aplicar();
  });

  // filtros que se atualizam sozinhos (dashboard)
  document.querySelectorAll("form[data-autosubmit]").forEach(function (f) {
    f.querySelectorAll("select, input[type=date]").forEach(function (el) {
      el.addEventListener("change", function () { f.requestSubmit ? f.requestSubmit() : f.submit(); });
    });
  });

  // Requisição de itens: consulta à base de Atendimento (preview) ao informar Programa + Documento
  var btnPreview = document.querySelector("[data-consultar-preview]");
  if (btnPreview) {
    var alvoPreview = document.getElementById("preview-atendimento");
    var campoProg = document.getElementById("programa");
    var campoDoc = document.getElementById("documento");
    var consultarPreview = function () {
      var p = campoProg.value.trim(), d = campoDoc.value.trim();
      if (!p || !d) return;
      fetch(btnPreview.getAttribute("data-url") + "?programa=" + encodeURIComponent(p) + "&documento=" + encodeURIComponent(d),
            { credentials: "same-origin" })
        .then(function (r) { if (r.redirected || !r.ok) throw new Error("falha"); return r.text(); })
        .then(function (html) { alvoPreview.innerHTML = html; if (window.lucide) window.lucide.createIcons(); })
        .catch(function () {});
    };
    btnPreview.addEventListener("click", consultarPreview);
    campoDoc.addEventListener("change", consultarPreview);
    campoProg.addEventListener("change", function () { if (campoDoc.value.trim()) consultarPreview(); });
    alvoPreview.addEventListener("click", function (e) {
      var b = e.target.closest("[data-usar-produto]");
      if (!b) return;
      var produto = document.getElementById("produto");
      produto.value = b.getAttribute("data-usar-produto");
      produto.focus();
    });
  }

  // reprovação / aprovação com privilégio exigem observação
  document.querySelectorAll("[data-exige-observacao]").forEach(function (b) {
    b.addEventListener("click", function (e) {
      var obs = b.form && b.form.querySelector("[name=observacao]");
      if (obs && !obs.value.trim()) {
        e.preventDefault();
        obs.setCustomValidity("Informe a observação/justificativa para esta ação.");
        obs.reportValidity();
        obs.addEventListener("input", function () { obs.setCustomValidity(""); }, { once: true });
      }
    });
  });

  // confirmação em ações sensíveis
  document.querySelectorAll("form[data-confirm]").forEach(function (f) {
    f.addEventListener("submit", function (e) {
      if (!window.confirm(f.getAttribute("data-confirm"))) e.preventDefault();
    });
  });

  // evita duplo envio
  document.querySelectorAll("form").forEach(function (f) {
    f.addEventListener("submit", function (e) {
      if (e.defaultPrevented) return;
      var b = f.querySelector("button[type=submit]");
      if (b) setTimeout(function () { b.disabled = true; }, 0);
    });
  });

  if (window.lucide) window.lucide.createIcons();

  // ---------- PWA ----------
  var script = document.currentScript || document.querySelector("script[data-sw]");
  var swUrl = script && script.getAttribute("data-sw");
  if (swUrl && "serviceWorker" in navigator && window.isSecureContext) {
    var tinhaControle = !!navigator.serviceWorker.controller;
    var recarregando = false;
    var formAlterado = false;
    document.addEventListener("input", function (e) {
      if (e.target.closest && e.target.closest("form[method=post]")) formAlterado = true;
    }, true);

    navigator.serviceWorker.register(swUrl, { scope: "/", updateViaCache: "none" }).then(function (reg) {
      // procura versão nova ao voltar para o app e a cada 30 min
      document.addEventListener("visibilitychange", function () {
        if (document.visibilityState === "visible") reg.update();
      });
      setInterval(function () { reg.update(); }, 30 * 60 * 1000);
    }).catch(function () {});

    // nova versão ativada: recarrega sozinho, a menos que haja formulário sendo preenchido
    navigator.serviceWorker.addEventListener("controllerchange", function () {
      if (!tinhaControle || recarregando) { tinhaControle = true; return; }
      if (formAlterado) {
        var aviso = document.getElementById("aviso-versao");
        if (aviso) aviso.hidden = false;
      } else {
        recarregando = true;
        location.reload();
      }
    });

    // ao sair, apaga as páginas guardadas no aparelho
    document.querySelectorAll('form[action$="/logout"]').forEach(function (f) {
      f.addEventListener("submit", function () {
        if (navigator.serviceWorker.controller) navigator.serviceWorker.controller.postMessage("limpar-paginas");
      });
    });
  }
})();
