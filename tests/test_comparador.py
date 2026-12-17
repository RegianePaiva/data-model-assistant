import json
import tempfile
import unittest
from pathlib import Path

from componentes.comparador import (
    _classificar_comentario,
    _normalizar_check,
    _parse_tipo,
    _valor_serial_equivalente,
    comparar_baseline,
    comparar_catalogos,
    gerar_relatorio_comparacao,
)
from componentes.governanca import validar_governanca
from componentes.relatorio_excel import exportar_comparacao, exportar_excel


def catalogos_minimos():
    modelo = {
        "arquivo_origem": "sintetico.pdm",
        "schemas": ["dbmsx"],
        "tabelas": [
            {
                "schema": "dbmsx",
                "codigo": "tb_item",
                "object_id": "O:TABLE",
                "comentario": "Item",
                "atributos": [
                    {
                        "codigo": "id",
                        "object_id": "O:COLUMN",
                        "tipo": "integer",
                        "obrigatorio": True,
                        "default": None,
                        "comentario": "",
                    }
                ],
                "chave_primaria": {
                    "situacao": "identificada",
                    "object_id": "O:PK",
                    "constraint_pk": "pk_item",
                    "atributos": ["id"],
                },
                "chaves_unicas": [],
                "checks": [],
                "indices": [],
            }
        ],
        "relacionamentos": [],
    }
    banco = {
        "banco": "postgres",
        "versao": "17",
        "schemas": [
            {
                "nome": "dbmsx",
                "tabelas": [
                    {
                        "nome": "tb_item",
                        "comentario": "Item",
                        "colunas": [
                            {
                                "nome": "id",
                                "tipo": "integer",
                                "obrigatorio": True,
                                "default": None,
                                "comentario": "",
                            }
                        ],
                        "constraints": [
                            {
                                "nome": "pk_item",
                                "tipo": "PRIMARY KEY",
                                "colunas": ["id"],
                            }
                        ],
                        "indices": [
                            {
                                "nome": "pk_item",
                                "unico": True,
                                "criado_por_constraint": True,
                                "colunas": [{"nome": "id", "expressao": "id", "chave": True}],
                            }
                        ],
                    }
                ],
            }
        ],
    }
    return modelo, banco


