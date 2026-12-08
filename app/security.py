"""Sessão, controle de acesso (perfil/papéis), inatividade e proteção CSRF."""
import secrets
import time
from functools import wraps

from flask import abort, current_app, flash, g, jsonify, redirect, request, session, url_for

from app.models import usuario as usuario_model

# requisições automáticas do navegador que NÃO contam como atividade do usuário
# (senão o sino de notificações manteria a sessão viva para sempre)
ENDPOINTS_SEGUNDO_PLANO = {
    "static", "auth.health", "pwa.manifest", "pwa.service_worker", "pwa.offline",
    "notificacoes.contagem", "notificacoes.ws", "notificacoes.listar",
}


def _limite_inatividade():
    return current_app.config.get("SESSION_IDLE_SECONDS", 2 * 60 * 60)


def sessao_expirada():
    ultima = session.get("ultima_atividade")
    return ultima is not None and time.time() - ultima > _limite_inatividade()


def registrar_atividade():
    session["ultima_atividade"] = time.time()


def load_current_user():
    """Carrega o usuário da sessão; encerra sessão inativa (2 h) ou de usuário inativo/removido."""
    g.user = None
    g.sessao_expirou = False
    user_id = session.get("user_id")
    if user_id is None or request.endpoint == "static":
        return
    if sessao_expirada():
        session.clear()
        g.sessao_expirou = True
        if request.endpoint not in ENDPOINTS_SEGUNDO_PLANO:
            flash("Sessão encerrada por inatividade. Entre novamente.", "aviso")
        return
    user = usuario_model.buscar_por_id(user_id)
    if user is None or not user["ativo"]:
        session.clear()
        flash("Sessão encerrada: usuário inativo ou inexistente.", "erro")
        return
    g.user = user
    if request.endpoint not in ENDPOINTS_SEGUNDO_PLANO:
        registrar_atividade()


def tem_papel(papel):
    return usuario_model.tem_papel(g.get("user"), papel)


def pagina_inicial(user):
    """Destino após o login, conforme o papel."""
    if usuario_model.tem_papel(user, "TEGAD"):
        return url_for("atendimento.lista")
    if usuario_model.tem_papel(user, "GESTOR"):
        return url_for("supervisao.lista")
    if usuario_model.tem_papel(user, "CONFERENTE"):
        return url_for("requisicoes.nova")
    return url_for("requisicoes.hub")


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if g.get("user") is None:
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)

    return wrapper


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapper(*args, **kwargs):
        if g.user["perfil"] != "ADMIN":
            abort(403)
        return view(*args, **kwargs)

    return wrapper


def papel_required(*papeis):
    """Exige ao menos um dos papéis (ADMIN sempre passa)."""
    def decorador(view):
        @wraps(view)
        @login_required
        def wrapper(*args, **kwargs):
            if not any(usuario_model.tem_papel(g.user, p) for p in papeis):
                abort(403)
            return view(*args, **kwargs)

        return wrapper

    return decorador


def json_login_required(view):
    """Para endpoints JSON: 401 em vez de redirecionar (o JS leva para o login)."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if g.get("user") is None:
            return jsonify({"erro": "sessao_expirada", "login": url_for("auth.login")}), 401
        return view(*args, **kwargs)

    return wrapper


def csrf_token():
    token = session.get("_csrf")
    if token is None:
        token = secrets.token_urlsafe(32)
        session["_csrf"] = token
    return token


def verify_csrf():
    if request.method != "POST":
        return
    sent = request.form.get("_csrf") or request.headers.get("X-CSRF-Token")
    expected = session.get("_csrf")
    if not sent or not expected or not secrets.compare_digest(sent, expected):
        abort(400, description="Token de segurança inválido. Recarregue a página e tente novamente.")
