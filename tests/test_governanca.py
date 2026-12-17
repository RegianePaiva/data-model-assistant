import json
import unittest
from pathlib import Path

from componentes.governanca import (
    validar_consistencia_prefixos,
    validar_governanca,
)


ROOT = Path(__file__).resolve().parents[1]


def catalogo_transaction_id(
    schema="dbmsaudit_curso",
    tabela="tb_auditoria_transacao",
    codigo="transaction_id",
    nome="transaction_id",
    tipo="uuid",
):
    return {
        "arquivo_origem": "auditoria_curso.pdm",
        "tabelas": [
            {
                "schema": schema,
                "codigo": tabela,
                "nome": tabela,
                "object_id": "TABLE:1",
                "atributos": [
                    {
                        "codigo": codigo,
                        "nome": nome,
                        "object_id": "COLUMN:1",
                        "tipo": tipo,
                        "comentario": "Identificador de transação",
                    }
                ],
                "chave_primaria": {"situacao": "nao_declarada"},
            }
        ],
        "relacionamentos": [],
    }


class GovernancaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.padroes = json.loads(
            (ROOT / "padroes.json").read_text(encoding="utf-8")
        )

    def validar(self, catalogo, prefixos=None):
        return validar_governanca(
            catalogo,
            None,
            self.padroes,
            prefixos or {},
            None,
        )["resultados"]

    def test_prefixos_de_coluna_e_tipos_exigem_conjuntos_consistentes(self):
        padroes = {"prefixos_coluna": ["id_"]}
        prefixos = {"tipos_por_prefixo": {"ID": ["integer"]}}
        validar_consistencia_prefixos(padroes, prefixos)

        with self.assertRaisesRegex(ValueError, "Prefixos inconsistentes"):
            validar_consistencia_prefixos(
                padroes,
                {"tipos_por_prefixo": {"id_": ["integer"], "ds_": ["text"]}},
            )

    def test_transaction_id_valido_e_excecao_apenas_para_nomenclatura(self):
        resultados = self.validar(catalogo_transaction_id())
        resultados_coluna = [
            item for item in resultados if item["object_id"] == "COLUMN:1"
        ]
        regras = {item["regra"] for item in resultados_coluna}

        self.assertNotIn("AD004", regras)
        self.assertNotIn("AD019", regras)
        self.assertNotIn("AD025", regras)
        self.assertNotIn("AD026", regras)
        self.assertNotIn("AD028", regras)

    def test_transaction_id_fora_do_contexto_gera_ocorrencia_contextualizada(self):
        casos = [
            catalogo_transaction_id(schema="dbmsaudit_nao_configurado"),
            catalogo_transaction_id(tabela="tb_evento"),
            catalogo_transaction_id(tipo="varchar"),
            catalogo_transaction_id(codigo="transaction_identifier"),
            catalogo_transaction_id(codigo="TRANSACTION_ID"),
        ]
        for catalogo in casos:
            with self.subTest(catalogo=catalogo):
                ocorrencias = [
                    item for item in self.validar(catalogo)
                    if item["regra"] == "AD028"
                ]
                self.assertEqual(len(ocorrencias), 1)
                self.assertEqual(ocorrencias[0]["modelo"], "auditoria_curso.pdm")
                self.assertEqual(
                    ocorrencias[0]["schema"],
                    catalogo["tabelas"][0]["schema"],
                )
                self.assertEqual(
                    ocorrencias[0]["tabela"],
                    catalogo["tabelas"][0]["codigo"],
                )
                self.assertEqual(
                    ocorrencias[0]["coluna"],
                    catalogo["tabelas"][0]["atributos"][0]["codigo"],
                )
                self.assertEqual(ocorrencias[0]["tipo_esperado"], ["uuid"])

    def test_ad006_distingue_capacidade_inteira_de_familia_e_inclui_contexto(self):
        for tipo_filha, esperado in (
            ("bigint", "capacidade inteira"),
            ("varchar", "família de tipos"),
        ):
            with self.subTest(tipo_filha=tipo_filha):
                catalogo = {
                    "arquivo_origem": "modelo.pdm",
                    "tabelas": [
                        {
                            "id_objeto": "T_PARENT",
                            "object_id": "TABLE:PARENT",
                            "schema": "dbmsx",
                            "codigo": "tb_parent",
                            "atributos": [
                                {
                                    "id_objeto": "C_PARENT",
                                    "object_id": "COLUMN:PARENT",
                                    "codigo": "id_parent",
                                    "nome": "id_parent",
                                    "tipo": "integer",
                                }
                            ],
                            "chave_primaria": {"situacao": "nao_declarada"},
                        },
                        {
                            "id_objeto": "T_CHILD",
                            "object_id": "TABLE:CHILD",
                            "schema": "dbmsx",
                            "codigo": "tb_child",
                            "atributos": [
                                {
                                    "id_objeto": "C_CHILD",
                                    "object_id": "COLUMN:CHILD",
                                    "codigo": "id_parent",
                                    "nome": "id_parent",
                                    "tipo": tipo_filha,
                                }
                            ],
                            "chave_primaria": {"situacao": "nao_declarada"},
                        },
                    ],
                    "relacionamentos": [
                        {
                            "object_id": "REFERENCE:1",
                            "id_tabela_pai": "T_PARENT",
                            "id_tabela_filha": "T_CHILD",
                            "tabela_pai": "tb_parent",
                            "tabela_filha": "tb_child",
                            "atributos": [
                                {
                                    "id_atributo_pai": "C_PARENT",
                                    "id_atributo_filha": "C_CHILD",
                                    "atributo_pai": "id_parent",
                                    "atributo_filha": "id_parent",
                                }
                            ],
                        }
                    ],
                }
                ocorrencias = [
                    item for item in self.validar(catalogo)
                    if item["regra"] == "AD006"
                    and item["propriedade"] == "tipo"
                ]
                self.assertEqual(len(ocorrencias), 1)
                self.assertIn(esperado, ocorrencias[0]["mensagem"])
                self.assertEqual(ocorrencias[0]["modelo"], "modelo.pdm")
                self.assertEqual(ocorrencias[0]["schema"], "dbmsx")
                self.assertEqual(ocorrencias[0]["tabela"], "tb_child")
                self.assertEqual(ocorrencias[0]["coluna"], "id_parent")
                self.assertEqual(ocorrencias[0]["tipo_encontrado"], tipo_filha)
                self.assertEqual(ocorrencias[0]["tipo_esperado"], "integer")

    def test_ad019_distingue_capacidade_inteira_de_familia(self):
        catalogo = catalogo_transaction_id()
        tabela = catalogo["tabelas"][0]
        tabela["codigo"] = "tb_item"
        tabela["nome"] = "tb_item"
        tabela["schema"] = "dbmsx"
        tabela["atributos"][0].update({
            "codigo": "id_item",
            "nome": "id_item",
            "tipo": "bigint",
        })
        prefixos = {"tipos_por_prefixo": {"id_": ["integer"]}}

        ocorrencia = next(
            item for item in self.validar(catalogo, prefixos)
            if item["regra"] == "AD019"
        )
        self.assertIn("Divergência de capacidade inteira", ocorrencia["mensagem"])

        tabela["atributos"][0]["tipo"] = "varchar"
        ocorrencia = next(
            item for item in self.validar(catalogo, prefixos)
            if item["regra"] == "AD019"
        )
        self.assertIn("Incompatibilidade de família", ocorrencia["mensagem"])


if __name__ == "__main__":
    unittest.main()
