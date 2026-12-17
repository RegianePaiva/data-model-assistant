import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gerenciar_modelos import (
    _ler_pasta,
    _listar_pdm,
    classificar_modelo,
    selecionar_modelos,
)


def modelo(nome, classificacao, versao):
    return {
        "nome": nome,
        "classificacao": classificacao,
        "versao": list(versao) if versao is not None else None,
    }


class GerenciamentoModelosTests(unittest.TestCase):
    def test_classifica_baseline_e_elaboracao_sem_diferenciar_caixa_ou_acento(self):
        baseline = classificar_modelo("modelo_V12_BASELINE.pdm")
        elaboracao = classificar_modelo("modelo_v13_EM_ELABORAÇÃO.PDM")

        self.assertEqual(baseline["classificacao"], "baseline")
        self.assertEqual(baseline["versao_texto"], "v12")
        self.assertEqual(elaboracao["classificacao"], "em_elaboracao")
        self.assertEqual(elaboracao["versao_texto"], "v13")

    def test_prioriza_elaboracao_e_identifica_baseline_numerica_mais_alta(self):
        modelos = [
            modelo("modelo_v9_BASELINE.pdm", "baseline", (9,)),
            modelo("modelo_v12_BASELINE.pdm", "baseline", (12,)),
            modelo("modelo_v2_em_elaboracao.pdm", "em_elaboracao", (2,)),
        ]

        selecao = selecionar_modelos(modelos)

        self.assertEqual(selecao["baseline"]["versao"], [12])
        self.assertEqual(selecao["selecionado"]["versao"], [2])

    def test_empate_de_versao_nao_escolhe_arquivo_arbitrariamente(self):
        modelos = [
            modelo("a_v6_BASELINE.pdm", "baseline", (6,)),
            modelo("b_v6_BASELINE.pdm", "baseline", (6,)),
        ]

        selecao = selecionar_modelos(modelos)

        self.assertIsNone(selecao["baseline"])
        self.assertIsNone(selecao["selecionado"])
        self.assertTrue(selecao["conflitos"])

    def test_baseline_sem_versao_numerica_nao_e_selecionada(self):
        selecao = selecionar_modelos([
            modelo("modelo_BASELINE.pdm", "baseline", None),
        ])

        self.assertIsNone(selecao["baseline"])
        self.assertIsNone(selecao["selecionado"])
        self.assertIn("Baseline sem versão numérica; seleção suspensa.", selecao["conflitos"])

    def test_ignora_extensoes_auxiliares_e_arquivos_temporarios(self):
        with tempfile.TemporaryDirectory() as diretorio:
            raiz = Path(diretorio)
            for nome in (
                "modelo.PDM",
                "modelo.pdb",
                "extensao.xem",
                "modelo.tmp.pdm",
                "~$modelo.pdm",
            ):
                (raiz / nome).touch()

            encontrados = _listar_pdm(raiz)

        self.assertEqual([item.name for item in encontrados], ["modelo.PDM"])

    def test_falha_preserva_snapshot_valido_anterior(self):
        anterior = {
            "modelos": [{"nome": "modelo_v1_BASELINE.pdm", "catalogo": {"tabelas": []}}],
            "baseline": {"nome": "modelo_v1_BASELINE.pdm"},
            "elaboracao": None,
            "selecionado": {"nome": "modelo_v1_BASELINE.pdm"},
            "conflitos": [],
        }
        with patch("gerenciar_modelos._listar_pdm", side_effect=OSError("OneDrive offline")):
            snapshot, sucesso = _ler_pasta(
                {"nome": "servico"},
                Path("raiz"),
                anterior,
                {},
            )

        self.assertFalse(sucesso)
        self.assertTrue(snapshot["catalogo_preservado"])
        self.assertEqual(snapshot["modelos"], anterior["modelos"])
        self.assertIn("OneDrive offline", snapshot["erro_leitura"])


if __name__ == "__main__":
    unittest.main()
