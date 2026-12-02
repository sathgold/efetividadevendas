"""Painel de efetividade: escolhe Ano/Mês e mostra o dashboard daquele relatório."""

import streamlit as st

from db import (
    buscar_dashboard_por_consultor,
    buscar_dashboard_por_equipe,
    listar_bases,
    listar_produtos_da_base,
)
from paginas.comum import adicionar_percentuais, formatos_presentes, mapa_cores_efetividade, to_excel
from processamento import MESES, nome_competencia


def render_dashboard(base_id, nome_base, produto):
    df_dash = buscar_dashboard_por_equipe(base_id, produto)

    total_vol = df_dash["Volume"].sum()
    total_conc = df_dash["Concluido"].sum()
    total_and = df_dash["EmAndamento"].sum()
    total_rec = df_dash["Recusado"].sum()

    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("Volume Entrada", f"R$ {total_vol:,.2f}")

    if total_vol > 0:
        col2.metric("Efetividade", f"{(total_conc / total_vol * 100):.2f}%", f"R$ {total_conc:,.2f}")
        col3.metric("Em Andamento", f"{(total_and / total_vol * 100):.2f}%", f"R$ {total_and:,.2f}", delta_color="off")
        col4.metric("Recusado", f"{(total_rec / total_vol * 100):.2f}%", f"R$ {total_rec:,.2f}", delta_color="inverse")
        col5.download_button(
            "Baixar Excel",
            icon=":material/download:",
            data=to_excel(df_dash),
            file_name=f"{nome_base}_{produto}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key=f"btn_{base_id}_{produto}",
        )

    st.divider()

    st.subheader("Por equipe")
    df_dash = adicionar_percentuais(df_dash)
    df_dash["% Repr. Empresa"] = (df_dash["Volume"] / total_vol * 100).fillna(0) if total_vol else 0.0

    st.dataframe(
        df_dash.sort_values("Volume", ascending=False)
        .style.format(formatos_presentes(df_dash))
        .background_gradient(subset=["% Efetividade"], cmap=mapa_cores_efetividade()),
        use_container_width=True,
        hide_index=True,
    )

    st.divider()
    st.subheader("Detalhe por consultor")

    df_cons = adicionar_percentuais(buscar_dashboard_por_consultor(base_id, produto))

    lista_equipes = df_cons["equipe"].unique().tolist()
    equipes_selecionadas = st.multiselect(
        "Filtrar Equipes:",
        options=lista_equipes,
        default=lista_equipes,
        key=f"ms_{base_id}_{produto}",
    )

    df_filtrado = df_cons if not equipes_selecionadas else df_cons[df_cons["equipe"].isin(equipes_selecionadas)]

    st.dataframe(
        df_filtrado.style.format(formatos_presentes(df_filtrado)),
        use_container_width=True,
        hide_index=True,
    )


def pagina_painel():
    bases = listar_bases()

    if bases.empty:
        st.title("Efetividade das Vendas")
        st.info("Nenhum relatório importado ainda.")
        st.page_link("paginas/importar.py", label="Importar o primeiro relatório", icon=":material/upload_file:")
        return

    com_mes = bases[bases["competencia"].notna()]
    sem_mes = bases[bases["competencia"].isna()]

    if com_mes.empty:
        st.title("Efetividade das Vendas")
        st.warning("Nenhum relatório tem mês/ano definido. Defina na página Gerenciador de bases.")
        st.page_link("paginas/gerenciar.py", label="Gerenciador de bases", icon=":material/database:")
        return

    st.title("Efetividade das Vendas")

    anos = sorted({c.year for c in com_mes["competencia"]})
    ano = st.segmented_control("Ano", anos, default=anos[-1], key="painel_ano") or anos[-1]

    if not sem_mes.empty:
        st.caption(
            f"{len(sem_mes)} relatório(s) sem mês definido não aparecem aqui: "
            + ", ".join(sem_mes["nome_da_base"])
            + ". Ajuste em Gerenciador de bases."
        )

    meses = sorted({c.month for c in com_mes["competencia"] if c.year == ano})
    rotulos = [MESES[m - 1] for m in meses]

    # on_change="rerun" deixa as abas "preguiçosas": só a aba aberta consulta o banco.
    abas_meses = st.tabs(rotulos, default=rotulos[-1], key=f"painel_mes_{ano}", on_change="rerun")
    for aba, mes in zip(abas_meses, meses):
        if aba.open:
            with aba:
                render_mes(com_mes, ano, mes)


def render_mes(com_mes, ano, mes):
    do_mes = com_mes[com_mes["competencia"].apply(lambda c: c.year == ano and c.month == mes)]
    if len(do_mes) > 1:
        escolhido = st.selectbox(
            "Há mais de um relatório neste mês:",
            do_mes["id"].tolist(),
            format_func=lambda i: do_mes.loc[do_mes["id"] == i, "nome_da_base"].iloc[0],
            key=f"painel_base_{ano}_{mes}",
        )
        base = do_mes[do_mes["id"] == escolhido].iloc[0]
    else:
        base = do_mes.iloc[0]

    st.markdown(f"### Visualizando: **{nome_competencia(base['competencia'])}**")
    if base["nome_da_base"] != nome_competencia(base["competencia"]):
        st.caption(f"Relatório: {base['nome_da_base']}")

    produtos = listar_produtos_da_base(base["id"])
    if not produtos:
        st.info("Este relatório não tem linhas.")
        return

    abas_produtos = st.tabs(
        list(produtos), key=f"painel_produto_{base['id']}", on_change="rerun"
    )
    for aba, produto in zip(abas_produtos, produtos):
        if aba.open:
            with aba:
                render_dashboard(base["id"], base["nome_da_base"], produto)


pagina_painel()
