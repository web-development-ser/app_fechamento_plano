"""Requisição de Itens: solicitação (Conferente) -> supervisão (Gestor) -> atendimento (TEGAD)."""
import psycopg

from app import db

CENTROS_CUSTO = ("Montagem", "Pintura", "Serigrafia", "Imp. Digital", "Embalagem")

STATUS = {
    "PENDENTE_APROVACAO": "Pendente de Aprovação",
    "APROVADA": "Aprovado",
    "REPROVADA_SUPERVISAO": "Reprovado (Supervisão)",
    "EM_ATENDIMENTO": "Em atendimento",
    "ATENDIDA": "Atendido",
    "ATENDIDA_PRIVILEGIO": "Atendido com privilégio",
    "REPROVADA_ATENDIMENTO": "Reprovado (TEGAD)",
}
ABERTOS = ("PENDENTE_APROVACAO", "APROVADA", "EM_ATENDIMENTO")  # bloqueiam nova solicitação (seção 8)
ENCERRADOS = ("REPROVADA_SUPERVISAO", "ATENDIDA", "ATENDIDA_PRIVILEGIO", "REPROVADA_ATENDIMENTO")
FILA_TEGAD = ("APROVADA", "EM_ATENDIMENTO")  # aprovadas pela supervisão, aguardando/em atendimento

ACOES = {
    "criar": "Solicitação registrada",
    "aprovar_supervisao": "Aprovado pela supervisão",
    "reprovar_supervisao": "Reprovado pela supervisão",
    "atender": "Atendido (TEGAD)",
    "reprovar_atendimento": "Reprovado no atendimento (TEGAD)",
    "privilegio_aprovar": "Aprovação com privilégio (excepcional)",
    "privilegio_manter": "Mantido em andamento (privilégio)",
    "atualizar_numeros": "Números de reposição/transferência atualizados",
}

_SELECT = (
    "SELECT r.*, s.nome AS solicitante_nome, gst.nome AS gestor_nome, a.nome AS atualizado_por_nome"
    " FROM requisicoes r"
    " JOIN usuarios s ON s.id = r.criado_por"
    " JOIN usuarios gst ON gst.id = r.gestor_id"
    " LEFT JOIN usuarios a ON a.id = r.atualizado_por"
)


class RequisicaoDuplicada(Exception):
    def __init__(self, existente):
        self.existente = existente
        super().__init__(
            f"Já existe a solicitação #{existente['id']} em aberto para o Programa {existente['programa']} / "
            f"Documento {existente['documento']} ({STATUS[existente['status']]}).")


class TransicaoInvalida(Exception):
    pass


def normalizar_chave(valor):
    return (valor or "").strip().upper()


def rotulo_status(codigo):
    return STATUS.get(codigo, codigo)


# ---------- validação / preview ----------

def buscar_aberta(programa, documento):
    return db.query_one(
        "SELECT id, programa, documento, status FROM requisicoes"
        " WHERE programa = %s AND documento = %s AND status = ANY(%s)",
        (normalizar_chave(programa), normalizar_chave(documento), list(ABERTOS)),
    )


def ultima_encerrada(programa, documento):
    return db.query_one(
        "SELECT id, status, criado_em FROM requisicoes WHERE programa = %s AND documento = %s"
        " AND status = ANY(%s) ORDER BY id DESC LIMIT 1",
        (normalizar_chave(programa), normalizar_chave(documento), list(ENCERRADOS)),
    )


def preview_atendimento(programa, documento, limite=20):
    """Itens da base de Atendimento com Prog. Orig. = Programa e Doc. Orig. = Documento."""
    return db.query(
        "SELECT id, programa, item, descricao, prog_orig, doc_orig, equipto, dt_solic, qtd_reposicao, status"
        " FROM agrupamento_registro"
        " WHERE upper(trim(prog_orig)) = %s AND upper(trim(doc_orig)) = %s ORDER BY id LIMIT %s",
        (normalizar_chave(programa), normalizar_chave(documento), limite),
    )


# ---------- escrita ----------

def _historico(requisicao_id, acao, de, para, observacao, usuario):
    db.execute(
        "INSERT INTO requisicao_historico (requisicao_id, acao, status_anterior, status_novo, observacao,"
        " usuario_id, usuario_nome) VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (requisicao_id, acao, de, para, observacao, usuario["id"], usuario["nome"]),
    )


