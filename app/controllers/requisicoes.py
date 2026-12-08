"""Requisição de Itens: painel, Solicitação (Conferente), Consulta rápida e detalhe."""
import math
from datetime import date

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for

from app import db
from app.models import auditoria, notificacao
from app.models import requisicao as req_model
from app.models import usuario as usuario_model
from app.security import papel_required, tem_papel

bp = Blueprint("requisicoes", __name__, url_prefix="/requisicoes")

TODOS_PAPEIS = ("CONFERENTE", "GESTOR", "TEGAD")
MAX_PARES = 1_000_000


def _gestores():
    return usuario_model.listar_por_papel("GESTOR")


def _inteiro(valor, campo, erros, minimo):
    try:
        n = int(str(valor).strip())
    except (TypeError, ValueError):
        erros.append(f"{campo}: informe um número inteiro.")
        return None
    if n < minimo or n > MAX_PARES:
        erros.append(f"{campo}: valor deve estar entre {minimo} e {MAX_PARES}.")
        return None
    return n


def validar_solicitacao(form):
    erros = []
    dados = {
        "programa": req_model.normalizar_chave(form.get("programa")),
        "documento": req_model.normalizar_chave(form.get("documento")),
        "produto": (form.get("produto") or "").strip(),
        "check_especial": form.get("check_especial") == "sim",
        "centro_custo": form.get("centro_custo", ""),
        "motivo": (form.get("motivo") or "").strip(),
        "descricao": (form.get("descricao") or "").strip() or None,
        "gestor_id": form.get("gestor_id", type=int),
    }
    for campo, rotulo, limite in (("programa", "Programa", 50), ("documento", "Documento", 50),
                                  ("produto", "Produto", 60), ("motivo", "Motivo", 120)):
        if not dados[campo] or len(dados[campo]) > limite:
            erros.append(f"{rotulo} é obrigatório (máx. {limite} caracteres).")
    if form.get("check_especial") not in ("sim", "nao"):
        erros.append("Informe o Check Especial (Sim/Não).")
    if dados["centro_custo"] not in req_model.CENTROS_CUSTO:
        erros.append("Selecione o Centro de Custo.")
    dados["qtd_pares"] = _inteiro(form.get("qtd_pares"), "Quantidade de Pares", erros, 1)
    dados["qtd_pares_aberto"] = _inteiro(form.get("qtd_pares_aberto"), "Quantidade de Pares em Aberto", erros, 0)
    if dados["qtd_pares"] is not None and dados["qtd_pares_aberto"] is not None \
            and dados["qtd_pares_aberto"] > dados["qtd_pares"]:
        erros.append("Quantidade de Pares em Aberto não pode ser maior que a Quantidade de Pares.")
    if dados["descricao"] and len(dados["descricao"]) > 2000:
        erros.append("Descrição deve ter no máximo 2000 caracteres.")
    if dados["gestor_id"] not in {u["id"] for u in _gestores()}:
        erros.append("Selecione o gestor responsável pela aprovação.")
    return dados, erros


def notificar_gestor(req_id, dados, solicitante):
    notificacao.criar(
        dados["gestor_id"],
        f"Nova solicitação #{req_id} para aprovação",
        f"Prog. {dados['programa']} / Doc. {dados['documento']} — {dados['produto']}, {dados['qtd_pares']} pares "
        f"({dados['centro_custo']}) — solicitado por {solicitante['nome']}",
        url_for("supervisao.decidir", requisicao_id=req_id),
        f"nova_requisicao:{req_id}",
        requisicao_id=req_id,
    )


@bp.route("/")
@papel_required(*TODOS_PAPEIS)
def hub():
    uid = g.user["id"]
    admin = g.user["perfil"] == "ADMIN"
    return render_template(
        "requisicoes/hub.html",
        pendentes_gestor=req_model.contar(["PENDENTE_APROVACAO"], None if admin else uid),
        fila_tegad=req_model.contar(req_model.FILA_TEGAD),
        abertas=req_model.contar(req_model.ABERTOS),
    )


