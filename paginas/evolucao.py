"""Evolução da efetividade mês a mês: empresa, equipes e consultores."""

import altair as alt
import pandas as pd
import streamlit as st

from db import buscar_evolucao, listar_produtos_com_competencia
from paginas.comum import (
    FORMATO_PCT,
    FORMATO_REAIS,
    PALETA_SERIES_CLARO,
    adicionar_percentuais,
    mapa_cores_efetividade,
    paleta_series,
)
from processamento import nome_competencia, rotulo_curto_competencia


# Cores em ordem fixa (a cor acompanha a série, nunca a posição no ranking).
MAX_SERIES = len(PALETA_SERIES_CLARO)
SOMAS = ["Volume", "Concluido", "EmAndamento", "Recusado"]


def agrupar(df, colunas):
    agrupado = df.groupby(colunas, as_index=False)[SOMAS].sum()
    agrupado = adicionar_percentuais(agrupado)
    agrupado["Mês"] = agrupado["competencia"].apply(rotulo_curto_competencia)
    return agrupado


def grafico_efetividade(dados, coluna_serie, ordem_meses, series=None):
    """Linha de % efetividade por mês. `series` fixa a ordem das cores."""
    paleta = paleta_series()
    base = alt.Chart(dados).encode(
        x=alt.X("Mês:N", sort=ordem_meses, title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y("% Efetividade:Q", title="Efetividade (%)", scale=alt.Scale(zero=True)),
        tooltip=[
            alt.Tooltip("Mês:N"),
            *([alt.Tooltip(f"{coluna_serie}:N", title="Série")] if coluna_serie else []),
            alt.Tooltip("% Efetividade:Q", format=".2f", title="Efetividade (%)"),
            alt.Tooltip("Volume:Q", format=",.2f", title="Volume (R$)"),
            alt.Tooltip("Concluido:Q", format=",.2f", title="Concluído (R$)"),
        ],
    )

    if coluna_serie:
        cor = alt.Color(
            f"{coluna_serie}:N",
            scale=alt.Scale(domain=series, range=paleta[: len(series)]),
            legend=alt.Legend(title=None, orient="top"),
        )
        linhas = base.mark_line(strokeWidth=2).encode(color=cor)
        pontos = base.mark_point(filled=True, size=70).encode(color=cor)
    else:
        linhas = base.mark_line(strokeWidth=2, color=paleta[0])
        pontos = base.mark_point(filled=True, size=70, color=paleta[0])

    st.altair_chart((linhas + pontos).properties(height=320), use_container_width=True)


def tabela_por_mes(agrupado, coluna_linha, ordem_meses, valor="% Efetividade"):
    """Tabela com uma linha por equipe/consultor e uma coluna por mês."""
    pivot = agrupado.pivot_table(index=coluna_linha, columns="Mês", values=valor, aggfunc="sum")
    pivot = pivot.reindex(columns=[m for m in ordem_meses if m in pivot.columns])
    formato = FORMATO_PCT if valor.startswith("%") else FORMATO_REAIS
    estilo = pivot.style.format(formato, na_rep="—")
    if valor.startswith("%"):
        estilo = estilo.background_gradient(cmap=mapa_cores_efetividade(), axis=None)
    st.dataframe(estilo, use_container_width=True)


st.title("Relatórios de evolução")

produtos = listar_produtos_com_competencia()
if not produtos:
    st.info("Ainda não há relatórios com mês de referência para comparar.")
    st.stop()

f1, f2 = st.columns([1, 1])
produto = f1.selectbox("Produto", produtos, key="evo_produto")
visao = f2.segmented_control(
    "Ver por", ["Empresa", "Equipe", "Consultor"], default="Empresa", key="evo_visao"
) or "Empresa"

dados = buscar_evolucao(produto)
if dados.empty:
    st.info("Sem dados para este produto.")
    st.stop()

competencias = sorted(dados["competencia"].unique())
if len(competencias) > 1:
    inicio_padrao = competencias[max(0, len(competencias) - 12)]
    inicio, fim = st.select_slider(
        "Período",
        options=competencias,
        value=(inicio_padrao, competencias[-1]),
        format_func=nome_competencia,
        key=f"evo_periodo_{produto}",
    )
    dados = dados[(dados["competencia"] >= inicio) & (dados["competencia"] <= fim)]
else:
    st.caption(f"Só há um mês com dados ({nome_competencia(competencias[0])}). A evolução aparece a partir do segundo mês importado.")

ordem_meses = [rotulo_curto_competencia(c) for c in sorted(dados["competencia"].unique())]

if visao == "Empresa":
    por_mes = agrupar(dados, ["competencia"])
    st.subheader(f"Efetividade da empresa · {produto}")
    grafico_efetividade(por_mes, None, ordem_meses)
    tabela = por_mes[["Mês", *SOMAS, "% Efetividade", "% Em Andamento", "% Recusa"]]
    st.dataframe(
        tabela.style.format(
            {**{s: FORMATO_REAIS for s in SOMAS}, "% Efetividade": FORMATO_PCT, "% Em Andamento": FORMATO_PCT, "% Recusa": FORMATO_PCT}
        ),
        use_container_width=True,
        hide_index=True,
    )

elif visao == "Equipe":
    por_equipe = agrupar(dados, ["competencia", "equipe"])
    volume_total = por_equipe.groupby("equipe")["Volume"].sum().sort_values(ascending=False)
    equipes = sorted(volume_total.index[:MAX_SERIES])
    if len(volume_total) > MAX_SERIES:
        st.caption(f"O gráfico mostra as {MAX_SERIES} equipes de maior volume; a tabela mostra todas.")

    st.subheader(f"Efetividade por equipe · {produto}")
    grafico_efetividade(por_equipe[por_equipe["equipe"].isin(equipes)], "equipe", ordem_meses, equipes)
    st.markdown("**% Efetividade por mês**")
    tabela_por_mes(por_equipe, "equipe", ordem_meses)
    with st.expander("Volume (R$) por mês"):
        tabela_por_mes(por_equipe, "equipe", ordem_meses, valor="Volume")

else:
    todas_equipes = sorted(dados["equipe"].unique())
    equipes_sel = st.multiselect("Equipes", todas_equipes, default=todas_equipes, key="evo_equipes")
    if equipes_sel:
        dados = dados[dados["equipe"].isin(equipes_sel)]

    por_consultor = agrupar(dados, ["competencia", "equipe", "operador"])
    volume_consultor = por_consultor.groupby("operador")["Volume"].sum().sort_values(ascending=False)

    st.subheader(f"Efetividade por consultor · {produto}")
    destacados = st.multiselect(
        f"Consultores no gráfico (até {MAX_SERIES})",
        volume_consultor.index.tolist(),
        default=volume_consultor.index[:3].tolist(),
        max_selections=MAX_SERIES,
        key=f"evo_consultores_{produto}",
    )
    if destacados:
        grafico_efetividade(
            agrupar(dados[dados["operador"].isin(destacados)], ["competencia", "operador"]),
            "operador",
            ordem_meses,
            sorted(destacados),
        )
    else:
        st.caption("Escolha consultores acima para ver o gráfico.")

    st.markdown("**% Efetividade por mês** (ordenado por volume no período)")
    por_consultor["Consultor"] = por_consultor["operador"] + " · " + por_consultor["equipe"].str.strip()
    ordem_consultores = (
        por_consultor.groupby("Consultor")["Volume"].sum().sort_values(ascending=False).index
    )
    pivot_input = por_consultor.copy()
    pivot_input["Consultor"] = pd.Categorical(pivot_input["Consultor"], categories=ordem_consultores, ordered=True)
    tabela_por_mes(pivot_input, "Consultor", ordem_meses)
