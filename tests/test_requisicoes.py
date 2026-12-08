"""Spec 11 — Módulo de Requisição de Itens: solicitação, supervisão, atendimento TEGAD, consulta,
papéis, sessão por inatividade e notificações."""
import html as html_lib
import time

from tests.conftest import criar_usuario, csrf, login
from tests.test_atendimento_importacao import CAB, _importar, _linha, _xlsx


def _cliente(app, usuario, papeis, perfil="USUARIO", nome=None):
    uid = criar_usuario(app, usuario, "segredo1", perfil, nome=nome or usuario.title(), papeis=papeis)
    c = app.test_client()
    login(c, usuario, "segredo1")
    return c, uid


def _equipe(app):
    """Conferente, dois gestores, equipe TEGAD."""
    criar_usuario(app)  # admin (id 1)
    conf, conf_id = _cliente(app, "conf", ["CONFERENTE"], nome="Carla Conferente")
    gest, gest_id = _cliente(app, "gest", ["GESTOR"], nome="Gustavo Gestor")
    outro_gest, outro_id = _cliente(app, "gest2", ["GESTOR"], nome="Outro Gestor")
    tegad, tegad_id = _cliente(app, "tegad", ["TEGAD"], nome="Tiago Tegad")
    return {"conf": conf, "gest": gest, "gest2": outro_gest, "tegad": tegad,
            "conf_id": conf_id, "gest_id": gest_id, "gest2_id": outro_id, "tegad_id": tegad_id}


def _form(gestor_id, **extra):
    base = {"programa": "326364", "documento": "9", "produto": "SKU-1", "check_especial": "nao",
            "centro_custo": "Montagem", "qtd_pares": "120", "qtd_pares_aberto": "30",
            "motivo": "Pares a menor", "descricao": "conferência do lote", "gestor_id": str(gestor_id)}
    base.update(extra)
    return base


def _solicitar(c, gestor_id, **extra):
    return c.post("/requisicoes/nova", data={"_csrf": csrf(c), **_form(gestor_id, **extra)})


def _q(app, sql, params=()):
    from app import db
    with app.app_context():
        return db.query(sql, params)


def _texto(r):
    return html_lib.unescape(r.get_data(as_text=True))


# ---------------- papéis / permissões ----------------

def test_papeis_controlam_acesso_e_pagina_inicial(app):
    e = _equipe(app)
    assert e["conf"].get("/atendimento/").status_code == 403          # atendimento atual é da equipe TEGAD
    assert e["conf"].get("/supervisao/").status_code == 403
    assert e["conf"].get("/tegad/requisicoes/").status_code == 403
    assert e["gest"].get("/requisicoes/nova").status_code == 403       # gestor não solicita
    assert e["tegad"].get("/supervisao/").status_code == 403
    assert e["tegad"].get("/atendimento/").status_code == 200
    for nome, destino in (("conf", "/requisicoes/nova"), ("gest", "/supervisao/"), ("tegad", "/atendimento/")):
        assert e[nome].get("/").headers["Location"].endswith(destino)
    hub = _texto(e["conf"].get("/requisicoes/"))
    assert "Solicitação de itens" in hub and "Atendimento da supervisão" not in hub


def test_admin_define_papeis(app, admin_client):
    r = admin_client.post("/admin/usuarios/novo", data={
        "_csrf": csrf(admin_client), "nome": "Ana", "usuario": "ana", "perfil": "USUARIO",
        "senha": "segredo1", "confirmacao": "segredo1", "papeis": ["CONFERENTE", "GESTOR", "INVALIDO"]})
    assert r.status_code == 302
    assert _q(app, "SELECT papeis FROM usuarios WHERE usuario='ana'")[0]["papeis"] == ["CONFERENTE", "GESTOR"]
    uid = _q(app, "SELECT id FROM usuarios WHERE usuario='ana'")[0]["id"]
    admin_client.post(f"/admin/usuarios/{uid}", data={"_csrf": csrf(admin_client), "nome": "Ana", "usuario": "ana",
                                                      "perfil": "USUARIO", "papeis": ["TEGAD"]})
    assert _q(app, "SELECT papeis FROM usuarios WHERE id=%s", (uid,))[0]["papeis"] == ["TEGAD"]


# ---------------- 1. solicitação ----------------

