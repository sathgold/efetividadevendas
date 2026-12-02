import datetime
import io
import os
import sys
import unittest

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from processamento import (  # noqa: E402
    ArquivoInvalidoError,
    cruzar_efetividade,
    ler_relatorio_sgo,
    nome_competencia,
    normalizar_cpf,
    parsear_competencia,
    rotulo_curto_competencia,
)


CABECALHO = "Loja;Status;Supervisor;Consultor Apelido;Consultor Nome;Cpf;Produto;Contrato Banco;{meta}\n"


def csv_sgo(linhas, meta="Valor Meta"):
    texto = CABECALHO.format(meta=meta) + "".join(";".join(l) + "\n" for l in linhas)
    arquivo = io.BytesIO(texto.encode("latin-1"))
    arquivo.name = "relatorio.csv"
    return arquivo


def linha(status, cpf, contrato, valor="1000,00", supervisor="Julia Cordeiro ", apelido="Ana"):
    return ["SATH", status, supervisor, apelido, "Ana Maria", cpf, "MARGEM LIMPA", contrato, valor]


class CruzamentoTest(unittest.TestCase):
    def cruzar(self, dia1, final):
        return cruzar_efetividade(
            ler_relatorio_sgo(csv_sgo(dia1)),
            ler_relatorio_sgo(csv_sgo(final, meta=" Valor Meta ")),
        )

    def test_regra_de_status_pelo_cpf(self):
        dia1 = [
            linha("Enviado Nov Fidelizado", "11111111111", "C1"),
            linha("Enviado Nov Perdido", "22222222222", "C2"),
            linha("Enviado Nov Fidelizado", "33333333333", "C3"),
        ]
        final = [
            # concluiu com contrato novo: o cruzamento precisa ser pelo CPF
            linha("Concluído", "11111111111", "999"),
            linha("Recusado", "22222222222", "C2"),
            linha("Recusado", "22222222222", "C2b"),
            # venda nova que não estava no dia 1: ignorada
            linha("Concluído", "44444444444", "C4"),
        ]
        resultado, diag = self.cruzar(dia1, final)

        self.assertEqual(resultado["status"].tolist(), ["APROVADO", "Recusado", "EM ANDAMENTO"])
        self.assertEqual(len(resultado), 3)
        self.assertEqual(diag["cpfs_final_fora_do_dia1"], 1)

    def test_concluido_prevalece_sobre_recusado(self):
        resultado, diag = self.cruzar(
            [linha("Enviado", "11111111111", "C1")],
            [linha("Recusado", "11111111111", "C1"), linha("Concluído", "11111111111", "C9")],
        )
        self.assertEqual(resultado.loc[0, "status"], "APROVADO")
        self.assertEqual(diag["cpfs_concluido_e_recusado"], 1)

    def test_cpf_sem_zero_a_esquerda_casa(self):
        resultado, _ = self.cruzar(
            [linha("Enviado", "123.456.789-01", "C1")],
            [linha("Concluído", "12345678901", "C9")],
        )
        self.assertEqual(resultado.loc[0, "status"], "APROVADO")

        resultado, _ = self.cruzar(
            [linha("Enviado", "01234567890", "C1")],
            [linha("Recusado", "1234567890", "C1")],
        )
        self.assertEqual(resultado.loc[0, "status"], "Recusado")

    def test_colunas_e_valor_vem_do_dia1(self):
        resultado, _ = self.cruzar(
            [linha("Enviado", "11111111111", "C1", valor="12112,9", apelido="Ires")],
            [linha("Concluído", "11111111111", "C9", valor=" R$ 18.119,07 ")],
        )
        self.assertEqual(resultado.loc[0, "equipe"], "Julia Cordeiro")
        self.assertEqual(resultado.loc[0, "operador"], "Ires")
        self.assertEqual(resultado.loc[0, "produto"], "MARGEM LIMPA")
        self.assertAlmostEqual(resultado.loc[0, "valor_entrada"], 12112.90)

    def test_arquivo_sem_coluna_obrigatoria(self):
        dia1 = pd.DataFrame({"Cpf": ["1"], "Supervisor": ["X"]})
        final = pd.DataFrame({"Cpf": ["1"], "Status": ["Concluído"]})
        with self.assertRaises(ArquivoInvalidoError):
            cruzar_efetividade(dia1, final)

    def test_arquivos_trocados(self):
        dia1 = [linha("Enviado Nov Fidelizado", "11111111111", "C1")]
        with self.assertRaises(ArquivoInvalidoError):
            self.cruzar(dia1, dia1)

    def test_le_csv_utf8(self):
        texto = "Cpf;Status\n12345678901;Concluído\n"
        arquivo = io.BytesIO(texto.encode("utf-8"))
        arquivo.name = "x.csv"
        df = ler_relatorio_sgo(arquivo)
        self.assertEqual(df.loc[0, "Status"], "Concluído")

    def test_normalizar_cpf(self):
        serie = pd.Series(["1234567890", "123.456.789-01", None, "1234567890.0"])
        self.assertEqual(normalizar_cpf(serie).tolist(), ["01234567890", "12345678901", "", "01234567890"])


class CompetenciaTest(unittest.TestCase):
    def test_nomes_antigos_viram_mes_ano(self):
        casos = {
            "Novembro 2026": datetime.date(2026, 11, 1),
            "Nov/2023": datetime.date(2023, 11, 1),
            "nov-23": datetime.date(2023, 11, 1),
            "11/2026": datetime.date(2026, 11, 1),
            "2026-11": datetime.date(2026, 11, 1),
            "01/11/2026": datetime.date(2026, 11, 1),
            "Março 2025": datetime.date(2025, 3, 1),
            "Margem Limpa Nov 2026": datetime.date(2026, 11, 1),
            "Efetividade Set 26": datetime.date(2026, 9, 1),
        }
        for nome, esperado in casos.items():
            with self.subTest(nome=nome):
                self.assertEqual(parsear_competencia(nome), esperado)

    def test_nomes_ambiguos_nao_sao_adivinhados(self):
        for nome in ["Base teste", "Novembro", "Out e Nov 2026", "", None]:
            with self.subTest(nome=nome):
                self.assertIsNone(parsear_competencia(nome))

    def test_rotulos(self):
        self.assertEqual(nome_competencia(datetime.date(2026, 3, 1)), "Março 2026")
        self.assertEqual(rotulo_curto_competencia(datetime.date(2026, 11, 1)), "Nov/26")


if __name__ == "__main__":
    unittest.main()
