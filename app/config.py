import os

from dotenv import load_dotenv

load_dotenv()


def normalizar_dsn(url):
    """Aceita o formato SQLAlchemy (postgresql+psycopg://, postgresql+psycopg2://) e devolve o do libpq."""
    if not url:
        return url
    for prefixo in ("postgresql+psycopg2://", "postgresql+psycopg://", "postgres://"):
        if url.startswith(prefixo):
            return "postgresql://" + url[len(prefixo):]
    return url


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY")
    DATABASE_URL = normalizar_dsn(os.environ.get("DATABASE_URL"))
    MAX_CONTENT_LENGTH = int(os.environ.get("MAX_UPLOAD_MB", "10")) * 1024 * 1024
    DEBUG = os.environ.get("FLASK_DEBUG", "0") == "1"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PAGE_SIZE = 50
    # aplica migrations pendentes ao iniciar (qualquer forma de execução: run.py, flask run, gunicorn)
    AUTO_MIGRATE = os.environ.get("AUTO_MIGRATE", "1") == "1"
    # sessão: encerra após 2 h sem atividade do usuário (spec 11); cookie expira em 12 h no máximo
    SESSION_IDLE_SECONDS = int(os.environ.get("SESSION_IDLE_MINUTES", "120")) * 60
    PERMANENT_SESSION_LIFETIME = 12 * 60 * 60
    # atrás de um proxy HTTPS (opcional, desligado por padrão): confia em X-Forwarded-Proto/For de 1 salto
    TRUST_PROXY = os.environ.get("TRUST_PROXY", "0") == "1"
    # cookie de sessão só por HTTPS quando servido pelo proxy
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "0") == "1"