@bp.route("/nova", methods=["GET", "POST"])
@papel_required("CONFERENTE")
def nova():
    dados = {"check_especial": None}
    preview = aberta = encerrada = None
    status_http = 200
    if request.method == "POST":
        dados, erros = validar_solicitacao(request.form)
        if not erros:
            aberta = req_model.buscar_aberta(dados["programa"], dados["documento"])
            if aberta:
                erros.append(str(req_model.RequisicaoDuplicada(aberta)))
        if not erros:
            try:
                req_id = req_model.criar(dados, g.user)
                auditoria.registrar("criar_requisicao", "requisicoes", req_id,
                                    {k: v for k, v in dados.items() if k != "descricao"})
                notificar_gestor(req_id, dados, g.user)
                db.commit()
            except req_model.RequisicaoDuplicada as exc:
                db.rollback()
                erros.append(str(exc))
            else:
                flash(f"Solicitação #{req_id} registrada: Pendente de Aprovação. O gestor foi notificado.", "sucesso")
                return redirect(url_for("requisicoes.detalhe", requisicao_id=req_id))
        for e in erros:
            flash(e, "erro")
        status_http = 400
        if dados.get("programa") and dados.get("documento"):
            preview = req_model.preview_atendimento(dados["programa"], dados["documento"])
            aberta = req_model.buscar_aberta(dados["programa"], dados["documento"])
            encerrada = req_model.ultima_encerrada(dados["programa"], dados["documento"])
    return render_template(
        "requisicoes/nova.html",
        dados=dados, preview=preview, aberta=aberta, encerrada=encerrada,
        consultado=preview is not None,
        gestores=_gestores(), centros=req_model.CENTROS_CUSTO,
    ), status_http


@bp.route("/preview")
@papel_required("CONFERENTE")
def preview():
    """Fragmento HTML: correspondência na base de Atendimento + solicitação em aberto (duplicidade)."""
    programa = req_model.normalizar_chave(request.args.get("programa"))[:50]
    documento = req_model.normalizar_chave(request.args.get("documento"))[:50]
    if not programa or not documento:
        return render_template("requisicoes/_preview.html", consultado=False)
    return render_template(
        "requisicoes/_preview.html",
        consultado=True,
        programa=programa, documento=documento,
        preview=req_model.preview_atendimento(programa, documento),
        aberta=req_model.buscar_aberta(programa, documento),
        encerrada=req_model.ultima_encerrada(programa, documento),
    )


def ler_filtros(args):
    f = {k: args.get(k, "").strip()[:50] for k in ("programa", "documento")}
    f["centro_custo"] = args.get("centro_custo", "") if args.get("centro_custo") in req_model.CENTROS_CUSTO else ""
    situacao = args.get("situacao", "abertas")
    f["situacao"] = situacao if situacao in ("abertas", "encerradas", "todas", *req_model.STATUS) else "abertas"
    try:
        f["data"] = date.fromisoformat(args.get("data", "")) if args.get("data") else None
    except ValueError:
        f["data"] = None
    return f


@bp.route("/consulta")
@papel_required(*TODOS_PAPEIS)
def consulta():
    f = ler_filtros(request.args)
    pagina = max(request.args.get("pagina", 1, type=int) or 1, 1)
    tamanho = current_app.config["PAGE_SIZE"]
    rows, total = req_model.listar(f, tamanho, (pagina - 1) * tamanho)
    return render_template(
        "requisicoes/consulta.html",
        rows=rows, total=total, filtros=f, pagina=pagina, paginas=max(math.ceil(total / tamanho), 1),
        centros=req_model.CENTROS_CUSTO, status=req_model.STATUS,
        args_base={k: v for k, v in request.args.items() if k != "pagina"},
    )


@bp.route("/<int:requisicao_id>")
@papel_required(*TODOS_PAPEIS)
def detalhe(requisicao_id):
    r = req_model.buscar(requisicao_id)
    if r is None:
        abort(404)
    pode_decidir = r["status"] == "PENDENTE_APROVACAO" and tem_papel("GESTOR") and (
        g.user["perfil"] == "ADMIN" or r["gestor_id"] == g.user["id"])
    pode_atender = r["status"] in req_model.FILA_TEGAD and tem_papel("TEGAD")
    return render_template(
        "requisicoes/detalhe.html",
        r=r, historico=req_model.historico(requisicao_id),
        preview=req_model.preview_atendimento(r["programa"], r["documento"]),
        modo=None, pode_decidir=pode_decidir, pode_atender=pode_atender,
    )
