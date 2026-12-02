"""Lista os relatórios, corrige o mês de referência e exclui com confirmação."""

import datetime

import pandas as pd
import streamlit as st

from db import atualizar_competencia, excluir_base, listar_bases
from processamento import MESES, nome_competencia


st.title("Gerenciador de bases")

bases = listar_bases()

if bases.empty:
    st.info("Nenhum relatório importado ainda.")
    st.page_link("paginas/importar.py", label="Importar relatório", icon=":material/upload_file:")
    st.stop()


def rotulo_base(base_id):
    return bases[bases["id"] == base_id].iloc[0]["nome_da_base"]


def legenda_mes_atual(base_id):
    competencia = bases[bases["id"] == base_id].iloc[0]["competencia"]
    if competencia is None:
        st.caption("Mês de referência atual: não definido")
    else:
        st.caption(f"Mês de referência atual: {nome_competencia(competencia)}")


tabela = pd.DataFrame(
    {
        "Relatório": bases["nome_da_base"],
        "Mês de referência": bases["competencia"].apply(
            lambda c: nome_competencia(c) if c is not None else "Não definido"
        ),
        "Importado em": pd.to_datetime(bases["criado_em"], utc=True)
        .dt.tz_convert("America/Sao_Paulo")
        .dt.strftime("%d/%m/%Y %H:%M"),
        "Linhas": bases["linhas"],
        "Volume": bases["volume"],
    }
)
st.dataframe(
    tabela.style.format({"Volume": "R$ {:,.2f}"}),
    use_container_width=True,
    hide_index=True,
)

sem_mes = bases[bases["competencia"].isna()]
if not sem_mes.empty:
    st.warning(
        f"{len(sem_mes)} relatório(s) sem mês de referência. Eles não aparecem no Painel de efetividade nem nos Relatórios de evolução "
        "até você definir o mês abaixo."
    )

st.divider()
col_mes, col_excluir = st.columns(2)

with col_mes:
    st.subheader("Definir mês de referência")
    ids_ordenados = sem_mes["id"].tolist() + bases[bases["competencia"].notna()]["id"].tolist()
    base_id = st.selectbox("Relatório", ids_ordenados, format_func=rotulo_base, key="ger_base_mes")
    legenda_mes_atual(base_id)
    atual = bases[bases["id"] == base_id].iloc[0]["competencia"]
    padrao = atual or datetime.date.today().replace(day=1)
    with st.form("form_competencia"):
        c1, c2 = st.columns([2, 1])
        mes = c1.selectbox(
            "Mês",
            list(range(1, 13)),
            index=padrao.month - 1,
            format_func=lambda m: MESES[m - 1],
            key=f"ger_mes_{base_id}",
        )
        ano = c2.number_input(
            "Ano", min_value=2020, max_value=2100, value=padrao.year, step=1, key=f"ger_ano_{base_id}"
        )
        btn_mes = st.form_submit_button("Salvar mês", icon=":material/save:")

    if btn_mes:
        nova = datetime.date(int(ano), int(mes), 1)
        outra = bases[(bases["competencia"] == nova) & (bases["id"] != base_id)]
        if not outra.empty:
            st.error(
                f"O relatório '{outra.iloc[0]['nome_da_base']}' já está em {nome_competencia(nova)}. "
                "Corrija ou exclua aquele primeiro."
            )
        else:
            atualizar_competencia(base_id, nova)
            st.session_state["mensagem_sucesso"] = f"Mês de referência salvo: {nome_competencia(nova)}."
            st.rerun()

with col_excluir:
    st.subheader("Excluir relatório")
    with st.form("form_exclusao", clear_on_submit=True):
        base_del = st.selectbox("Relatório", bases["id"].tolist(), format_func=rotulo_base)
        confirmar = st.checkbox("Confirmo que quero apagar este relatório e todas as suas linhas")
        btn_del = st.form_submit_button("Apagar relatório", icon=":material/delete:")

    if btn_del:
        if not confirmar:
            st.error("Marque a confirmação para apagar.")
        else:
            nome = rotulo_base(base_del)
            excluir_base(base_del)
            st.session_state["mensagem_sucesso"] = f"Relatório '{nome}' apagado."
            st.rerun()
