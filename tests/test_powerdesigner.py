import hashlib
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

from interpretadores.powerdesigner import ler_modelo, recuperar_relacionamentos


class LeitorPowerDesignerTests(unittest.TestCase):
    def test_xml_invalido_e_tratado_em_memoria_e_objectids_preservados(self):
        documento = """<?xml version="1.0" encoding="UTF-8"?>
<Model Id="m1">
  <ObjectID>MODEL:1</ObjectID><Name>Modelo sintético</Name><Code>modelo</Code>
  <Users><User Id="u1">
    <ObjectID>OWNER:1</ObjectID><Name>Owner de teste</Name><Code>dbms_teste</Code>
  </User></Users>
  <Tables>
    <Table Id="t1">
      <ObjectID>TABLE:1</ObjectID><Name>Item</Name><Code>tb_item</Code>
      <Owner><User Ref="u1"/></Owner>
      <Comment>Comentário inválido: \x01</Comment>
      <Columns><Column Id="c1">
        <ObjectID>COLUMN:1</ObjectID><Name>Identificador</Name><Code>id_item</Code>
        <DataType>integer</DataType><Identity>1</Identity>
        <Column.Mandatory>1</Column.Mandatory>
        <Comment>Identificador</Comment>
      </Column><Column Id="c2">
        <ObjectID>COLUMN:2</ObjectID><Name>Nome</Name><Code>nm_item</Code>
        <DataType>varchar(50)</DataType>
      </Column></Columns>
      <PrimaryKey><Key Ref="k1"/></PrimaryKey>
      <Keys><Key Id="k1">
        <ObjectID>PK:1</ObjectID><Name>Chave primária</Name>
        <Code>pk_item</Code><ConstraintName>pk_item</ConstraintName>
        <Key.Columns><Column Ref="c1"/></Key.Columns>
      </Key></Keys>
    </Table>
  </Tables>
</Model>
"""
        with tempfile.TemporaryDirectory() as diretorio:
            caminho = Path(diretorio) / "sintetico.pdm"
            caminho.write_bytes(documento.encode("utf-8"))
            hash_original = hashlib.sha256(caminho.read_bytes()).digest()
            catalogo = ler_modelo(caminho)
            self.assertEqual(hashlib.sha256(caminho.read_bytes()).digest(), hash_original)

        self.assertEqual(catalogo["model_object_id"], "MODEL:1")
        self.assertEqual(catalogo["tabelas"][0]["object_id"], "TABLE:1")
        self.assertEqual(catalogo["tabelas"][0]["schema"], "dbms_teste")
        self.assertEqual(
            catalogo["tabelas"][0]["owner"]["object_id"],
            "OWNER:1",
        )
        self.assertEqual(
            catalogo["tabelas"][0]["owner"]["codigo"],
            "dbms_teste",
        )
        self.assertEqual(
            catalogo["tabelas"][0]["atributos"][0]["object_id"],
            "COLUMN:1",
        )
        self.assertTrue(catalogo["tabelas"][0]["atributos"][0]["identity"])
        self.assertFalse(catalogo["tabelas"][0]["atributos"][1]["identity"])
        self.assertFalse(catalogo["tabelas"][0]["atributos"][1]["obrigatorio"])
        self.assertEqual(
            catalogo["tabelas"][0]["chave_primaria"]["object_id"],
            "PK:1",
        )
        self.assertEqual(catalogo["problemas_leitura"][0]["quantidade"], 1)

    def test_join_sem_coluna_filha_permanece_nao_resolvido(self):
        xml = ET.fromstring("""<Model>
  <References><Reference Id="r1">
    <ParentTable><Table Ref="t1"/></ParentTable>
    <ChildTable><Table Ref="t2"/></ChildTable>
    <Joins><ReferenceJoin>
      <Object1><Column Ref="c1"/></Object1>
    </ReferenceJoin></Joins>
  </Reference></References>
</Model>""")
        tabelas = [
            {
                "id_objeto": "t1",
                "object_id": "TABLE:1",
                "codigo": "tb_parent",
                "schema": "dbmsx",
                "atributos": [{"id_objeto": "c1", "codigo": "id_parent"}],
            },
            {
                "id_objeto": "t2",
                "object_id": "TABLE:2",
                "codigo": "tb_child",
                "schema": "dbmsx",
                "atributos": [{"id_objeto": "c2", "codigo": "id_parent"}],
            },
        ]

        referencias = recuperar_relacionamentos(xml, tabelas)

        self.assertEqual(referencias[0]["atributos"][0]["atributo_pai"], "id_parent")
        self.assertIsNone(referencias[0]["atributos"][0]["atributo_filha"])
        self.assertEqual(referencias[0]["situacao"], "referencia_nao_resolvida")


if __name__ == "__main__":
    unittest.main()
