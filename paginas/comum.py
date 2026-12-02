"""Funções de tela compartilhadas entre as páginas."""

import io

import pandas as pd
import streamlit as st
from matplotlib.colors import LinearSegmentedColormap


# Cores das séries dos gráficos (ordem fixa; validadas para daltonismo e contraste).
PALETA_SERIES_CLARO = ["#2C00FA", "#BAAA2F", "#ee7fac", "#008a17"]
PALETA_SERIES_ESCURO = ["#7B68FF", "#B0A030", "#e24d8b", "#0aac23"]


def modo_escuro():
    return st.context.theme.type == "dark"


def paleta_series():
    return PALETA_SERIES_ESCURO if modo_escuro() else PALETA_SERIES_CLARO


def mapa_cores_efetividade():
    """Degradê de uma cor só (da marca) para destacar a % de efetividade nas tabelas."""
    cores = ["#262D3A", "#7B68FF"] if modo_escuro() else ["#F0F2F8", "#2C00FA"]
    return LinearSegmentedColormap.from_list("sath_efetividade", cores)


FORMATO_REAIS = "R$ {:,.2f}"
FORMATO_PCT = "{:.2f}%"


def to_excel(df, abas_extras=None):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="xlsxwriter") as writer:
        df.to_excel(writer, index=False, sheet_name="Relatorio")
        for nome_aba, df_aba in (abas_extras or {}).items():
            df_aba.to_excel(writer, index=False, sheet_name=nome_aba)
    return output.getvalue()


def adicionar_percentuais(df):
    """Acrescenta % de efetividade, andamento e recusa sobre o volume."""
    volume = df["Volume"].where(df["Volume"] != 0)
    df["% Efetividade"] = (df["Concluido"] / volume * 100).fillna(0)
    df["% Em Andamento"] = (df["EmAndamento"] / volume * 100).fillna(0)
    df["% Recusa"] = (df["Recusado"] / volume * 100).fillna(0)
    return df


FORMATOS_TABELA = {
    "Volume": FORMATO_REAIS,
    "Concluido": FORMATO_REAIS,
    "EmAndamento": FORMATO_REAIS,
    "Recusado": FORMATO_REAIS,
    "% Efetividade": FORMATO_PCT,
    "% Em Andamento": FORMATO_PCT,
    "% Recusa": FORMATO_PCT,
    "% Repr. Empresa": FORMATO_PCT,
}


def formatos_presentes(df):
    return {coluna: formato for coluna, formato in FORMATOS_TABELA.items() if coluna in df.columns}
