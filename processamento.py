"""Regras de tratamento das planilhas de efetividade.

Funções puras (sem Streamlit e sem banco) para poderem ser testadas isoladamente.
"""

import datetime
import io
import re
import unicodedata

import pandas as pd


MESES = [
    "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
    "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
]
MESES_CURTOS = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]


def _sem_acento(texto):
    texto = unicodedata.normalize("NFKD", str(texto))
    return "".join(c for c in texto if not unicodedata.combining(c))


_MES_POR_PALAVRA = {}
for _numero, _nome in enumerate(MESES, start=1):
    _MES_POR_PALAVRA[_sem_acento(_nome).lower()] = _numero
    _MES_POR_PALAVRA[_sem_acento(_nome).lower()[:3]] = _numero


def _ano_completo(ano):
    ano = int(ano)
    return ano + 2000 if ano < 100 else ano


def parsear_competencia(nome):
    """Descobre o mês/ano de um relatório pelo nome antigo (texto livre).

    Exemplos aceitos: "Novembro 2026", "Nov/2023", "nov-23", "11/2026", "2026-11".
    Retorna datetime.date(ano, mes, 1) ou None quando não dá para ter certeza.
    """
    texto = _sem_acento(nome or "").lower().strip()
    if not texto:
        return None

    data_completa = re.search(r"(?<!\d)\d{1,2}[/\-.](\d{1,2})[/\-.](\d{4})(?!\d)", texto)
    if data_completa:
        mes = int(data_completa.group(1))
        return datetime.date(int(data_completa.group(2)), mes, 1) if 1 <= mes <= 12 else None

    numerico = re.search(r"(?<!\d)(\d{1,2})\s*[/\-.]\s*(\d{4}|\d{2})(?!\d)", texto)
    if numerico and 1 <= int(numerico.group(1)) <= 12:
        return datetime.date(_ano_completo(numerico.group(2)), int(numerico.group(1)), 1)

    iso = re.search(r"(?<!\d)(\d{4})\s*[/\-.]\s*(\d{1,2})(?!\d)", texto)
    if iso and 1 <= int(iso.group(2)) <= 12:
        return datetime.date(int(iso.group(1)), int(iso.group(2)), 1)

    palavras = re.findall(r"[a-z]+|\d+", texto)
    meses = {_MES_POR_PALAVRA[p] for p in palavras if p in _MES_POR_PALAVRA}
    if len(meses) != 1:
        return None

    anos = [p for p in palavras if p.isdigit() and (len(p) == 4 or len(p) == 2)]
    anos = [a for a in anos if len(a) == 2 or 1990 <= int(a) <= 2100]
    if len(set(anos)) != 1:
        return None

    return datetime.date(_ano_completo(anos[0]), meses.pop(), 1)


def nome_competencia(competencia):
    """date(2026, 11, 1) -> "Novembro 2026"."""
    return f"{MESES[competencia.month - 1]} {competencia.year}"


def rotulo_curto_competencia(competencia):
    """date(2026, 11, 1) -> "Nov/26"."""
    return f"{MESES_CURTOS[competencia.month - 1]}/{str(competencia.year)[2:]}"


STATUS_APROVADO = "APROVADO"
STATUS_RECUSADO = "Recusado"
STATUS_ANDAMENTO = "EM ANDAMENTO"

# Colunas do relatório do SGO usadas no cruzamento.
COLUNAS_DIA1 = {
    "cpf": "Cpf",
    "equipe": "Supervisor",
    "operador": "Consultor Apelido",
    "produto": "Produto",
    "valor_entrada": "Valor Meta",
}
COLUNAS_FINAL = {
    "cpf": "Cpf",
    "status": "Status",
}


class ArquivoInvalidoError(ValueError):
    """Arquivo sem o formato esperado do relatório do SGO."""


def limpar_dinheiro(valor):
    if isinstance(valor, (int, float)):
        return 0.0 if pd.isna(valor) else float(valor)
    if isinstance(valor, str):
        limpo = valor.replace("R$", "").replace(" ", "").replace(".", "").replace(",", ".")
        try:
            return float(limpo)
        except ValueError:
            return 0.0
    return 0.0


def normalizar_status(texto):
    if not isinstance(texto, str):
        return "Outros"
    texto = texto.upper().strip()
    texto = texto.replace("Í", "I").replace("É", "E").replace("Ã", "A").replace("Ó", "O")

    if any(x in texto for x in ["CONCLU", "PAGO", "APROV", "OK"]):
        return "Concluído"
    if any(x in texto for x in ["RECUS", "CANCEL", "NEGAD", "DEVOL"]):
        return "Recusado"
    if any(x in texto for x in ["ANDAMENT", "ANALISE", "PENDEN", "AGUARD", "ESTEIRA", "DIGITA", "IMPLANT"]):
        return "Em Andamento"

    return "Outros"


def _chave_coluna(nome):
    """Compara nomes de coluna ignorando espaços, maiúsculas e acentos."""
    return " ".join(_sem_acento(nome).lower().split())