def test_validacoes_da_solicitacao(app):
    e = _equipe(app)
    r = _solicitar(e["conf"], e["gest_id"], produto="", centro_custo="X", qtd_pares="0", qtd_pares_aberto="5",
                   check_especial="")
    t = _texto(r)
    assert r.status_code == 400
    assert "Produto é obrigatório" in t and "Selecione o Centro de Custo" in t and "Check Especial" in t
    assert "Quantidade de Pares: valor deve estar entre 1" in t
    r = _solicitar(e["conf"], e["gest_id"], qtd_pares="10", qtd_pares_aberto="11")
    assert "não pode ser maior que a Quantidade de Pares" in _texto(r)
    r = _solicitar(e["conf"], e["tegad_id"])  # usuário sem papel de gestor
    assert "Selecione o gestor responsável" in _texto(r)
    assert _q(app, "SELECT count(*) n FROM requisicoes")[0]["n"] == 0


def test_preview_na_base_de_atendimento(app):
    e = _equipe(app)
    admin = app.test_client()
    login(admin)
    _importar(admin, _xlsx([CAB, _linha(354271, "SKU-A", orig=326364, doc=9), _linha(354272, "SKU-B", orig=326364, doc=9)]))
    t = _texto(e["conf"].get("/requisicoes/preview?programa= 326364 &documento=9"))
    assert "2 item(ns) encontrado(s) na base de Atendimento" in t and "SKU-A" in t and "Usar como Produto" in t
    t = _texto(e["conf"].get("/requisicoes/preview?programa=1&documento=1"))
    assert "Nenhum item encontrado" in t and "pode ser registrada mesmo assim" in t


def test_criar_solicitacao_gera_pendente_historico_e_notificacao(app):
    e = _equipe(app)
    r = _solicitar(e["conf"], e["gest_id"], check_especial="sim")
    assert r.status_code == 302
    req = _q(app, "SELECT * FROM requisicoes")[0]
    assert req["status"] == "PENDENTE_APROVACAO" and req["check_especial"] is True
    assert req["criado_por"] == e["conf_id"] and req["gestor_id"] == e["gest_id"] and req["programa"] == "326364"
    hist = _q(app, "SELECT * FROM requisicao_historico")
    assert len(hist) == 1 and hist[0]["acao"] == "criar" and hist[0]["usuario_id"] == e["conf_id"]
    notif = _q(app, "SELECT * FROM notificacoes")
    assert len(notif) == 1 and notif[0]["usuario_id"] == e["gest_id"]  # só o gestor selecionado
    assert f"/supervisao/{req['id']}" in notif[0]["url"] and notif[0]["evento_chave"] == f"nova_requisicao:{req['id']}"
    t = _texto(e["conf"].get(r.headers["Location"]))
    assert "Pendente de Aprovação" in t and "Carla Conferente" in t and "Gustavo Gestor" in t


def test_duplicidade_bloqueia_so_solicitacao_aberta(app):
    e = _equipe(app)
    _solicitar(e["conf"], e["gest_id"])
    r = _solicitar(e["conf"], e["gest_id"], produto="OUTRO", documento=" 9 ")
    assert r.status_code == 400 and "em aberto" in _texto(r)
    assert "#1" in _texto(e["conf"].get("/requisicoes/preview?programa=326364&documento=9"))
    # gestor reprova -> encerrada -> nova solicitação liberada e ligada à anterior
    e["gest"].post("/supervisao/1", data={"_csrf": csrf(e["gest"]), "acao": "reprovar", "observacao": "sem saldo"})
    t = _texto(e["conf"].get("/requisicoes/preview?programa=326364&documento=9"))
    assert "encerrada" in t
    assert _solicitar(e["conf"], e["gest_id"]).status_code == 302
    nova = _q(app, "SELECT * FROM requisicoes WHERE id = 2")[0]
    assert nova["requisicao_anterior_id"] == 1 and nova["status"] == "PENDENTE_APROVACAO"


def test_indice_do_banco_impede_duas_abertas(app):
    """Mesmo sem a checagem da tela, o banco não aceita duas solicitações abertas iguais."""
    import pytest

    from app import db
    from app.models import requisicao as rm
    e = _equipe(app)
    conf = {"id": e["conf_id"], "nome": "Carla"}
    dados = {k: v for k, v in _form(e["gest_id"]).items()}
    dados.update(check_especial=False, qtd_pares=10, qtd_pares_aberto=1, gestor_id=e["gest_id"])
    with app.app_context():
        rm.criar(dados, conf)
        db.commit()
        with pytest.raises(rm.RequisicaoDuplicada):
            rm.criar(dados, conf)


# ---------------- 2. supervisão ----------------

