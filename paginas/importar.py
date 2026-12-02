"""Importação de relatórios: cruzamento dos 2 arquivos do SGO ou planilha pronta."""

import datetime

import pandas as pd
import streamlit as st
from sqlalchemy.exc import IntegrityError

from db import COLUNAS_SISTEMA, listar_bases, salvar_base
from paginas.comum import to_excel
from processamento import (
    MESES,
    ArquivoInvalidoError,
    cruzar_efetividade,
    ler_relatorio_sgo,
    nome_competencia,
)


def _mes_anterior():
    hoje = datetime.date.today()
    primeiro_do_mes = hoje.replace(day=1)
    return primeiro_do_mes - datetime.timedelta(days=1)


def campos_competencia(prefixo):
    padrao = _mes_anterior()
    c1, c2 = st.columns([2, 1])
    mes = c1.selectbox(
        "Mês de referência",
        list(range(1, 13)),
        index=padrao.month - 1,
        format_func=lambda m: MESES[m - 1],
        key=f"{prefixo}_mes",
    )
    ano = c2.number_input(
        "Ano", min_value=2020, max_value=2100, value=padrao.year, step=1, key=f"{prefixo}_ano"
    )
    return datetime.date(int(ano), int(mes), 1)


def erro_competencia_existente(competencia):
    """Retorna a mensagem de erro se já existe relatório para o mês, senão None."""
    bases = listar_bases()
    nome = nome_competencia(competencia)
    mesmo_mes = bases[bases["competencia"] == competencia]
    if not mesmo_mes.empty or nome in set(bases["nome_da_base"]):
        return (
            f"Já existe um relatório de {nome}. "
            "Para reimportar, exclua o antigo em Gerenciador de bases."
        )
    return None


def salvar_e_avisar(competencia, df):
    nome = nome_competencia(competencia)
    erro = erro_competencia_existente(competencia)
    if erro:
        st.error(erro)
        return False
    try:
        salvar_base(nome, competencia, df)
    except IntegrityError:
        st.error(f"Já existe um relatório chamado '{nome}'. Exclua o antigo em Gerenciador de bases.")
        return False
    st.session_state["mensagem_sucesso"] = f"Relatório de {nome} salvo com sucesso!"
    return True


def render_previa_cruzamento(previa):
    competencia = previa["competencia"]
    nome = nome_competencia(competencia)
    resultado = previa["resultado"]
    diag = previa["diagnostico"]
    por_status = diag["por_status"]

    def resumo(status):
        dados = por_status.get(status, {"count": 0, "sum": 0.0})
        return int(dados["count"]), float(dados["sum"])

    st.subheader(f"Prévia do cruzamento: {nome}")
    st.caption(
        "Confira os números antes de salvar. A base é o arquivo do início do mês; "
        "o status vem do arquivo final, buscando pelo CPF."
    )

    total_valor = float(resultado["valor_entrada"].sum())
    qtd_apr, val_apr = resumo("APROVADO")
    qtd_rec, val_rec = resumo("Recusado")
    qtd_and, val_and = resumo("EM ANDAMENTO")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Propostas (dia 1)", f"{len(resultado)}", f"R$ {total_valor:,.2f}", delta_color="off")
    c2.metric("Aprovado", f"{qtd_apr}", f"R$ {val_apr:,.2f}", delta_color="off")
    c3.metric("Recusado", f"{qtd_rec}", f"R$ {val_rec:,.2f}", delta_color="off")
    c4.metric("Em andamento", f"{qtd_and}", f"R$ {val_and:,.2f}", delta_color="off")

    avisos = []
    if diag["sem_cpf_dia1"]:
        avisos.append(f"{diag['sem_cpf_dia1']} linha(s) do dia 1 sem CPF ficaram como EM ANDAMENTO.")
    if diag["cpf_repetido_dia1"]:
        avisos.append(f"{diag['cpf_repetido_dia1']} linha(s) do dia 1 têm CPF repetido e receberam o mesmo status.")
    if diag["cpfs_concluido_e_recusado"]:
        avisos.append(
            f"{diag['cpfs_concluido_e_recusado']} CPF(s) têm contrato Concluído e Recusado no final; "
            "foram considerados APROVADO."
        )
    if diag["status_final_nao_reconhecidos"]:
        avisos.append(
            "Status do arquivo final não reconhecidos (ignorados): "
            + ", ".join(diag["status_final_nao_reconhecidos"])
        )
    for aviso in avisos:
        st.warning(aviso)
    st.info(
        f"{diag['cpfs_final_fora_do_dia1']} CPF(s) do arquivo final não estavam no arquivo do dia 1 "
        "e ficaram de fora (vendas novas do mês)."
    )

    with st.expander("Ver linhas cruzadas", expanded=False):
        st.dataframe(
            resultado.style.format({"valor_entrada": "R$ {:,.2f}"}),
            use_container_width=True,
            hide_index=True,
        )

    b1, b2, b3 = st.columns([1, 1, 2])
    salvar = b1.button("Confirmar e salvar", icon=":material/check:", type="primary", key="btn_confirmar_cruzamento")
    cancelar = b2.button("Cancelar", icon=":material/close:", key="btn_cancelar_cruzamento")
    b3.download_button(
        "Baixar planilha cruzada (conferência)",
        icon=":material/download:",
        data=to_excel(resultado[COLUNAS_SISTEMA], {"Conferencia": resultado}),
        file_name=f"Efetividade {nome}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key="btn_baixar_cruzamento",
    )

    if cancelar:
        st.session_state.pop("previa_cruzamento", None)
        st.rerun()

    if salvar and salvar_e_avisar(competencia, resultado):
        st.session_state.pop("previa_cruzamento", None)
        st.switch_page("paginas/painel.py")


