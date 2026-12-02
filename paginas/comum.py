"""Funções de tela compartilhadas entre as páginas."""

import io

import pandas as pd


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
