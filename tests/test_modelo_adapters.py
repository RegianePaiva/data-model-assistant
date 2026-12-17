import unittest
from pathlib import Path
from unittest.mock import patch

import comparar_modelo
import validar_pdm
from componentes.impacto import analisar_impacto
from gerenciar_modelos import obter_catalogo_selecionado


class AdaptadoresModelosTests(unittest.TestCase):
    def test_comparador_delega_ao_comando_centralizado(self):
        with patch("comparar_modelo.main_gerenciador", return_value=7) as delegado:
            resultado = comparar_modelo.main(["--pasta", "servico"])

        self.assertEqual(resultado, 7)
        delegado.assert_called_once_with(["validar", "--pasta", "servico"])

    def test_validacao_legada_preserva_execucao_offline(self):
        with patch("validar_pdm.main_gerenciador", return_value=0) as delegado:
            resultado = validar_pdm.main(["--pasta", "servico"])

        self.assertEqual(resultado, 0)
        delegado.assert_called_once_with([
            "validar",
            "--somente-governanca",
            "--pasta",
            "servico",
        ])

    def test_validacao_legada_nao_duplica_flag_offline(self):
        with patch("validar_pdm.main_gerenciador", return_value=0) as delegado:
            validar_pdm.main(["--somente-governanca", "--pasta", "servico"])

        delegado.assert_called_once_with([
            "validar",
            "--somente-governanca",
            "--pasta",
            "servico",
        ])

    def test_obter_catalogo_usa_snapshot_selecionado_preservado(self):
        catalogo = {"arquivo_origem": "modelo.pdm", "tabelas": []}
        estado = {
            "modelo_selecionado": "modelo.pdm",
            "status_leitura": "FALHA",
        }
        inventario = {
            "detalhes": {
                "servico": {
                    "inventario": estado,
                    "modelos": [
                        {"caminho": "modelo.pdm", "catalogo": catalogo},
                    ],
                },
            },
        }
        with patch(
            "gerenciar_modelos.executar_inventario",
            return_value=(inventario, Path("inventario.json")),
        ):
            resultado, estado_resultado = obter_catalogo_selecionado(
                "servico",
                Path("config.json"),
            )

        self.assertIs(resultado, catalogo)
        self.assertIs(estado_resultado, estado)

    def test_obter_catalogo_rejeita_pasta_sem_selecao(self):
        inventario = {
            "detalhes": {
                "servico": {
                    "inventario": {
                        "modelo_selecionado": None,
                        "conflitos": ["Empate de versão."],
                    },
                    "modelos": [],
                },
            },
        }
        with patch(
            "gerenciar_modelos.executar_inventario",
            return_value=(inventario, Path("inventario.json")),
        ):
            with self.assertRaisesRegex(ValueError, "Empate de versão"):
                obter_catalogo_selecionado("servico", Path("config.json"))

    def test_analise_de_impacto_filtra_relacionamentos_por_tabela(self):
        dependencia = {"codigo": "fk_item", "tabela_pai": "tb_item"}
        catalogo = {
            "relacionamentos": [
                dependencia,
                {"codigo": "fk_outro", "tabela_pai": "tb_outro"},
            ],
        }

        self.assertEqual(analisar_impacto(catalogo, "tb_item"), [dependencia])


if __name__ == "__main__":
    unittest.main()
