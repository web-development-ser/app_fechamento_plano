-- 006: Módulo de Requisição de Itens (spec 11): papéis de usuário, requisições, histórico e notificações.
-- Não remove dados.

-- Papéis acumuláveis (ADMIN continua podendo tudo pelo campo perfil)
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS papeis TEXT[] NOT NULL DEFAULT '{}';
ALTER TABLE usuarios DROP CONSTRAINT IF EXISTS usuarios_papeis_check;
ALTER TABLE usuarios ADD CONSTRAINT usuarios_papeis_check
    CHECK (papeis <@ ARRAY['CONFERENTE', 'GESTOR', 'TEGAD']::TEXT[]);
-- usuários existentes seguem com acesso ao atendimento atual
UPDATE usuarios SET papeis = ARRAY['TEGAD'] WHERE papeis = '{}';

CREATE TABLE IF NOT EXISTS requisicoes (
    id                    SERIAL PRIMARY KEY,
    programa              VARCHAR(50)  NOT NULL,   -- comparado com Prog. Orig. do Atendimento
    documento             VARCHAR(50)  NOT NULL,   -- comparado com Doc. Orig. do Atendimento
    produto               VARCHAR(60)  NOT NULL,
    check_especial        BOOLEAN      NOT NULL DEFAULT FALSE,
    centro_custo          VARCHAR(20)  NOT NULL
        CHECK (centro_custo IN ('Montagem', 'Pintura', 'Serigrafia', 'Imp. Digital', 'Embalagem')),
    qtd_pares             INTEGER      NOT NULL CHECK (qtd_pares > 0),
    qtd_pares_aberto      INTEGER      NOT NULL CHECK (qtd_pares_aberto >= 0),
    motivo                VARCHAR(120) NOT NULL,
    descricao             TEXT,
    gestor_id             INTEGER      NOT NULL REFERENCES usuarios(id),
    status                VARCHAR(30)  NOT NULL DEFAULT 'PENDENTE_APROVACAO'
        CHECK (status IN ('PENDENTE_APROVACAO', 'APROVADA', 'REPROVADA_SUPERVISAO', 'EM_ATENDIMENTO',
                          'ATENDIDA', 'ATENDIDA_PRIVILEGIO', 'REPROVADA_ATENDIMENTO')),
    numero_reposicao      VARCHAR(40),
    numero_transferencia  VARCHAR(40),
    requisicao_anterior_id INTEGER     REFERENCES requisicoes(id),  -- reaproveitamento de uma encerrada
    criado_em             TIMESTAMPTZ  NOT NULL DEFAULT now(),
    criado_por            INTEGER      NOT NULL REFERENCES usuarios(id),
    atualizado_em         TIMESTAMPTZ,
    atualizado_por        INTEGER      REFERENCES usuarios(id)
);
-- duplicidade: uma só solicitação EM ABERTO por Programa + Documento (encerradas não bloqueiam)
CREATE UNIQUE INDEX IF NOT EXISTS ux_requisicoes_aberta
    ON requisicoes (programa, documento)
    WHERE status IN ('PENDENTE_APROVACAO', 'APROVADA', 'EM_ATENDIMENTO');
CREATE INDEX IF NOT EXISTS ix_requisicoes_status ON requisicoes (status, criado_em DESC);
CREATE INDEX IF NOT EXISTS ix_requisicoes_gestor ON requisicoes (gestor_id, status);
CREATE INDEX IF NOT EXISTS ix_requisicoes_prog_doc ON requisicoes (programa, documento);

CREATE TABLE IF NOT EXISTS requisicao_historico (
    id               BIGSERIAL PRIMARY KEY,
    requisicao_id    INTEGER      NOT NULL REFERENCES requisicoes(id),
    acao             VARCHAR(40)  NOT NULL,
    status_anterior  VARCHAR(30),
    status_novo      VARCHAR(30)  NOT NULL,
    observacao       TEXT,
    usuario_id       INTEGER      NOT NULL REFERENCES usuarios(id),
    usuario_nome     VARCHAR(150) NOT NULL,
    criado_em        TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_req_historico ON requisicao_historico (requisicao_id, criado_em);

CREATE TABLE IF NOT EXISTS notificacoes (
    id             BIGSERIAL PRIMARY KEY,
    usuario_id     INTEGER      NOT NULL REFERENCES usuarios(id),
    titulo         VARCHAR(150) NOT NULL,
    mensagem       VARCHAR(300) NOT NULL,
    url            VARCHAR(300),
    requisicao_id  INTEGER      REFERENCES requisicoes(id),
    evento_chave   VARCHAR(120) NOT NULL,   -- evita notificação duplicada para o mesmo evento
    lida_em        TIMESTAMPTZ,
    criado_em      TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT uq_notificacao_evento UNIQUE (usuario_id, evento_chave)
);
CREATE INDEX IF NOT EXISTS ix_notificacoes_nao_lidas ON notificacoes (usuario_id, criado_em DESC) WHERE lida_em IS NULL;
