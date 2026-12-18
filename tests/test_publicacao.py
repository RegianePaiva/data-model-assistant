import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import gerenciar_modelos as gerente
from componentes.comparacao_estrutural import comparar_catalogos_detalhados
from componentes.publicacao import publicar_painel


class PublicacaoTests(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory(prefix="teste painel ")
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.fixo = self.raiz / "painel.html"
        self.fixo.write_bytes(b"anterior")
        self.historico = self.raiz / "execucao.html"
        self.historico.write_bytes(b'<html><script id="relatorio">{}</script></html>')
        self.item = {"status": "GERADO", "situacao_leitura": "OK",
                     "painel_html": str(self.historico), "pasta": "teste",
                     "relatorio_json": "teste.json", "relatorio_csv": "teste.csv",
                     "modalidades": {}}

    def test_publicacao_preserva_historicos(self):
        primeiro = self.historico.read_bytes()
        self.assertEqual(publicar_painel([self.item]), self.fixo)
        self.assertEqual(self.fixo.read_bytes(), primeiro)
        outro = self.raiz / "nova.html"
        outro.write_bytes(primeiro.replace(b"{}", b'{"v":2}'))
        publicar_painel([dict(self.item, painel_html=str(outro))])
        self.assertEqual(self.historico.read_bytes(), primeiro)
        self.assertEqual(self.fixo.read_bytes(), outro.read_bytes())

    def test_lote_incompleto_e_html_truncado(self):
        for falha in ({"status": "SEM_CATALOGO"}, {"situacao_leitura": "FALHA"}):
            with self.assertRaises(ValueError):
                publicar_painel([self.item, {**self.item, **falha}])
        self.historico.write_bytes(b"<html>")
        with self.assertRaises(ValueError):
            publicar_painel([self.item])
        self.assertEqual(self.fixo.read_bytes(), b"anterior")

    def test_falha_na_substituicao(self):
        with patch.object(Path, "replace", side_effect=PermissionError), self.assertRaises(PermissionError):
            publicar_painel([self.item])
        self.assertEqual(self.fixo.read_bytes(), b"anterior")
        self.assertFalse(list(self.raiz.glob("*.tmp")))

    def test_abertura_so_apos_sucesso_e_com_opcao(self):
        cmd = ["comparar-estrutural"]
        with patch.object(gerente, "executar_inventario", return_value=({}, "inv")), \
             patch.object(gerente, "imprimir_inventario"), \
             patch.object(gerente, "carregar_configuracao", return_value={}), \
             patch.object(gerente, "_executar_comparacao_estrutural", return_value=[self.item]) as executar, \
             patch("componentes.publicacao.webbrowser.open") as abrir, redirect_stdout(io.StringIO()):
            self.assertEqual(gerente.main(cmd), 0)
            abrir.assert_not_called()
            self.assertEqual(gerente.main(cmd + ["--abrir-painel"]), 0)
            abrir.assert_called_once_with(self.fixo.as_uri(), new=2)
            executar.side_effect = RuntimeError("offline")
            self.assertEqual(gerente.main(cmd + ["--abrir-painel"]), 2)
            self.assertEqual(abrir.call_count, 1)

    def test_outra_pasta_sem_dados_legados(self):
        dados = comparar_catalogos_detalhados(
            "servico_alternativo", {"tabelas": [], "relacionamentos": []}, None,
            {"schemas": [], "banco": "local"},
            classificacoes_schemas={"classificacoes": {}, "padrao": "negocio"})
        origem = self.raiz / "alternativo.json"
        origem.write_text(json.dumps(dados), encoding="utf-8")
        publicar_painel([dict(self.item, painel_html=None, relatorio_json=str(origem))])
        html = self.fixo.read_text(encoding="utf-8")
        self.assertIn("servico_alternativo", html)
        self.assertIn("Última atualização", html)
        self.assertNotIn("const db=", html)
        self.assertNotIn("Oferta V6", html)
        self.assertTrue(origem.with_suffix(".html").exists())