def criar(dados, usuario):
    """Grava com status Pendente de Aprovação. Duplicidade em aberto barrada também pelo índice único."""
    programa, documento = normalizar_chave(dados["programa"]), normalizar_chave(dados["documento"])
    anterior = ultima_encerrada(programa, documento)
    params = {**dados, "programa": programa, "documento": documento,
              "anterior": anterior["id"] if anterior else None, "por": usuario["id"]}
    try:
        with db.get_conn().transaction():
            row = db.query_one(
                "INSERT INTO requisicoes (programa, documento, produto, check_especial, centro_custo, qtd_pares,"
                " qtd_pares_aberto, motivo, descricao, gestor_id, requisicao_anterior_id, criado_por)"
                " VALUES (%(programa)s, %(documento)s, %(produto)s, %(check_especial)s, %(centro_custo)s,"
                " %(qtd_pares)s, %(qtd_pares_aberto)s, %(motivo)s, %(descricao)s, %(gestor_id)s, %(anterior)s,"
                " %(por)s) RETURNING id",
                params,
            )
    except psycopg.errors.UniqueViolation:
        raise RequisicaoDuplicada(buscar_aberta(programa, documento)) from None
    _historico(row["id"], "criar", None, "PENDENTE_APROVACAO",
               f"Reaproveita a solicitação encerrada #{anterior['id']}" if anterior else None, usuario)
    return row["id"]


def mudar_status(requisicao_id, de_permitidos, novo, acao, observacao, usuario, campos=None):
    """Transição atômica: só altera se o status atual estiver em de_permitidos (evita ação concorrente)."""
    campos = campos or {}
    sets = ["status = %(novo)s", "atualizado_em = now()", "atualizado_por = %(por)s"]
    for coluna in ("numero_reposicao", "numero_transferencia"):
        if coluna in campos:
            sets.append(f"{coluna} = %({coluna})s")
    atual = db.query_one("SELECT status FROM requisicoes WHERE id = %s FOR UPDATE", (requisicao_id,))
    if atual is None or atual["status"] not in de_permitidos:
        raise TransicaoInvalida("A solicitação não está mais na etapa desta ação (outra pessoa pode ter agido).")
    db.execute(
        f"UPDATE requisicoes SET {', '.join(sets)} WHERE id = %(id)s",
        {**campos, "novo": novo, "por": usuario["id"], "id": requisicao_id},
    )
    _historico(requisicao_id, acao, atual["status"], novo, observacao, usuario)
    return atual["status"]


# ---------- leitura ----------

def buscar(requisicao_id):
    return db.query_one(_SELECT + " WHERE r.id = %s", (requisicao_id,))


def historico(requisicao_id):
    return db.query(
        "SELECT * FROM requisicao_historico WHERE requisicao_id = %s ORDER BY criado_em, id", (requisicao_id,))


def listar(filtros, limite=50, offset=0, gestor_id=None, status_em=None):
    """Lista com filtros combináveis: centro_custo, data (registro), programa, documento, situação."""
    conds, params = [], {"limite": limite, "offset": offset}
    if status_em is not None:
        conds.append("r.status = ANY(%(status_em)s)")
        params["status_em"] = list(status_em)
    situacao = filtros.get("situacao", "abertas")
    if situacao == "abertas":
        conds.append("r.status = ANY(%(abertos)s)")
        params["abertos"] = list(ABERTOS)
    elif situacao == "encerradas":
        conds.append("r.status = ANY(%(encerrados)s)")
        params["encerrados"] = list(ENCERRADOS)
    elif situacao in STATUS:
        conds.append("r.status = %(situacao)s")
        params["situacao"] = situacao
    if gestor_id is not None:
        conds.append("r.gestor_id = %(gestor_id)s")
        params["gestor_id"] = gestor_id
    if filtros.get("centro_custo") in CENTROS_CUSTO:
        conds.append("r.centro_custo = %(centro_custo)s")
        params["centro_custo"] = filtros["centro_custo"]
    if filtros.get("data"):
        conds.append("(r.criado_em AT TIME ZONE 'America/Sao_Paulo')::date = %(data)s")
        params["data"] = filtros["data"]
    for campo in ("programa", "documento"):
        if filtros.get(campo):
            conds.append(f"r.{campo} ILIKE %({campo})s")
            params[campo] = f"%{normalizar_chave(filtros[campo])}%"
    where = (" WHERE " + " AND ".join(conds)) if conds else ""
    total = db.query_one(f"SELECT count(*) AS n FROM requisicoes r{where}", params)["n"]
    rows = db.query(_SELECT + where + " ORDER BY r.criado_em DESC, r.id DESC LIMIT %(limite)s OFFSET %(offset)s",
                    params)
    return rows, total


def contar(status_em, gestor_id=None):
    sql = "SELECT count(*) AS n FROM requisicoes WHERE status = ANY(%s)"
    params = [list(status_em)]
    if gestor_id is not None:
        sql += " AND gestor_id = %s"
        params.append(gestor_id)
    return db.query_one(sql, params)["n"]
