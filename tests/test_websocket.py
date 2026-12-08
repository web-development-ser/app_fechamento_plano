"""Notificação em tempo real por WebSocket, com servidor HTTP real (werkzeug) e PostgreSQL LISTEN/NOTIFY."""
import json
import threading
import time

import pytest
from simple_websocket import Client
from werkzeug.serving import make_server

from tests.conftest import criar_usuario, csrf, login


@pytest.fixture
def servidor(app):
    srv = make_server("127.0.0.1", 0, app, threaded=True)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"127.0.0.1:{srv.server_port}"
    srv.shutdown()


def _cookie_sessao(client):
    return f"session={client.get_cookie('session').value}"


def _receber(ws, tipo, timeout=10):
    fim = time.time() + timeout
    while time.time() < fim:
        msg = ws.receive(timeout=max(0.1, fim - time.time()))
        if msg is None:
            continue
        dados = json.loads(msg)
        if dados["tipo"] == tipo:
            return dados
    raise AssertionError(f"mensagem '{tipo}' não chegou em {timeout}s")


def test_gestor_recebe_notificacao_em_tempo_real(app, servidor):
    criar_usuario(app)
    gestor_id = criar_usuario(app, "gest", "segredo1", "USUARIO", nome="Gustavo", papeis=["GESTOR"])
    criar_usuario(app, "conf", "segredo1", "USUARIO", nome="Carla", papeis=["CONFERENTE"])
    gestor, conferente = app.test_client(), app.test_client()
    login(gestor, "gest", "segredo1")
    login(conferente, "conf", "segredo1")

    ws = Client.connect(f"ws://{servidor}/notificacoes/ws", headers={"Cookie": _cookie_sessao(gestor)})
    try:
        assert _receber(ws, "contagem")["nao_lidas"] == 0
        time.sleep(0.5)  # ouvinte LISTEN do processo já ativo
        r = conferente.post("/requisicoes/nova", data={
            "_csrf": csrf(conferente), "programa": "326364", "documento": "9", "produto": "SKU-1",
            "check_especial": "nao", "centro_custo": "Pintura", "qtd_pares": "10", "qtd_pares_aberto": "2",
            "motivo": "Pares a menor", "gestor_id": str(gestor_id)})
        assert r.status_code == 302
        msg = _receber(ws, "nova")
        assert msg["nao_lidas"] == 1
        assert msg["notificacao"]["titulo"].startswith("Nova solicitação #1")
        assert "Carla" in msg["notificacao"]["mensagem"] and msg["notificacao"]["url"] == "/supervisao/1"
    finally:
        ws.close()


def test_websocket_sem_login_avisa_sessao_expirada(app, servidor):
    criar_usuario(app)
    ws = Client.connect(f"ws://{servidor}/notificacoes/ws")
    try:
        assert _receber(ws, "sessao_expirada", timeout=5)
    finally:
        ws.close()


def test_conferente_nao_recebe_notificacao_do_gestor(app, servidor):
    criar_usuario(app)
    gestor_id = criar_usuario(app, "gest", "segredo1", "USUARIO", papeis=["GESTOR"])
    criar_usuario(app, "conf", "segredo1", "USUARIO", papeis=["CONFERENTE"])
    conferente = app.test_client()
    login(conferente, "conf", "segredo1")
    ws = Client.connect(f"ws://{servidor}/notificacoes/ws", headers={"Cookie": _cookie_sessao(conferente)})
    try:
        _receber(ws, "contagem")
        time.sleep(0.5)
        conferente.post("/requisicoes/nova", data={
            "_csrf": csrf(conferente), "programa": "1", "documento": "1", "produto": "X", "check_especial": "nao",
            "centro_custo": "Pintura", "qtd_pares": "1", "qtd_pares_aberto": "0", "motivo": "m",
            "gestor_id": str(gestor_id)})
        with pytest.raises(AssertionError):
            _receber(ws, "nova", timeout=3)  # a notificação é só do gestor selecionado
    finally:
        ws.close()
