"""Acesso ao banco Postgres/Supabase."""

import os

import pandas as pd
import streamlit as st
from sqlalchemy import create_engine, text

from processamento import limpar_dinheiro, normalizar_status, parsear_competencia


COLUNAS_SISTEMA = ["equipe", "operador", "produto", "status", "valor_entrada"]


def ler_secret(caminho, env_var=None):
    try:
        valor = st.secrets
        for parte in caminho.split("."):
            valor = valor[parte]
        if valor:
            return str(valor)
    except Exception:
        pass

    if env_var:
        return os.getenv(env_var)
    return None


@st.cache_resource(show_spinner=False)
def get_engine():
    database_url = ler_secret("database.url", "DATABASE_URL")

    if not database_url:
        return None

    return create_engine(
        database_url,
        connect_args={"sslmode": "require"},
        pool_pre_ping=True,
        pool_recycle=300,
    )


def obter_engine_ou_parar():
    engine = get_engine()

    if engine is None:
        st.error("Configure a URL do banco Postgres/Supabase em st.secrets.")
        st.info("Use a seção [database] com a chave url. Veja DEPLOY_SUPABASE.md.")
        st.stop()

    return engine


@st.cache_resource(show_spinner=False)
def inicializar_banco():
    """Cria/atualiza as tabelas. Roda uma vez por processo do Streamlit."""
    engine = obter_engine_ou_parar()
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS bases_relatorios (
                    id BIGSERIAL PRIMARY KEY,
                    nome_da_base TEXT NOT NULL UNIQUE
                        CHECK (length(trim(nome_da_base)) BETWEEN 1 AND 120),
                    criado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS vendas_relatorios (
                    id BIGSERIAL PRIMARY KEY,
                    base_id BIGINT NOT NULL REFERENCES bases_relatorios(id) ON DELETE CASCADE,
                    equipe TEXT NOT NULL,
                    operador TEXT NOT NULL,
                    produto TEXT NOT NULL,
                    status TEXT NOT NULL,
                    valor_entrada NUMERIC(14, 2) NOT NULL DEFAULT 0,
                    criado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE INDEX IF NOT EXISTS idx_vendas_relatorios_base_produto
                ON vendas_relatorios (base_id, produto)
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE INDEX IF NOT EXISTS idx_bases_relatorios_nome
                ON bases_relatorios (nome_da_base)
                """
            )
        )

        # Mês/ano de referência do relatório (antes era só o nome em texto livre).
        conn.execute(text("ALTER TABLE bases_relatorios ADD COLUMN IF NOT EXISTS competencia DATE"))

        # Preenche a competência das bases antigas a partir do nome, quando der para ter certeza.
        sem_competencia = conn.execute(
            text("SELECT id, nome_da_base FROM bases_relatorios WHERE competencia IS NULL")
        ).fetchall()
        for base_id, nome in sem_competencia:
            competencia = parsear_competencia(nome)
            if competencia is not None:
                conn.execute(
                    text("UPDATE bases_relatorios SET competencia = :competencia WHERE id = :id"),
                    {"competencia": competencia, "id": base_id},
                )
    return True


def listar_bases():
    """Uma linha por relatório, do mais recente para o mais antigo."""
    engine = obter_engine_ou_parar()
    with engine.connect() as conn:
        df = pd.read_sql_query(
            text(
                """
                SELECT
                    b.id,
                    b.nome_da_base,
                    b.competencia,
                    b.criado_em,
                    COUNT(v.id) AS linhas,
                    COALESCE(SUM(v.valor_entrada), 0)::float AS volume
                FROM bases_relatorios b
                LEFT JOIN vendas_relatorios v ON v.base_id = b.id
                GROUP BY b.id
                ORDER BY b.competencia DESC NULLS LAST, b.criado_em DESC
                """
            ),
            conn,
        )
    df["competencia"] = pd.to_datetime(df["competencia"]).dt.date
    df.loc[df["competencia"].isna(), "competencia"] = None
    return df


def excluir_base(base_id):
    engine = obter_engine_ou_parar()
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM bases_relatorios WHERE id = :id"), {"id": int(base_id)})


def atualizar_competencia(base_id, competencia):
    engine = obter_engine_ou_parar()
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE bases_relatorios SET competencia = :competencia WHERE id = :id"),
            {"competencia": competencia, "id": int(base_id)},
        )


def normalizar_texto_planilha(serie, padrao):
    return (
        serie.fillna(padrao)
        .astype(str)
        .str.strip()
        .str.slice(0, 255)
        .replace("", padrao)
    )


def salvar_base(nome_base, competencia, df):
    dados = df[COLUNAS_SISTEMA].copy()
    dados["equipe"] = normalizar_texto_planilha(dados["equipe"], "Sem equipe")
    dados["operador"] = normalizar_texto_planilha(dados["operador"], "Sem consultor")
    dados["produto"] = normalizar_texto_planilha(dados["produto"], "Sem produto")
    dados["valor_entrada"] = dados["valor_entrada"].apply(limpar_dinheiro)
    dados["status"] = dados["status"].apply(normalizar_status)

    engine = obter_engine_ou_parar()
    with engine.begin() as conn:
        base_id = conn.execute(
            text(
                """
                INSERT INTO bases_relatorios (nome_da_base, competencia)
                VALUES (:nome_da_base, :competencia)
                RETURNING id
                """
            ),
            {"nome_da_base": nome_base, "competencia": competencia},
        ).scalar_one()

        dados.insert(0, "base_id", base_id)
        dados.to_sql(
            "vendas_relatorios",
            conn,
            if_exists="append",
            index=False,
            method="multi",
            chunksize=1000,
        )


def listar_produtos_da_base(base_id):
    engine = obter_engine_ou_parar()
    with engine.connect() as conn:
        df = pd.read_sql_query(
            text(
                """
                SELECT DISTINCT produto
                FROM vendas_relatorios
                WHERE base_id = :base_id
                ORDER BY produto ASC
                """
            ),
            conn,
            params={"base_id": int(base_id)},
        )
    return df["produto"].tolist()


def listar_produtos_com_competencia():
    engine = obter_engine_ou_parar()
    with engine.connect() as conn:
        df = pd.read_sql_query(
            text(
                """
                SELECT DISTINCT v.produto
                FROM vendas_relatorios v
                INNER JOIN bases_relatorios b ON b.id = v.base_id
                WHERE b.competencia IS NOT NULL
                ORDER BY v.produto ASC
                """
            ),
            conn,
        )
    return df["produto"].tolist()


_SOMAS_POR_STATUS = """
    SUM(v.valor_entrada)::float AS "Volume",
    SUM(CASE WHEN v.status = 'Concluído' THEN v.valor_entrada ELSE 0 END)::float AS "Concluido",
    SUM(CASE WHEN v.status = 'Em Andamento' THEN v.valor_entrada ELSE 0 END)::float AS "EmAndamento",
    SUM(CASE WHEN v.status = 'Recusado' THEN v.valor_entrada ELSE 0 END)::float AS "Recusado"
"""


def buscar_dashboard_por_equipe(base_id, produto):
    engine = obter_engine_ou_parar()
    with engine.connect() as conn:
        return pd.read_sql_query(
            text(
                f"""
                SELECT v.equipe, {_SOMAS_POR_STATUS}
                FROM vendas_relatorios v
                WHERE v.base_id = :base_id AND v.produto = :produto
                GROUP BY v.equipe
                """
            ),
            conn,
            params={"base_id": int(base_id), "produto": produto},
        )


def buscar_dashboard_por_consultor(base_id, produto):
    engine = obter_engine_ou_parar()
    with engine.connect() as conn:
        return pd.read_sql_query(
            text(
                f"""
                SELECT v.equipe, v.operador, {_SOMAS_POR_STATUS}
                FROM vendas_relatorios v
                WHERE v.base_id = :base_id AND v.produto = :produto
                GROUP BY v.equipe, v.operador
                ORDER BY v.equipe, "Volume" DESC
                """
            ),
            conn,
            params={"base_id": int(base_id), "produto": produto},
        )


def buscar_evolucao(produto):
    """Somas por mês, equipe e consultor de um produto (só bases com competência)."""
    engine = obter_engine_ou_parar()
    with engine.connect() as conn:
        df = pd.read_sql_query(
            text(
                f"""
                SELECT b.competencia, v.equipe, v.operador, {_SOMAS_POR_STATUS}
                FROM vendas_relatorios v
                INNER JOIN bases_relatorios b ON b.id = v.base_id
                WHERE b.competencia IS NOT NULL AND v.produto = :produto
                GROUP BY b.competencia, v.equipe, v.operador
                ORDER BY b.competencia
                """
            ),
            conn,
            params={"produto": produto},
        )
    df["competencia"] = pd.to_datetime(df["competencia"]).dt.date
    return df
