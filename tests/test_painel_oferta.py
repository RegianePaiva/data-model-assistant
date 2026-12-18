import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import gerenciar_modelos as gerente
from componentes.comparacao_estrutural import comparar_catalogos_detalhados
from componentes.painel_oferta import dados_painel, gerar_painel


class PainelOfertaTests(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.arquivo = Path(pasta.name) / "teste.json"
        self.modelo = {"arquivo_origem": "teste.pdm", "tabelas": [], "relacionamentos": []}
        self.banco = {"banco": "teste", "schemas": []}

    def gravar(self, base, elaboracao):
        dados = comparar_catalogos_detalhados(
            "microsservico_oferta", base, elaboracao, self.banco,
            classificacoes_schemas={"padrao": "nao_classificado", "classificacoes": {}},
        )
        self.arquivo.write_text(json.dumps(dados), encoding="utf-8")
        return dados

    def test_fonte_ausente(self):
        for base, atual, modo in (
            (None, self.modelo, "baseline_postgresql"),
            (self.modelo, None, "elaboracao_postgresql"),
        ):
            with self.subTest(modo=modo):
                self.gravar(base, atual)
                modos = dados_painel(self.arquivo)["modalidades"]
                self.assertEqual(modos[modo]["status"], "NAO_APLICA")
                self.assertEqual(modos["baseline_elaboracao"]["status"], "NAO_APLICA")

    def test_rejeita_indicadores_inconsistentes(self):
        dados = self.gravar(self.modelo, self.modelo)
        dados["modalidades"]["baseline_postgresql"]["quantidade_nao_avaliadas"] += 1
        self.arquivo.write_text(json.dumps(dados), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Indicadores"):
            dados_painel(self.arquivo)

    def test_painel_preserva_template_e_escapa_texto(self):
        modelo = dict(self.modelo, arquivo_origem="</script><script>erro()</script>")
        self.gravar(modelo, self.modelo)
        template = Path(gerente.BASE_DIR) / "templates" / "painel-oferta.html"
        if not template.exists():
            self.skipTest("Template local indisponível")
        html = gerar_painel(self.arquivo).read_text(encoding="utf-8")
        self.assertNotIn(modelo["arquivo_origem"], html)
        self.assertIn("function save()", html)
        self.assertIn("Comparação estrutural", html)
        texto = html.split('id="relatorio">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(texto), dados_painel(self.arquivo))

    def test_falha_conexao_nao_gera_painel(self):
        with patch.object(gerente, "carregar_classificacoes_schemas", return_value={}), \
             patch.object(gerente.postgresql, "extrair_catalogo", side_effect=RuntimeError("offline")), \
             patch.object(gerente, "gerar_painel") as gerar:
            with self.assertRaisesRegex(RuntimeError, "offline"):
                gerente._executar_comparacao_estrutural(
                    {"pastas": [{"nome": "microsservico_oferta"}], "postgres": {}},
                    {}, None, self.arquivo,
                )
            gerar.assert_not_called()

