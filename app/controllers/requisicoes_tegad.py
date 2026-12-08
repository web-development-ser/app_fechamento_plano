"""Atendimento da Solicitação (equipe TEGAD): somente solicitações aprovadas pela supervisão."""
import math

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for

from app import db
from app.models import auditoria
from app.models import requisicao as req_model
from app.security import papel_required

bp = Blueprint("requisicoes_tegad", __name__, url_prefix="/tegad/requisicoes")

# ação -> (novo status, código no histórico, exige justificativa)
ACOES = {
    "atender": ("ATENDIDA", "atender", False),
    "reprovar": ("REPROVADA_ATENDIMENTO", "reprovar_atendimento", True),
    "privilegio_aprovar": ("ATENDIDA_PRIVILEGIO", "privilegio_aprovar", True),
    "privilegio_manter": ("EM_ATENDIMENTO", "privilegio_manter", True),
}


@bp.route("/")
@papel_required("TEGAD")
def lista():
    pagina = max(request.args.get("pagina", 1, type=int) or 1, 1)
    tamanho = current_app.config["PAGE_SIZE"]
    rows, total = req_model.listar({"situacao": "todas"}, tamanho, (pagina - 1) * tamanho,
                                   status_em=req_model.FILA_TEGAD)
    return render_template("requisicoes_tegad/lista.html", rows=rows, total=total, pagina=pagina,
                           paginas=max(math.ceil(total / tamanho), 1))


@bp.route("/<int:requisicao_id>", methods=["GET", "POST"])
@papel_required("TEGAD")
def atender(requisicao_id):
    r = req_model.buscar(requisicao_id)
    if r is None:
        abort(404)
    status_http = 200
    if request.method == "POST":
        acao = request.form.get("acao", "")
        if acao == "privilegio":
            acao = "privilegio_" + request.form.get("privilegio_tipo", "")
        observacao = (request.form.get("observacao") or "").strip()
        numeros = {c: (request.form.get(c) or "").strip() or None
                   for c in ("numero_reposicao", "numero_transferencia")}
        erros = []
        if acao not in ACOES and acao != "salvar_numeros":
            erros.append("Ação inválida.")
        elif acao != "salvar_numeros" and ACOES[acao][2] and not observacao:
            erros.append("Informe a observação/justificativa para esta ação.")
        if any(v and len(v) > 40 for v in numeros.values()):
            erros.append("Número de Reposição/Transferência: máximo 40 caracteres.")
        if len(observacao) > 1000:
            erros.append("Observação deve ter no máximo 1000 caracteres.")
        if not erros:
            if acao == "salvar_numeros":
                novo, codigo = r["status"], "atualizar_numeros"
            else:
                novo, codigo, _ = ACOES[acao]
            try:
                req_model.mudar_status(requisicao_id, req_model.FILA_TEGAD, novo, codigo,
                                       observacao or None, g.user, campos=numeros)
                auditoria.registrar(f"tegad_{codigo}", "requisicoes", requisicao_id,
                                    {"status": novo, "observacao": observacao or None, **numeros})
                db.commit()
            except req_model.TransicaoInvalida as exc:
                db.rollback()
                erros.append(str(exc))
            else:
                flash(f"Solicitação #{requisicao_id}: {req_model.ACOES[codigo]} ({req_model.rotulo_status(novo)}).",
                      "sucesso")
                if novo in req_model.FILA_TEGAD:
                    return redirect(url_for("requisicoes_tegad.atender", requisicao_id=requisicao_id))
                return redirect(url_for("requisicoes_tegad.lista"))
        for e in erros:
            flash(e, "erro")
        status_http = 400
        r = {**req_model.buscar(requisicao_id), **{k: v for k, v in numeros.items()}}
    return render_template(
        "requisicoes/detalhe.html", r=r, historico=req_model.historico(requisicao_id),
        preview=req_model.preview_atendimento(r["programa"], r["documento"]),
        modo="tegad", pode_decidir=False, pode_atender=r["status"] in req_model.FILA_TEGAD,
    ), status_http
