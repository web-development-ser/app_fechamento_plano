"""Notificações por usuário. A entrega em tempo real usa LISTEN/NOTIFY do PostgreSQL + WebSocket (app/realtime.py)."""
import json

from app import db

CANAL = "tegad_notificacoes"


def criar(usuario_id, titulo, mensagem, url, evento_chave, requisicao_id=None):
    """Cria a notificação uma única vez por (usuário, evento). O aviso em tempo real sai no commit (pg_notify)."""
    row = db.query_one(
        "INSERT INTO notificacoes (usuario_id, titulo, mensagem, url, requisicao_id, evento_chave)"
        " VALUES (%s, %s, %s, %s, %s, %s)"
        " ON CONFLICT ON CONSTRAINT uq_notificacao_evento DO NOTHING RETURNING id",
        (usuario_id, titulo[:150], mensagem[:300], url, requisicao_id, evento_chave[:120]),
    )
    if row is None:
        return None  # evento já notificado: evita duplicidade
    db.execute("SELECT pg_notify(%s, %s)", (CANAL, json.dumps({"usuario_id": usuario_id, "id": row["id"]})))
    return row["id"]


def buscar(notificacao_id, usuario_id):
    return db.query_one(
        "SELECT id, titulo, mensagem, url, criado_em, lida_em FROM notificacoes WHERE id = %s AND usuario_id = %s",
        (notificacao_id, usuario_id),
    )


def listar(usuario_id, limite=15):
    return db.query(
        "SELECT id, titulo, mensagem, url, criado_em, lida_em FROM notificacoes WHERE usuario_id = %s"
        " ORDER BY criado_em DESC, id DESC LIMIT %s",
        (usuario_id, limite),
    )


def nao_lidas(usuario_id):
    return db.query_one(
        "SELECT count(*) AS n FROM notificacoes WHERE usuario_id = %s AND lida_em IS NULL", (usuario_id,))["n"]


def marcar_lida(notificacao_id, usuario_id):
    return db.execute(
        "UPDATE notificacoes SET lida_em = now() WHERE id = %s AND usuario_id = %s AND lida_em IS NULL",
        (notificacao_id, usuario_id),
    )


def marcar_todas(usuario_id):
    return db.execute(
        "UPDATE notificacoes SET lida_em = now() WHERE usuario_id = %s AND lida_em IS NULL", (usuario_id,))


def serializar(n):
    return {
        "id": n["id"], "titulo": n["titulo"], "mensagem": n["mensagem"], "url": n["url"],
        "criado_em": n["criado_em"].isoformat() if n["criado_em"] else None,
        "lida": n["lida_em"] is not None,
    }
