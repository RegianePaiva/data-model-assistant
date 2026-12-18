import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

from componentes.piloto import consolidar, previa_retencao
from interpretadores.powerdesigner import _extrair_indices
from test_comparacao_estrutural import catalogos, comparar


class PilotoTests(unittest.TestCase):
    def test_obrigatoriedade(self):
        for valor, esperado in [(True, None), (False, "DIVERGENCIA_ESTRUTURAL"), (None, "NAO_AVALIADA")]:
            with self.subTest(valor=valor):
                m, b = catalogos()
                m["tabelas"][0]["atributos"][0]["obrigatorio"] = valor
                itens = comparar(m, None, b)["diferencas"]
                classes = [i["classificacao"] for i in itens if i["coluna"] == "id_item"
                           and i["propriedade"] == "obrigatoriedade"]
                self.assertEqual(classes, [esperado] if esperado else [])

    def test_referencia_parcial_de_indice(self):
        xml = ET.fromstring("""<Table><Indexes><Index Id="i"><IndexColumns>
          <IndexColumn><Column><Column Ref="a"/></Column></IndexColumn>
          <IndexColumn/></IndexColumns></Index></Indexes></Table>""")
        indice = _extrair_indices(xml, {"a": {"codigo": "id"}})[0]
        self.assertFalse(indice["definicao_disponivel"])

    def test_metodo_explicito_e_check_incompleto(self):
        m, b = catalogos()
        t = m["tabelas"][0]
        t["indices"] = [{"colunas": ["id_item"], "unico": False, "definicao_disponivel": True,
                         "opcoes_fisicas": "USING hash"}]
        t["checks"] = [{"nome": "ck", "definicao": None}]
        from componentes.comparacao_estrutural import _normalizar_catalogo
        ent = _normalizar_catalogo(m, banco=False, owners_em_elaboracao=set()).entidades
        self.assertEqual(ent["dbmsx", "tb_item", "INDEX", "INDEX"]["metodos"].valor[0]["metodo"], "hash")
        self.assertFalse(ent["dbmsx", "tb_item", "CHECK", "CHECK"]["definicoes"].avaliado)

    def test_compartilhamento(self):
        m, b = catalogos()
        r = comparar(m, None, b)
        unico = consolidar([r], {"dbmsx"})
        lote = consolidar([r, dict(r, microsservico="outro")], {"dbmsx"})
        self.assertEqual(len(lote["compartilhadas"]), 1)
        self.assertEqual(lote["objetos_com_divergencia_estrutural"], unico["objetos_com_divergencia_estrutural"])

    def test_simulacao_preserva_arquivos_e_agrupa_execucoes(self):
        with tempfile.TemporaryDirectory() as pasta:
            p = Path(pasta)
            for grupo in ("a", "b"):
                for dia in ("01", "02"):
                    for ext in ("json", "csv", "html"):
                        (p / f"comparacao_estrutural_{grupo}_202601{dia}_120000_000000.{ext}").touch()
            (p / "inventario.json").touch()
            candidatos = previa_retencao(p, 1)
            self.assertEqual(len(candidatos), 6)
            self.assertTrue(all("20260101" in a.name for a in candidatos))
            self.assertEqual(len(list(p.iterdir())), 13)
            with self.assertRaises(ValueError):
                previa_retencao(p, 0)