def test_supervisao_aprova_ou_reprova(app):
    e = _equipe(app)
    _solicitar(e["conf"], e["gest_id"])
    _solicitar(e["conf"], e["gest_id"], programa="111", documento="1")
    lista = _texto(e["gest"].get("/supervisao/"))
    assert "2 solicitação(ões) pendente(s)" in lista
    assert "0 solicitação(ões)" in _texto(e["gest2"].get("/supervisao/"))  # outro gestor não vê
    assert e["gest2"].get("/supervisao/1").status_code == 403             # nem decide

    r = e["gest"].post("/supervisao/1", data={"_csrf": csrf(e["gest"]), "acao": "reprovar", "observacao": ""})
    assert r.status_code == 400 and "observação da reprovação" in _texto(r)
    e["gest"].post("/supervisao/1", data={"_csrf": csrf(e["gest"]), "acao": "aprovar"})
    e["gest"].post("/supervisao/2", data={"_csrf": csrf(e["gest"]), "acao": "reprovar", "observacao": "duplicado"})
    st = {r["id"]: r["status"] for r in _q(app, "SELECT id, status FROM requisicoes")}
    assert st == {1: "APROVADA", 2: "REPROVADA_SUPERVISAO"}
    # decidir de novo não é possível
    r = e["gest"].post("/supervisao/1", data={"_csrf": csrf(e["gest"]), "acao": "reprovar", "observacao": "x"})
    assert "não está mais na etapa" in _texto(r)
    # reprovada não chega à equipe TEGAD
    fila = _texto(e["tegad"].get("/tegad/requisicoes/"))
    assert "1 solicitação(ões) aprovada(s)" in fila and "/tegad/requisicoes/2" not in fila
    assert e["tegad"].get("/tegad/requisicoes/2").status_code == 200  # abre, mas sem ações
    r = e["tegad"].post("/tegad/requisicoes/2", data={"_csrf": csrf(e["tegad"]), "acao": "atender"})
    assert "não está mais na etapa" in _texto(r)


# ---------------- 3. atendimento TEGAD ----------------

