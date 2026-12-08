"""SQL da tabela usuarios. Nunca retorna senha_hash fora de buscar_para_login."""
from werkzeug.security import check_password_hash, generate_password_hash

from app import db

PERFIS = ("ADMIN", "USUARIO")
# papéis acumuláveis (migration 006); ADMIN tem acesso a tudo independentemente dos papéis
PAPEIS = {"CONFERENTE": "Conferente", "GESTOR": "Gestor / Supervisão", "TEGAD": "TEGAD"}
PAPEIS_PADRAO = ("TEGAD",)  # usuários criados sem papel explícito (scripts/testes) seguem no atendimento atual
SENHA_MIN = 6


def validar_nova_senha(senha, confirmacao):
    """Política de senha única para admin e autoatendimento. Retorna mensagem de erro ou None."""
    if len(senha or "") < SENHA_MIN:
        return f"A nova senha deve ter ao menos {SENHA_MIN} caracteres."
    if senha != confirmacao:
        return "A confirmação não confere com a nova senha."
    return None
_CAMPOS = "id, nome, usuario, perfil, papeis, ativo, criado_em, atualizado_em"


def tem_papel(user, papel):
    """ADMIN pode tudo; demais precisam ter o papel."""
    if not user:
        return False
    return user["perfil"] == "ADMIN" or papel in (user.get("papeis") or [])


def normalizar_papeis(papeis):
    return sorted({p for p in (papeis or []) if p in PAPEIS})


def listar_por_papel(papel):
    """Usuários ativos com o papel (ADMIN não entra automaticamente: precisa ter o papel marcado)."""
    return db.query(
        f"SELECT {_CAMPOS} FROM usuarios WHERE ativo AND %s = ANY(papeis) ORDER BY nome", (papel,))


def buscar_por_id(user_id):
    return db.query_one(f"SELECT {_CAMPOS} FROM usuarios WHERE id = %s", (user_id,))


def listar():
    return db.query(f"SELECT {_CAMPOS} FROM usuarios ORDER BY ativo DESC, nome")


def usuario_existe(usuario, ignorar_id=None):
    row = db.query_one(
        "SELECT 1 FROM usuarios WHERE lower(usuario) = lower(%s) AND id IS DISTINCT FROM %s",
        (usuario, ignorar_id),
    )
    return row is not None


def autenticar(usuario, senha):
    """Retorna (user, motivo_erro). Mensagem genérica para não revelar se o usuário existe."""
    row = db.query_one(
        f"SELECT {_CAMPOS}, senha_hash FROM usuarios WHERE lower(usuario) = lower(%s)", (usuario,)
    )
    if row is None or not check_password_hash(row["senha_hash"], senha):
        return None, "Usuário ou senha inválidos."
    if not row["ativo"]:
        return None, "Usuário inativo. Procure o administrador."
    row.pop("senha_hash")
    return row, None


def criar(nome, usuario, senha, perfil, criado_por=None, papeis=None):
    papeis = normalizar_papeis(PAPEIS_PADRAO if papeis is None else papeis)
    row = db.query_one(
        "INSERT INTO usuarios (nome, usuario, senha_hash, perfil, papeis, criado_por)"
        " VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
        (nome, usuario, generate_password_hash(senha), perfil, papeis, criado_por),
    )
    return row["id"]


def atualizar(user_id, nome, usuario, perfil, por, papeis=None):
    if papeis is None:
        return db.execute(
            "UPDATE usuarios SET nome = %s, usuario = %s, perfil = %s,"
            " atualizado_em = now(), atualizado_por = %s WHERE id = %s",
            (nome, usuario, perfil, por, user_id),
        )
    return db.execute(
        "UPDATE usuarios SET nome = %s, usuario = %s, perfil = %s, papeis = %s,"
        " atualizado_em = now(), atualizado_por = %s WHERE id = %s",
        (nome, usuario, perfil, normalizar_papeis(papeis), por, user_id),
    )


def redefinir_senha(user_id, senha, por):
    return db.execute(
        "UPDATE usuarios SET senha_hash = %s, atualizado_em = now(), atualizado_por = %s WHERE id = %s",
        (generate_password_hash(senha), por, user_id),
    )


def definir_ativo(user_id, ativo, por):
    return db.execute(
        "UPDATE usuarios SET ativo = %s, atualizado_em = now(), atualizado_por = %s WHERE id = %s",
        (ativo, por, user_id),
    )
