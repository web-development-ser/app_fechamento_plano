from app.config import normalizar_dsn


def test_normaliza_url_sqlalchemy_para_libpq():
    assert normalizar_dsn("postgresql+psycopg://u:p@h:5432/db") == "postgresql://u:p@h:5432/db"
    assert normalizar_dsn("postgresql+psycopg2://u:p@h/db") == "postgresql://u:p@h/db"
    assert normalizar_dsn("postgres://u:p@h/db") == "postgresql://u:p@h/db"
    assert normalizar_dsn("postgresql://u:p@h/db") == "postgresql://u:p@h/db"
    assert normalizar_dsn(None) is None


def test_app_aplica_migrations_pendentes_ao_iniciar():
    """Evita o erro 'column papeis does not exist' quando o servidor é iniciado sem o run.py/Docker."""
    from tests.conftest import TEST_DB
    if not TEST_DB:
        import pytest
        pytest.skip("TEST_DATABASE_URL não configurado")
    from app import create_app
    from app.db import connect
    with connect(TEST_DB) as c:  # banco de testes descartável: volta ao estado "sem migrations"
        c.execute("DROP SCHEMA public CASCADE")
        c.execute("CREATE SCHEMA public")
        c.commit()
    create_app({"SECRET_KEY": "x", "DATABASE_URL": TEST_DB, "AUTO_MIGRATE": True})
    with connect(TEST_DB) as c:
        nomes = [r["nome"] for r in c.execute("SELECT nome FROM schema_migrations ORDER BY nome").fetchall()]
        assert nomes[0] == "001_init.sql" and "006_requisicoes.sql" in nomes
        assert c.execute("SELECT 1 FROM information_schema.columns"
                         " WHERE table_name='usuarios' AND column_name='papeis'").fetchone()