def test_atendimento_tegad_acoes(app):
    e = _equipe(app)
    for prog in ("1", "2", "3", "4"):
        _solicitar(e["conf"], e["gest_id"], programa=prog)
    for rid in (1, 2, 3, 4):
        e["gest"].post(f"/supervisao/{rid}", data={"_csrf": csrf(e["gest"]), "acao": "aprovar"})
    tk = csrf(e["tegad"])
    # atendido, com números
    r = e["tegad"].post("/tegad/requisicoes/1", data={"_csrf": tk, "acao": "atender", "numero_reposicao": "REP-10",
                                                      "numero_transferencia": "TRF-20"})
    assert r.status_code == 302
    # reprovar e privilégio exigem justificativa
    for acao in ("reprovar", "privilegio"):
        r = e["tegad"].post("/tegad/requisicoes/2", data={"_csrf": tk, "acao": acao, "privilegio_tipo": "aprovar"})
        assert r.status_code == 400 and "justificativa" in _texto(r)
    e["tegad"].post("/tegad/requisicoes/2", data={"_csrf": tk, "acao": "reprovar", "observacao": "item inexistente"})
    e["tegad"].post("/tegad/requisicoes/3", data={"_csrf": tk, "acao": "privilegio", "privilegio_tipo": "aprovar",
                                                  "observacao": "liberação da gerência"})
    r = e["tegad"].post("/tegad/requisicoes/4", data={"_csrf": tk, "acao": "privilegio", "privilegio_tipo": "manter",
                                                      "observacao": "aguardando material"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/tegad/requisicoes/4")
    e["tegad"].post("/tegad/requisicoes/4", data={"_csrf": tk, "acao": "salvar_numeros", "numero_reposicao": "REP-44"})

    rows = {r["id"]: r for r in _q(app, "SELECT * FROM requisicoes")}
    assert rows[1]["status"] == "ATENDIDA" and rows[1]["numero_reposicao"] == "REP-10" \
        and rows[1]["numero_transferencia"] == "TRF-20" and rows[1]["atualizado_por"] == e["tegad_id"]
    assert rows[2]["status"] == "REPROVADA_ATENDIMENTO"
    assert rows[3]["status"] == "ATENDIDA_PRIVILEGIO"
    assert rows[4]["status"] == "EM_ATENDIMENTO" and rows[4]["numero_reposicao"] == "REP-44"
    # em andamento continua na fila TEGAD; encerradas saem
    fila = _texto(e["tegad"].get("/tegad/requisicoes/"))
    assert "/tegad/requisicoes/4" in fila and "/tegad/requisicoes/1" not in fila
    # histórico completo com usuário e justificativa
    hist = _q(app, "SELECT acao, status_novo, observacao, usuario_nome FROM requisicao_historico"
                   " WHERE requisicao_id = 4 ORDER BY id")
    assert [h["acao"] for h in hist] == ["criar", "aprovar_supervisao", "privilegio_manter", "atualizar_numeros"]
    assert hist[2]["observacao"] == "aguardando material" and hist[2]["usuario_nome"] == "Tiago Tegad"
    det = _texto(e["conf"].get("/requisicoes/4"))
    assert "Mantido em andamento (privilégio)" in det and "aguardando material" in det and "REP-44" in det


# ---------------- 4. consulta rápida ----------------

def test_consulta_rapida_filtros_combinados(app):
    e = _equipe(app)
    _solicitar(e["conf"], e["gest_id"], programa="100", documento="1", centro_custo="Pintura")
    _solicitar(e["conf"], e["gest_id"], programa="100", documento="2", centro_custo="Montagem")
    _solicitar(e["conf"], e["gest_id"], programa="200", documento="1", centro_custo="Pintura")
    e["gest"].post("/supervisao/3", data={"_csrf": csrf(e["gest"]), "acao": "reprovar", "observacao": "x"})
    c = e["tegad"]
    assert "2 solicitação(ões)" in _texto(c.get("/requisicoes/consulta"))  # padrão: em andamento
    assert "1 solicitação(ões)" in _texto(c.get("/requisicoes/consulta?programa=100&centro_custo=Pintura"))
    assert "1 solicitação(ões)" in _texto(c.get("/requisicoes/consulta?situacao=encerradas"))
    assert "3 solicitação(ões)" in _texto(c.get("/requisicoes/consulta?situacao=todas"))
    from app.models.mapeamento import agora
    hoje = agora().date().isoformat()
    assert "2 solicitação(ões)" in _texto(c.get(f"/requisicoes/consulta?data={hoje}&programa=100"))
    assert "0 solicitação(ões)" in _texto(c.get("/requisicoes/consulta?data=2020-01-01"))
    assert c.get("/requisicoes/consulta?data=xx&centro_custo=ZZ&situacao=nada").status_code == 200


# ---------------- 5. sessão por inatividade ----------------

def test_sessao_expira_apos_inatividade(app):
    criar_usuario(app)
    c = app.test_client()
    login(c)
    assert c.get("/requisicoes/").status_code == 200
    with c.session_transaction() as s:
        s["ultima_atividade"] = time.time() - (2 * 60 * 60 + 5)  # 2 h e 5 s sem atividade
    r = c.get("/requisicoes/")
    assert r.status_code == 302 and "/login" in r.headers["Location"]
    assert c.get("/requisicoes/").status_code == 302  # exige nova autenticação


def test_consulta_do_sino_nao_mantem_sessao_viva(app):
    criar_usuario(app)
    c = app.test_client()
    login(c)
    with c.session_transaction() as s:
        antes = s["ultima_atividade"] = time.time() - 600
    assert c.get("/notificacoes/contagem").status_code == 200
    with c.session_transaction() as s:
        assert s["ultima_atividade"] == antes  # requisição automática não conta como atividade
    with c.session_transaction() as s:
        s["ultima_atividade"] = time.time() - 3 * 60 * 60
    r = c.get("/notificacoes/contagem")
    assert r.status_code == 401 and r.get_json()["erro"] == "sessao_expirada"


# ---------------- notificações ----------------

def test_notificacoes_lista_contagem_e_lida(app):
    e = _equipe(app)
    _solicitar(e["conf"], e["gest_id"])
    _solicitar(e["conf"], e["gest_id"], programa="999")
    g = e["gest"]
    assert g.get("/notificacoes/contagem").get_json() == {"nao_lidas": 2}
    dados = g.get("/notificacoes/").get_json()
    assert dados["nao_lidas"] == 2 and dados["itens"][0]["titulo"].startswith("Nova solicitação")
    nid = dados["itens"][0]["id"]
    tk = csrf(g)
    assert g.post(f"/notificacoes/{nid}/lida", headers={"X-CSRF-Token": tk}).get_json() == {"nao_lidas": 1}
    assert g.post("/notificacoes/lidas").status_code == 400  # sem token CSRF
    assert g.post("/notificacoes/lidas", headers={"X-CSRF-Token": tk}).get_json() == {"nao_lidas": 0}
    assert e["conf"].get("/notificacoes/contagem").get_json() == {"nao_lidas": 0}  # cada um só vê as suas
    # o conferente não consegue marcar a notificação do gestor
    e["conf"].post(f"/notificacoes/{nid}/lida", headers={"X-CSRF-Token": csrf(e["conf"])})


def test_notificacao_duplicada_nao_e_criada(app):
    from app import db
    from app.models import notificacao
    criar_usuario(app)
    with app.app_context():
        assert notificacao.criar(1, "t", "m", "/x", "evento:1") is not None
        assert notificacao.criar(1, "t", "m", "/x", "evento:1") is None
        db.commit()
        assert db.query_one("SELECT count(*) n FROM notificacoes")["n"] == 1
