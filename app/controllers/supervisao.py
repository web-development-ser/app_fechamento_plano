"""Atendimento da Supervisão (Gestor): aprovar ou reprovar solicitações pendentes."""
import math

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for

from app import db
from app.models import auditoria
from app.models import requisicao as req_model
from app.security import papel_required

bp = Blueprint("supervisao", __name__, url_prefix="/supervisao")


def _do_gestor(r):
    return g.user["perfil"] == "ADMIN" or r["gestor_id"] == g.user["id"]


@bp.route("/")
@papel_required("GESTOR")
def lista():
    admin = g.user["perfil"] == "ADMIN"
    pagina = max(request.args.get("pagina", 1, type=int) or 1, 1)
    tamanho = current_app.config["PAGE_SIZE"]
    rows, total = req_model.listar({"situacao": "PENDENTE_APROVACAO"}, tamanho, (pagina - 1) * tamanho,
                                   gestor_id=None if admin else g.user["id"])
    return render_template("supervisao/lista.html", rows=rows, total=total, pagina=pagina,
                           paginas=max(math.ceil(total / tamanho), 1))


@bp.route("/<int:requisicao_id>", methods=["GET", "POST"])
@papel_required("GESTOR")
def decidir(requisicao_id):
    r = req_model.buscar(requisicao_id)
    if r is None:
        abort(404)
    if not _do_gestor(r):
        abort(403)  # cada solicitação é decidida pelo gestor selecionado no cadastro
    status_http = 200
    if request.method == "POST":
        acao = request.form.get("acao")
        observacao = (request.form.get("observacao") or "").strip()
        erros = []
        if acao not in ("aprovar", "reprovar"):
            erros.append("Ação inválida.")
        if acao == "reprovar" and not observacao:
            erros.append("Informe a observação da reprovação.")
        if len(observacao) > 1000:
            erros.append("Observação deve ter no máximo 1000 caracteres.")
        if not erros:
            novo = "APROVADA" if acao == "aprovar" else "REPROVADA_SUPERVISAO"
            try:
                req_model.mudar_status(requisicao_id, ("PENDENTE_APROVACAO",), novo, f"{acao}_supervisao",
                                       observacao or None, g.user)
                auditoria.registrar(f"{acao}_requisicao_supervisao", "requisicoes", requisicao_id,
                                    {"observacao": observacao or None})
                db.commit()
            except req_model.TransicaoInvalida as exc:
                db.rollback()
                erros.append(str(exc))
            else:
                flash(f"Solicitação #{requisicao_id} {'aprovada e enviada à equipe TEGAD' if acao == 'aprovar' else 'reprovada'}.",
                      "sucesso")
                return redirect(url_for("supervisao.lista"))
        for e in erros:
            flash(e, "erro")
        status_http = 400
        r = req_model.buscar(requisicao_id)
    return render_template(
        "requisicoes/detalhe.html", r=r, historico=req_model.historico(requisicao_id),
        preview=req_model.preview_atendimento(r["programa"], r["documento"]),
        modo="supervisao", pode_decidir=r["status"] == "PENDENTE_APROVACAO", pode_atender=False,
    ), status_http