def importar_cruzamento():
    with st.form("form_cruzamento"):
        competencia = campos_competencia("cruz")
        arquivo_dia1 = st.file_uploader(
            "Arquivo do início do mês (ENVIADO, extraído no dia 1)", type=["csv", "xlsx"]
        )
        arquivo_final = st.file_uploader(
            "Arquivo de status final (aprovado e recusado)", type=["csv", "xlsx"]
        )
        btn_cruzar = st.form_submit_button("Cruzar arquivos", icon=":material/sync_alt:", type="primary")

    if not btn_cruzar:
        return

    if not arquivo_dia1 or not arquivo_final:
        st.error("Anexe os dois arquivos: o do início do mês e o de status final.")
        return

    erro = erro_competencia_existente(competencia)
    if erro:
        st.error(erro)
        return

    try:
        resultado, diagnostico = cruzar_efetividade(
            ler_relatorio_sgo(arquivo_dia1),
            ler_relatorio_sgo(arquivo_final),
        )
    except ArquivoInvalidoError as e:
        st.error(str(e))
        return
    except Exception as e:
        st.error(f"Erro ao ler os arquivos: {e}")
        return

    st.session_state["previa_cruzamento"] = {
        "competencia": competencia,
        "resultado": resultado,
        "diagnostico": diagnostico,
    }
    st.rerun()


def importar_planilha_pronta():
    with st.form("form_importacao"):
        competencia = campos_competencia("pronta")
        uploaded_file = st.file_uploader("Planilha (.xlsx)", type=["xlsx"])
        btn_salvar = st.form_submit_button("Salvar no banco", icon=":material/save:", type="primary")

    if not btn_salvar:
        return

    if not uploaded_file:
        st.error("Você precisa anexar o arquivo!")
        return

    try:
        df = pd.read_excel(uploaded_file)
    except Exception as e:
        st.error(f"Erro ao ler a planilha: {e}")
        return

    col_map = {
        "Equipe": "equipe",
        "Consultor": "operador",
        "Produto": "produto",
        "Status": "status",
        "Valor": "valor_entrada",
        "Meta": "valor_entrada",
    }
    df.rename(columns={k: v for k, v in col_map.items() if k in df.columns}, inplace=True)

    if not all(c in df.columns for c in COLUNAS_SISTEMA):
        st.error(f"Faltam colunas na planilha: {COLUNAS_SISTEMA}")
        return

    if salvar_e_avisar(competencia, df):
        st.switch_page("paginas/painel.py")


st.title("Importar relatório")

if "previa_cruzamento" in st.session_state:
    render_previa_cruzamento(st.session_state["previa_cruzamento"])
else:
    modo = st.radio(
        "Como você vai importar?",
        ["Arquivos do SGO (início do mês + status final)", "Planilha já pronta"],
        horizontal=True,
        key="modo_importacao",
    )
    if modo.startswith("Arquivos do SGO"):
        importar_cruzamento()
    else:
        importar_planilha_pronta()
