import copy
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

from interpretadores.powerdesigner import _metodo_indice, ler_modelo
from test_comparacao_estrutural import catalogos, comparar


def metodo(xml="", pg=True):
    return _metodo_indice(ET.fromstring(f"<Index>{xml}</Index>"), pg)


class MetodosIndicesTests(unittest.TestCase):
    def test_dbms_e_ausencia_confirmada(self):
        xml = """<Root><Model><DBMS><Shortcut><Name>PostgreSQL 8 - SISTEC</Name></Shortcut></DBMS>
        <Table Id="t"><Code>tb</Code><Indexes><Index Id="i"><Code>ix</Code>
        <PhysicalOptions>where ativo = TRUE;</PhysicalOptions></Index></Indexes></Table></Model></Root>"""
        with tempfile.TemporaryDirectory() as pasta:
            p = Path(pasta) / "modelo.pdm"
            p.write_bytes(xml.encode())
            indice = ler_modelo(p)["tabelas"][0]["indices"][0]
            self.assertEqual(p.read_bytes(), xml.encode())
            self.assertEqual(indice["opcoes_fisicas"], "where ativo = TRUE;")
            self.assertEqual(indice["origem_metodo"], "PADRAO_POSTGRESQL")
            self.assertIsNone(indice["metodo_original"])
            self.assertEqual(indice["metodo"], "btree")

    def test_sem_sgbd_e_opcoes_inconclusivas(self):
        self.assertIsNone(metodo(pg=False)["metodo"])
        for xml in ("<PhysicalOptions/>", "<PhysicalOptions>USING</PhysicalOptions>",
                    "<PhysicalOptions>USING hash USING gin</PhysicalOptions>",
                    "<PhysicalOptions><Method>hash</Method></PhysicalOptions>",
                    "<ExtendedAttributesText>AccessMethod,5=GIN</ExtendedAttributesText>",
                    "<ExtendedAttributesText>desconhecido</ExtendedAttributesText>",
                    "<AccessMethod>gin</AccessMethod><IndexMethod>hash</IndexMethod>"):
            with self.subTest(xml=xml):
                self.assertEqual(metodo(xml)["origem_metodo"], "EXTRACAO_INCONCLUSIVA")

    def test_explicito_e_original(self):
        for xml in ("<PhysicalOptions>USING GiN WHERE x</PhysicalOptions>",
                    "<AccessMethod>GiN</AccessMethod>",
                    "<ExtendedAttributesText>AccessMethod,3=GiN</ExtendedAttributesText>"):
            dados = metodo(xml)
            self.assertEqual(dados["metodo_original"], "GiN")
            self.assertEqual(dados["metodo"], "gin")
        self.assertEqual(metodo("<PhysicalOptions>NULLS NOT DISTINCT</PhysicalOptions>")["metodo"], "btree")

    def comparar(self, indices, banco):
        m, b = catalogos()
        m["tabelas"][0]["indices"] = indices
        b["schemas"][0]["tabelas"][0]["indices"] = banco
        return comparar(m, None, b)["modalidades"]["baseline_postgresql"]["auditoria_metodos_indices"]

    def setUp(self):
        self.pdm = {"codigo": "ix", "colunas": ["nm_item"], "unico": False,
                    "definicao_disponivel": True, **metodo()}
        self.pg = {"nome": "renomeado", "colunas": [{"nome": "nm_item"}],
                   "unico": False, "metodo": "btree"}

    def test_troca_de_metodos_em_indices_distintos(self):
        segundo = dict(self.pdm, codigo="outro", colunas=["id_item"],
                       **metodo("<AccessMethod>hash</AccessMethod>"))
        pg2 = dict(self.pg, nome="outro", colunas=[{"nome": "id_item"}])
        pares = self.comparar([self.pdm, segundo], [pg2, dict(self.pg, metodo="hash")])
        self.assertEqual([p["classificacao"] for p in pares], ["DIVERGENCIA_ESTRUTURAL"] * 2)

    def test_nome_diferente_predicado_e_ordem(self):
        self.pdm.update(colunas=["nm_item", "id_item"], opcoes_fisicas="WHERE ativo = TRUE;")
        self.pg.update(predicado="ativo = true")
        self.pg["colunas"].append({"nome": "id_item"})
        self.assertEqual(self.comparar([self.pdm], [self.pg])[0]["classificacao"], "IGUAL")
        self.pg["colunas"].reverse()
        self.assertTrue(all(p["classificacao"] == "NAO_APLICAVEL"
                            for p in self.comparar([self.pdm], [self.pg])))

    def test_ambiguidade_e_falta_de_evidencia(self):
        pares = self.comparar([self.pdm], [self.pg, copy.deepcopy(self.pg)])
        self.assertTrue(all(p["classificacao"] == "NAO_AVALIADA" for p in pares))
        self.pg["metodo"] = None
        self.assertEqual(self.comparar([self.pdm], [self.pg])[0]["classificacao"], "NAO_AVALIADA")