class ComparadorTests(unittest.TestCase):
    def test_serial_nao_e_equivalente_a_identity_postgresql(self):
        serial = {"tipo": "serial"}
        self.assertTrue(
            _valor_serial_equivalente(
                serial,
                {"default": "nextval('tb_item_id_seq'::regclass)"},
            )
        )
        self.assertFalse(
            _valor_serial_equivalente(
                serial,
                {"identity": "a", "default": None},
            )
        )

    def test_classifica_seis_estados_de_comentario(self):
        casos = [
            (None, None, "AUSENTE_EM_AMBOS"),
            ("Descrição", None, "AUSENTE_NO_BANCO"),
            (None, "Descrição", "AUSENTE_NO_MODELO"),
            ("Texto", "Texto diferente", "DIVERGENTE"),
            ("Texto\ncom espaço", "Texto com espaço", "DIFERENCA_SO_ESPACOS_QUEBRAS"),
            ("Texto", "Texto", "CONFORME"),
        ]
        for modelo, banco, esperado in casos:
            with self.subTest(modelo=modelo, banco=banco):
                self.assertEqual(_classificar_comentario(modelo, banco), esperado)

    def test_normaliza_tipo_postgresql_e_equivalencias_check(self):
        self.assertEqual(
            _parse_tipo("character varying", {"comprimento": 20})["familia"],
            "varchar",
        )
        self.assertEqual(
            _parse_tipo("numeric(10, 2)", {})["precisao"],
            10,
        )
        self.assertEqual(
            _normalizar_check("status IN ('A', 'B')"),
            _normalizar_check(
                "(status)::text = ANY "
                "(ARRAY['A'::character varying, 'B'::character varying]::text[])"
            ),
        )
        self.assertEqual(
            _normalizar_check("idade BETWEEN 1 AND 10"),
            _normalizar_check("idade >= 1 AND idade <= 10"),
        )
        self.assertEqual(
            _normalizar_check("to_char(data_ref, 'YYYYMM')", {"data_ref"}),
            _normalizar_check(
                "to_char(data_ref::timestamp with time zone, 'YYYYMM')",
                {"data_ref"},
            ),
        )
        self.assertNotEqual(
            _normalizar_check("to_char(data_ref, 'YYYYMM')"),
            _normalizar_check(
                "to_char(data_ref::timestamp with time zone, 'YYYYMM')"
            ),
        )

    def test_distingue_capacidade_inteira_de_incompatibilidade_de_familia(self):
        modelo, banco = catalogos_minimos()
        modelo["tabelas"][0]["atributos"][0]["tipo"] = "int8"
        banco["schemas"][0]["tabelas"][0]["colunas"][0]["tipo"] = "int4"

        resultado = comparar_catalogos(modelo, banco)
        tipos = {item["categoria"] for item in resultado["divergencias"]}
        self.assertIn("TIPO_CAPACIDADE_DIVERGENTE", tipos)
        self.assertNotIn("TIPO_DIVERGENTE", tipos)

        modelo["tabelas"][0]["atributos"][0]["tipo"] = "varchar"
        resultado = comparar_catalogos(modelo, banco)
        tipos = {item["categoria"] for item in resultado["divergencias"]}
        self.assertIn("TIPO_DIVERGENTE", tipos)
        self.assertNotIn("TIPO_CAPACIDADE_DIVERGENTE", tipos)

    def test_escopo_em_elaboracao_nao_gera_divergencia_de_implantacao(self):
        modelo, banco = catalogos_minimos()
        modelo["tabelas"].append(
            {
                "schema": "em_elaboracao",
                "codigo": "tb_nova",
                "atributos": [],
            }
        )
        comparacao = comparar_catalogos(modelo, banco)
        self.assertNotIn("em_elaboracao", comparacao["schemas_comparados"])
        self.assertIn("em_elaboracao", comparacao["schemas_excluidos"])
        self.assertTrue(
            any(
                item["status"] == "EM_ELABORACAO"
                for item in comparacao["inventario_em_elaboracao"]
            )
        )
        self.assertFalse(
            any(item["schema"] == "em_elaboracao" for item in comparacao["divergencias"])
        )

    def test_owner_em_elaboracao_fica_fora_da_implantacao_e_preserva_impactos(self):
        modelo, banco = catalogos_minimos()
        consolidada = modelo["tabelas"][0]
        consolidada["id_objeto"] = "PD:consolidada"
        draft = {
            "id_objeto": "PD:draft",
            "object_id": "O:DRAFT",
            "schema": "dbmsx",
            "owner": {
                "id_objeto": "OWNER:DRAFT",
                "object_id": "OWNER:OBJECTID",
                "codigo": "em_elaboracao",
            },
            "owner_object_id": "OWNER:OBJECTID",
            "owner_codigo": "em_elaboracao",
            "codigo": "tb_rascunho",
            "nome": "Rascunho",
            "comentario": "",
            "atributos": [
                {
                    "codigo": "id_rascunho",
                    "object_id": "O:DRAFT:COLUMN",
                    "tipo": "integer",
                    "comentario": "",
                }
            ],
        }
        modelo["tabelas"].append(draft)
        banco["schemas"][0]["tabelas"].append({
            "nome": "tb_rascunho",
            "colunas": [],
            "constraints": [],
            "indices": [],
        })
        modelo["relacionamentos"] = [{
            "object_id": "O:FK",
            "id_tabela_pai": "PD:draft",
            "id_tabela_filha": "PD:consolidada",
            "constraint_fk": "fk01_item",
            "atributos": [],
        }]

        comparacao = comparar_catalogos(
            modelo,
            banco,
            owners_em_elaboracao=["EM ELABORAÇÃO"],
        )

        self.assertEqual(comparacao["schemas_comparados"], ["dbmsx"])
        self.assertEqual(
            [item["status"] for item in comparacao["inventario_em_elaboracao"]],
            ["EM_ELABORACAO", "EM_ELABORACAO"],
        )
        self.assertFalse(any(
            item.get("tabela") == "tb_rascunho"
            for item in comparacao["divergencias"]
        ))
        self.assertEqual(
            comparacao["referencias_em_elaboracao"][0]["object_id"],
            "O:FK",
        )

    def test_owner_em_elaboracao_sem_chave_de_implantacao_permanece_no_inventario(self):
        modelo, banco = catalogos_minimos()
        modelo["tabelas"].append({
            "object_id": "O:TABLE:STUDY",
            "owner_codigo": "em_elaboracao",
            "atributos": [],
        })

        comparacao = comparar_catalogos(modelo, banco)

        self.assertEqual(
            len(comparacao["inventario_em_elaboracao"]),
            1,
        )
        self.assertEqual(
            comparacao["inventario_em_elaboracao"][0]["object_id"],
            "O:TABLE:STUDY",
        )

    def test_owner_em_elaboracao_e_rastreado_na_comparacao_por_objectid(self):
        modelo, _ = catalogos_minimos()
        anterior = {
            **modelo["tabelas"][0],
            "owner_object_id": "OWNER:CONSOLIDADO",
            "owner_codigo": "dbmsx",
        }
        modelo["tabelas"][0]["owner_object_id"] = "OWNER:DRAFT"
        modelo["tabelas"][0]["owner_codigo"] = "em_elaboracao"

        resultado = comparar_baseline(
            modelo,
            {"tabelas": [anterior], "relacionamentos": []},
        )
        alteracao = next(
            item for item in resultado["alterados"] if item["tipo"] == "tabela"
        )

        self.assertEqual(alteracao["object_id"], "O:TABLE")
        self.assertEqual(
            alteracao["mudancas"]["owner_object_id"]["baseline"],
            "OWNER:CONSOLIDADO",
        )
        self.assertEqual(
            alteracao["mudancas"]["owner_object_id"]["atual"],
            "OWNER:DRAFT",
        )

    def test_governanca_validada_mas_metricas_separam_owner_em_elaboracao(self):
        modelo, _ = catalogos_minimos()
        modelo["tabelas"][0]["owner"] = {
            "object_id": "OWNER:CONSOLIDADO",
            "codigo": "dbmsx",
        }
        modelo["tabelas"].append({
            "schema": "dbmsx",
            "owner": {
                "object_id": "OWNER:DRAFT",
                "codigo": "em_elaboracao",
            },
            "owner_object_id": "OWNER:DRAFT",
            "owner_codigo": "em_elaboracao",
            "codigo": "tb_draft",
            "object_id": "O:DRAFT",
            "nome": "Estrutura de estudo",
            "comentario": "",
            "atributos": [{
                "codigo": "id_draft",
                "object_id": "O:DRAFT:COLUMN",
                "tipo": "integer",
                "comentario": "",
            }],
            "chave_primaria": {"situacao": "nao_declarada"},
        })
        caminho_padroes = Path(__file__).resolve().parents[1] / "padroes.json"
        with caminho_padroes.open(encoding="utf-8") as arquivo:
            padroes = json.load(arquivo)

        resultado = validar_governanca(
            modelo,
            None,
            padroes,
            {
                "tipos_por_prefixo": {
                    "id": ["integer"],
                    "(sem prefixo)": ["integer"],
                }
            },
            owners_em_elaboracao=["Em Elaboração"],
        )

        self.assertEqual(resultado["objetos_analisados"], 2)
        self.assertEqual(resultado["objetos_em_elaboracao_analisados"], 2)
        self.assertTrue(resultado["resultados_em_elaboracao"])
        self.assertTrue(all(
            item["em_elaboracao"]
            for item in resultado["resultados_em_elaboracao"]
        ))
        self.assertEqual(resultado["cobertura_datatype"]["avaliadas"], 1)
        self.assertEqual(
            resultado["cobertura_datatype_em_elaboracao"]["avaliadas"],
            1,
        )
        self.assertEqual(
            resultado["cobertura_auditoria"]["tabelas_consolidadas"],
            1,
        )
        self.assertEqual(
            resultado["cobertura_auditoria"]["tabelas_em_elaboracao_excluidas"],
            1,
        )
        ocorrencias_ad007 = [
            item for item in resultado["resultados"]
            if item["regra"] == "AD007"
        ]
        self.assertEqual(len(ocorrencias_ad007), 1)
        self.assertEqual(ocorrencias_ad007[0]["object_id"], "O:TABLE")
        self.assertFalse(ocorrencias_ad007[0]["em_elaboracao"])
        with tempfile.TemporaryDirectory() as diretorio:
            caminho = exportar_excel(resultado, modelo, diretorio)
            from openpyxl import load_workbook

            workbook = load_workbook(caminho, read_only=True, data_only=True)
            self.assertIn("Em elaboração", workbook.sheetnames)
            self.assertTrue(any(
                linha[2] == "AD007"
                for linha in workbook["Ocorrencias"].iter_rows(
                    min_row=2,
                    values_only=True,
                )
            ))
            workbook.close()

    def test_nao_duplica_indice_automatico_de_pk_e_ignora_metadado_ausente(self):
        modelo, banco = catalogos_minimos()
        modelo["tabelas"][0]["atributos"][0].pop("default")
        comparacao = comparar_catalogos(modelo, banco)
        categorias = [item["categoria"] for item in comparacao["divergencias"]]
        self.assertNotIn("INDICE_SOMENTE_NO_BANCO", categorias)
        self.assertNotIn("DEFAULT_DIVERGENTE", categorias)
        self.assertIn(
            "METADADO_NAO_COMPARADO",
            [item["categoria"] for item in comparacao["avisos"]],
        )

    def test_baseline_por_objectid_inclui_pk_sem_alterar_baseline(self):
        modelo, _ = catalogos_minimos()
        baseline = {
            "tabelas": [
                {
                    **modelo["tabelas"][0],
                    "codigo": "tb_item_antiga",
                    "chave_primaria": {
                        **modelo["tabelas"][0]["chave_primaria"],
                        "constraint_pk": "pk_antiga",
                    },
                }
            ],
            "relacionamentos": [],
        }
        antes = baseline["tabelas"][0]["codigo"]
        resultado = comparar_baseline(modelo, baseline)
        self.assertEqual(baseline["tabelas"][0]["codigo"], antes)
        self.assertTrue(
            any(item["tipo"] == "pk" for item in resultado["alterados"])
        )
        self.assertTrue(
            any(item["tipo"] == "tabela" for item in resultado["alterados"])
        )

    def test_relatorio_excel_tem_as_abas_contratadas(self):
        modelo, banco = catalogos_minimos()
        comparacao = comparar_catalogos(modelo, banco)
        relatorio = gerar_relatorio_comparacao(
            modelo,
            banco,
            comparacao,
            governanca={"resultados": []},
        )
        abas = {
            "Resumo",
            "Inventário",
            "Divergências",
            "Comentários",
            "Objetos novos",
            "Objetos alterados",
            "Objetos removidos",
            "Governança",
            "Em elaboração",
            "Dependências",
            "Sugestões",
            "Avisos",
        }
        with tempfile.TemporaryDirectory() as diretorio:
            caminho = exportar_comparacao(relatorio, diretorio)
            from openpyxl import load_workbook

            workbook = load_workbook(caminho, read_only=False)
            self.assertEqual(set(workbook.sheetnames), abas)
            self.assertIn("Tipo encontrado", [
                cell.value for cell in workbook["Governança"][1]
            ])
            self.assertIn("Schema ocorrência", [
                cell.value for cell in workbook["Em elaboração"][1]
            ])
            for sheet in workbook.worksheets:
                self.assertEqual(sheet.freeze_panes, "A2")
                self.assertIsNotNone(sheet.auto_filter.ref)
            workbook.close()
            self.assertTrue(Path(caminho).is_file())


if __name__ == "__main__":
    unittest.main()