def ler_relatorio_sgo(arquivo):
    """Lê o CSV exportado pelo SGO (separador ';', latin-1 ou utf-8).

    Aceita também .xlsx, caso o arquivo tenha sido aberto e salvo no Excel.
    Todas as colunas são lidas como texto para não perder zeros do CPF.
    """
    nome = str(getattr(arquivo, "name", arquivo)).lower()
    if hasattr(arquivo, "read"):
        conteudo = arquivo.read()
    else:
        with open(arquivo, "rb") as f:
            conteudo = f.read()

    if nome.endswith((".xlsx", ".xls")):
        df = pd.read_excel(io.BytesIO(conteudo), dtype=str)
    else:
        for encoding in ("utf-8-sig", "latin-1"):
            try:
                texto = conteudo.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        separador = ";" if texto.split("\n", 1)[0].count(";") >= texto.split("\n", 1)[0].count(",") else ","
        df = pd.read_csv(io.StringIO(texto), sep=separador, dtype=str, keep_default_na=False, na_values=[""])

    df.columns = [str(c).strip() for c in df.columns]
    return df


def _selecionar_colunas(df, colunas, nome_arquivo):
    por_chave = {_chave_coluna(c): c for c in df.columns}
    faltando = [origem for origem in colunas.values() if _chave_coluna(origem) not in por_chave]
    if faltando:
        raise ArquivoInvalidoError(
            f"O arquivo {nome_arquivo} não tem as colunas: {', '.join(faltando)}."
        )
    return pd.DataFrame({destino: df[por_chave[_chave_coluna(origem)]] for destino, origem in colunas.items()})


def normalizar_cpf(serie):
    """Deixa só dígitos e devolve os zeros à esquerda que o SGO/Excel removem."""
    digitos = serie.fillna("").astype(str).str.replace(r"\.0+$", "", regex=True).str.replace(r"\D", "", regex=True)
    return digitos.where(digitos == "", digitos.str.zfill(11))


def _status_final_por_cpf(status_normalizados):
    if (status_normalizados == "Concluído").any():
        return STATUS_APROVADO
    if (status_normalizados == "Recusado").any():
        return STATUS_RECUSADO
    return STATUS_ANDAMENTO


def cruzar_efetividade(df_dia1, df_final):
    """Aplica o status final às propostas enviadas no início do mês.

    Regra (a mesma do PROCV manual, buscando pelo CPF):
    - CPF com algum contrato Concluído no status final -> APROVADO
    - CPF só com Recusado no status final              -> Recusado
    - CPF que não aparece no status final              -> EM ANDAMENTO

    Retorna (resultado, diagnostico). O resultado tem as colunas aceitas pelo
    sistema: equipe, operador, produto, status, valor_entrada (+ cpf para conferência).
    """
    base = _selecionar_colunas(df_dia1, COLUNAS_DIA1, "do início do mês")
    final = _selecionar_colunas(df_final, COLUNAS_FINAL, "de status final")

    base["cpf"] = normalizar_cpf(base["cpf"])
    final["cpf"] = normalizar_cpf(final["cpf"])
    final["status_normalizado"] = final["status"].apply(normalizar_status)
    final = final[final["cpf"] != ""]

    status_por_cpf = final.groupby("cpf")["status_normalizado"].apply(_status_final_por_cpf)
    status_do_final = final.groupby("cpf")["status"].apply(lambda s: " | ".join(sorted(set(s.astype(str)))))

    for coluna in ("equipe", "operador", "produto"):
        base[coluna] = base[coluna].fillna("").astype(str).str.strip()
    base["valor_entrada"] = base["valor_entrada"].apply(limpar_dinheiro)
    base["status"] = base["cpf"].map(status_por_cpf).fillna(STATUS_ANDAMENTO)
    base["status_no_arquivo_final"] = base["cpf"].map(status_do_final).fillna("")

    resultado = base[["equipe", "operador", "produto", "status", "valor_entrada", "cpf", "status_no_arquivo_final"]]

    status_finais_reconhecidos = final["status_normalizado"].isin(["Concluído", "Recusado"])
    conflitos = final.groupby("cpf")["status_normalizado"].agg(
        lambda s: (s == "Concluído").any() and (s == "Recusado").any()
    )
    cpfs_base = set(base["cpf"]) - {""}

    diagnostico = {
        "linhas_dia1": len(base),
        "linhas_final": len(df_final),
        "sem_cpf_dia1": int((base["cpf"] == "").sum()),
        "cpf_repetido_dia1": int(base.loc[base["cpf"] != "", "cpf"].duplicated(keep=False).sum()),
        "cpfs_concluido_e_recusado": int(conflitos[conflitos].index.isin(list(cpfs_base)).sum()),
        "cpfs_final_fora_do_dia1": len(set(final["cpf"]) - cpfs_base),
        "status_final_nao_reconhecidos": sorted(set(final.loc[~status_finais_reconhecidos, "status"].astype(str))),
        "por_status": resultado.groupby("status")["valor_entrada"].agg(["count", "sum"]).to_dict("index"),
    }

    if not status_finais_reconhecidos.any():
        raise ArquivoInvalidoError(
            "O arquivo de status final não tem nenhuma linha Concluída ou Recusada. "
            "Confira se os arquivos não foram trocados."
        )

    return resultado.reset_index(drop=True), diagnostico
