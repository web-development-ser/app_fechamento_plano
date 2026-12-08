"""Notificações: sino (JSON) e WebSocket em tempo real."""
import json
import queue
import time

from flask import Blueprint, current_app, g, jsonify, session
from simple_websocket import ConnectionClosed

from app import db
from app.models import notificacao
from app.realtime import hub, sock
from app.security import json_login_required, sessao_expirada

bp = Blueprint("notificacoes", __name__, url_prefix="/notificacoes")

PING_SEGUNDOS = 25


@bp.route("/")
@json_login_required
def listar():
    uid = g.user["id"]
    return jsonify({"nao_lidas": notificacao.nao_lidas(uid),
                    "itens": [notificacao.serializar(n) for n in notificacao.listar(uid)]})


@bp.route("/contagem")
@json_login_required
def contagem():
    """Fallback do WebSocket (consulta periódica). Não conta como atividade do usuário."""
    return jsonify({"nao_lidas": notificacao.nao_lidas(g.user["id"])})


@bp.route("/<int:notificacao_id>/lida", methods=["POST"])
@json_login_required
def lida(notificacao_id):
    notificacao.marcar_lida(notificacao_id, g.user["id"])
    db.commit()
    return jsonify({"nao_lidas": notificacao.nao_lidas(g.user["id"])})


@bp.route("/lidas", methods=["POST"])
@json_login_required
def todas_lidas():
    notificacao.marcar_todas(g.user["id"])
    db.commit()
    return jsonify({"nao_lidas": 0})


def _consultar(funcao, *args):
    """Usa uma conexão curta ao banco: o WebSocket fica aberto por horas e não deve prender conexão."""
    try:
        return funcao(*args)
    finally:
        db.close_conn()


def _encerrar_por_sessao(conexao):
    """Avisa e espera o navegador fechar (até 3 s): fechar na hora pode descartar a mensagem."""
    conexao.send(json.dumps({"tipo": "sessao_expirada"}))
    try:
        conexao.receive(timeout=3)
    except ConnectionClosed:
        pass


@sock.route("/ws", bp=bp)
def ws(conexao):
    if g.get("user") is None:
        _encerrar_por_sessao(conexao)
        return
    uid = g.user["id"]
    hub.iniciar(current_app.config["DATABASE_URL"])
    fila = hub.inscrever(uid)
    ultima = session.get("ultima_atividade") or time.time()
    limite = current_app.config.get("SESSION_IDLE_SECONDS", 7200)
    try:
        conexao.send(json.dumps({"tipo": "contagem", "nao_lidas": _consultar(notificacao.nao_lidas, uid)}))
        while True:
            try:
                evento = fila.get(timeout=PING_SEGUNDOS)
            except queue.Empty:
                if time.time() - ultima > limite or sessao_expirada():
                    _encerrar_por_sessao(conexao)
                    return
                conexao.send(json.dumps({"tipo": "ping"}))
                continue
            n = _consultar(notificacao.buscar, evento["id"], uid)
            if n is None:
                continue
            conexao.send(json.dumps({
                "tipo": "nova",
                "notificacao": notificacao.serializar(n),
                "nao_lidas": _consultar(notificacao.nao_lidas, uid),
            }))
    except ConnectionClosed:
        pass
    finally:
        hub.cancelar(uid, fila)
