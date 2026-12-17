import copy
import json
import tempfile
import unittest
from pathlib import Path

from componentes.comparacao_estrutural import (
    carregar_classificacoes_schemas,
    comparar_catalogos_detalhados,
    exportar_comparacao_estrutural,
)


CLASSIFICACOES = {
    "padrao": "nao_classificado",
    "classificacoes": {
        "dbmsx": "negocio",
        "dbmsaudit_*": "auditoria",
        "em_elaboracao": "em_elaboracao",
    },
}


def catalogos():
    modelo = {
        "arquivo_origem": "modelo_v1_BASELINE.pdm",
        "schemas": ["dbmsx"],
        "tabelas": [
            {
                "schema": "dbmsx",
                "codigo": "tb_item",
                "object_id": "TABLE:1",
                "owner": {"codigo": "dbmsx", "object_id": "OWNER:1"},
                "owner_object_id": "OWNER:1",
                "comentario": "Item",
                "atributos": [
                    {
                        "codigo": "id_item",
                        "object_id": "COLUMN:1",
                        "tipo": "serial",
                        "comprimento": None,
                        "precisao": None,
                        "escala": None,
                        "obrigatorio": True,
                        "default": None,
                        "identity": None,
                        "comentario": "Identificador",
                        "checks": [],
                    },
                    {
                        "codigo": "nm_item",
                        "object_id": "COLUMN:2",
                        "tipo": "character varying",
                        "comprimento": 50,
                        "precisao": None,
                        "escala": None,
                        "obrigatorio": False,
                        "default": None,
                        "identity": False,
                        "comentario": "Nome",
                        "checks": [],
                    },
                ],
                "chave_primaria": {
                    "situacao": "identificada",
                    "constraint_pk": "pk_item",
                    "atributos": ["id_item"],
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
        "versao": "17.0",
        "somente_leitura": True,
        "schemas": [
            {
                "nome": "dbmsx",
                "tabelas": [
                    {
                        "nome": "tb_item",
                        "comentario": "Item",
                        "colunas": [
                            {
                                "nome": "id_item",
                                "tipo": "integer",
                                "comprimento": None,
                                "precisao": None,
                                "escala": None,
                                "obrigatorio": True,
                                "default": "nextval('dbmsx.tb_item_id_item_seq'::regclass)",
                                "identity": "",
                                "comentario": "Identificador",
                            },
                            {
                                "nome": "nm_item",
                                "tipo": "varchar(50)",
                                "comprimento": 50,
                                "precisao": None,
                                "escala": None,
                                "obrigatorio": True,
                                "default": None,
                                "identity": "",
                                "comentario": "Nome divergente",
                            },
                        ],
                        "constraints": [
                            {
                                "nome": "pk_item",
                                "tipo": "PRIMARY KEY",
                                "colunas": ["id_item"],
                            }
                        ],
                        "indices": [],
                    }
                ],
            }
        ],
    }
    return modelo, banco


def comparar(baseline, elaboracao, banco):
    return comparar_catalogos_detalhados(
        "microsservico_teste",
        baseline,
        elaboracao,
        banco,
        owners_em_elaboracao=["em_elaboracao"],
        classificacoes_schemas=CLASSIFICACOES,
    )


class ComparacaoEstruturalTests(unittest.TestCase):
    def test_normaliza_tipo_equivalente_e_preserva_diferenca_de_geracao(self):
        baseline, banco = catalogos()
        relatorio = comparar(baseline, baseline, banco)

        tipos_id = [
            item for item in relatorio["diferencas"]
            if item["objeto"] == "id_item" and item["propriedade"] == "tipo"
        ]
        self.assertEqual(tipos_id, [])
        self.assertEqual(
            relatorio["modalidades"]["baseline_postgresql"]["status"],
            "APLICAVEL",
        )

        banco["schemas"][0]["tabelas"][0]["colunas"][0]["identity"] = "a"
        banco["schemas"][0]["tabelas"][0]["colunas"][0]["default"] = None
        relatorio = comparar(baseline, baseline, banco)
        geracao = [
            item for item in relatorio["diferencas"]
            if item["objeto"] == "id_item"
            and item["propriedade"] == "geracao"
            and item["modalidade"] == "baseline_postgresql"
        ]
        self.assertEqual(len(geracao), 1)
        self.assertEqual(geracao[0]["classificacao"], "DIVERGENCIA_ESTRUTURAL")

    def test_distingue_diferenca_documental_de_diferenca_estrutural(self):
        baseline, banco = catalogos()
        relatorio = comparar(baseline, baseline, banco)
        comentarios = [
            item for item in relatorio["diferencas"]
            if item["propriedade"] == "comentario"
            and item["modalidade"] == "baseline_postgresql"
        ]
        self.assertEqual(len(comentarios), 1)
        self.assertEqual(comentarios[0]["coluna"], "nm_item")
        self.assertEqual(comentarios[0]["classificacao"], "DIFERENCA_DOCUMENTACAO")

        banco["schemas"][0]["tabelas"][0]["colunas"][1]["tipo"] = "integer"
        relatorio = comparar(baseline, baseline, banco)
        tipos = [
            item for item in relatorio["diferencas"]
            if item["objeto"] == "nm_item"
            and item["propriedade"] == "tipo"
            and item["modalidade"] == "baseline_postgresql"
        ]
        self.assertEqual(tipos[0]["classificacao"], "DIVERGENCIA_ESTRUTURAL")

    def test_comentarios_preservam_originais_e_separam_formatacao_de_conteudo(self):
        baseline, banco = catalogos()
        original_pdm = "  Domínio:\tAtivo\nInativo  "
        baseline["tabelas"][0]["comentario"] = original_pdm
        banco["schemas"][0]["tabelas"][0]["comentario"] = "Domínio: Ativo Inativo"

        relatorio = comparar(baseline, baseline, banco)
        tabela = next(
            item for item in relatorio["diferencas"]
            if item["tipo_objeto"] == "TABELA"
            and item["propriedade"] == "comentario"
            and item["modalidade"] == "baseline_postgresql"
        )
        self.assertEqual(tabela["classificacao"], "DIFERENCA_FORMATACAO")
        self.assertEqual(tabela["valor_baseline"], original_pdm)
        self.assertEqual(
            tabela["valor_postgresql"],
            "Domínio: Ativo Inativo",
        )

        banco["schemas"][0]["tabelas"][0]["comentario"] = "Domínio: Ativo/Inativo"
        relatorio = comparar(baseline, baseline, banco)
        tabela = next(
            item for item in relatorio["diferencas"]
            if item["tipo_objeto"] == "TABELA"
            and item["propriedade"] == "comentario"
            and item["modalidade"] == "baseline_postgresql"
        )
        self.assertEqual(tabela["classificacao"], "DIFERENCA_DOCUMENTACAO")

    def test_normaliza_numeric_decimal_e_variedades_de_escala(self):
        casos = (
            ("NUMERIC(5,2)", 5, 2, 5, 2),
            ("DECIMAL(5)", 5, None, 5, 0),
            ("NUMERIC", None, None, None, None),
            ("NUMERIC", 5, 0, 5, 0),
        )
        for data_type, comprimento, precision_pdm, precision_pg, scale_pg in casos:
            with self.subTest(data_type=data_type, comprimento=comprimento):
                baseline, banco = catalogos()
                coluna_pdm = baseline["tabelas"][0]["atributos"][1]
                coluna_pdm.update(
                    {
                        "tipo": data_type,
                        "comprimento": comprimento,
                        "precisao": precision_pdm,
                        "escala": None,
                    }
                )
                coluna_pg = banco["schemas"][0]["tabelas"][0]["colunas"][1]
                coluna_pg.update(
                    {
                        "tipo": "numeric",
                        "comprimento": None,
                        "precisao": precision_pg,
                        "escala": scale_pg,
                    }
                )

                relatorio = comparar(baseline, baseline, banco)
                dimensoes = [
                    item for item in relatorio["diferencas"]
                    if item["objeto"] == "nm_item"
                    and item["propriedade"] in {"precisao", "escala"}
                    and item["modalidade"] == "baseline_postgresql"
                ]
                self.assertEqual(dimensoes, [])

    def test_dimensoes_numeric_inconsistentes_ficam_nao_avaliadas(self):
        baseline, banco = catalogos()
        baseline["tabelas"][0]["atributos"][1].update(
            {
                "tipo": "NUMERIC(5,2)",
                "comprimento": 6,
                "precisao": 2,
            }
        )
        banco["schemas"][0]["tabelas"][0]["colunas"][1].update(
            {"tipo": "numeric", "precisao": 5, "escala": 2}
        )

        relatorio = comparar(baseline, baseline, banco)
        dimensoes = [
            item for item in relatorio["diferencas"]
            if item["objeto"] == "nm_item"
            and item["propriedade"] in {"precisao", "escala"}
            and item["modalidade"] == "baseline_postgresql"
        ]
        self.assertEqual({item["classificacao"] for item in dimensoes}, {"NAO_AVALIADA"})

    def test_nao_aplicavel_e_diferenciado_de_nao_avaliado(self):
        baseline, banco = catalogos()
        relatorio = comparar(baseline, baseline, banco)

        modo = next(
            item for item in relatorio["diferencas"]
            if item["objeto"] == "nm_item"
            and item["propriedade"] == "modo_geracao"
            and item["modalidade"] == "baseline_postgresql"
        )
        self.assertEqual(modo["classificacao"], "NAO_APLICAVEL")
        self.assertEqual(modo["estado_baseline"], "NAO_APLICAVEL")
        self.assertEqual(modo["estado_postgresql"], "NAO_APLICAVEL")

        metodos = next(
            item for item in relatorio["diferencas"]
            if item["tipo_objeto"] == "INDEX"
            and item["propriedade"] == "metodos"
            and item["modalidade"] == "baseline_postgresql"
        )
        self.assertEqual(metodos["classificacao"], "NAO_APLICAVEL")

        baseline["tabelas"][0]["atributos"][1]["identity"] = True
        elaboracao = copy.deepcopy(baseline)
        relatorio = comparar(baseline, elaboracao, banco)
        modo_identity = next(
            item for item in relatorio["diferencas"]
            if item["objeto"] == "nm_item"
            and item["propriedade"] == "modo_geracao"
            and item["modalidade"] == "baseline_elaboracao"
        )
        self.assertEqual(modo_identity["classificacao"], "NAO_AVALIADA")

    def test_metodo_de_indice_sem_metadado_permanece_nao_avaliado(self):
        baseline, banco = catalogos()
        baseline["tabelas"][0]["indices"] = [
            {
                "colunas": ["nm_item"],
                "unico": False,
                "definicao_disponivel": True,
            }
        ]
        banco["schemas"][0]["tabelas"][0]["indices"] = [
            {
                "colunas": [
                    {"nome": "nm_item", "expressao": "nm_item", "chave": True}
                ],
                "unico": False,
                "metodo": "btree",
                "criado_por_constraint": False,
            }
        ]

        relatorio = comparar(baseline, baseline, banco)
        metodo = next(
            item for item in relatorio["diferencas"]
            if item["tipo_objeto"] == "INDEX"
            and item["propriedade"] == "metodos"
            and item["modalidade"] == "baseline_postgresql"
        )
        self.assertEqual(metodo["classificacao"], "NAO_AVALIADA")

    def test_normaliza_caixa_de_default_booleano_sem_alterar_defaults_textuais(self):
        baseline, banco = catalogos()
        baseline["tabelas"][0]["atributos"][1]["tipo"] = "boolean"
        baseline["tabelas"][0]["atributos"][1]["default"] = "TRUE"
        banco["schemas"][0]["tabelas"][0]["colunas"][1]["tipo"] = "boolean"
        banco["schemas"][0]["tabelas"][0]["colunas"][1]["default"] = "true"

        relatorio = comparar(baseline, baseline, banco)
        defaults = [
            item for item in relatorio["diferencas"]
            if item["objeto"] == "nm_item"
            and item["propriedade"] == "default"
            and item["modalidade"] == "baseline_postgresql"
        ]
        self.assertEqual(defaults, [])

        baseline["tabelas"][0]["atributos"][1]["tipo"] = "varchar"
        banco["schemas"][0]["tabelas"][0]["colunas"][1]["tipo"] = "varchar(50)"
        relatorio = comparar(baseline, baseline, banco)
        defaults = [
            item for item in relatorio["diferencas"]
            if item["objeto"] == "nm_item"
            and item["propriedade"] == "default"
            and item["modalidade"] == "baseline_postgresql"
        ]
        self.assertEqual(len(defaults), 1)

    def test_owner_em_elaboracao_permanece_no_inventario_fora_das_diferencas_de_implantacao(self):
        baseline, banco = catalogos()
        elaboracao = copy.deepcopy(baseline)
        draft = copy.deepcopy(elaboracao["tabelas"][0])
        draft["schema"] = "em_elaboracao"
        draft["owner"] = {
            "codigo": "em_elaboracao",
            "object_id": "OWNER:DRAFT",
        }
        draft["owner_object_id"] = "OWNER:DRAFT"
        draft["codigo"] = "tb_rascunho"
        draft["object_id"] = "TABLE:DRAFT"
        elaboracao["tabelas"].append(draft)

        relatorio = comparar(baseline, elaboracao, banco)
        self.assertEqual(len(relatorio["inventario_em_elaboracao"]), 1)
        self.assertEqual(
            relatorio["inventario_em_elaboracao"][0]["colunas"][0]["coluna"],
            "id_item",
        )
        self.assertFalse(any(
            item["tabela"] == "tb_rascunho"
            and item["modalidade"] != "baseline_elaboracao"
            for item in relatorio["diferencas"]
        ))
        self.assertTrue(any(
            item["tabela"] == "tb_rascunho"
            and item["modalidade"] == "baseline_elaboracao"
            for item in relatorio["diferencas"]
        ))

    def test_modalidades_sem_modelo_em_elaboracao_sao_nao_aplicaveis(self):
        baseline, banco = catalogos()
        relatorio = comparar(baseline, None, banco)

        self.assertEqual(
            relatorio["modalidades"]["elaboracao_postgresql"]["status"],
            "NAO_APLICA",
        )
        self.assertEqual(
            relatorio["modalidades"]["baseline_elaboracao"]["status"],
            "NAO_APLICA",
        )

    def test_propriedade_nao_extraida_e_nao_avaliada(self):
        baseline, banco = catalogos()
        baseline["tabelas"][0]["atributos"][1]["tipo"] = None
        relatorio = comparar(baseline, baseline, banco)
        nao_avaliada = [
            item for item in relatorio["diferencas"]
            if item["objeto"] == "nm_item"
            and item["propriedade"] == "tipo"
            and item["modalidade"] == "baseline_postgresql"
        ]

        self.assertEqual(len(nao_avaliada), 1)
        self.assertEqual(nao_avaliada[0]["classificacao"], "NAO_AVALIADA")
        self.assertEqual(nao_avaliada[0]["estado_baseline"], "NAO_AVALIADO")

    def test_identidade_fisica_respeita_schema(self):
        baseline, banco = catalogos()
        banco["schemas"][0]["nome"] = "dbmsy"
        relatorio = comparar(baseline, baseline, banco)
        presencas = [
            item for item in relatorio["diferencas"]
            if item["propriedade"] == "existencia"
            and item["tipo_objeto"] == "TABELA"
            and item["modalidade"] == "baseline_postgresql"
        ]
        self.assertEqual(len(presencas), 1)
        self.assertEqual(presencas[0]["schema"], "dbmsx")
        self.assertIn(
            {
                "schema": "dbmsy",
                "categoria": "nao_classificado",
                "escopo": "FORA_DO_MODELO",
            },
            relatorio["schemas"],
        )

    def test_classifica_schema_e_exporta_json_csv(self):
        baseline, banco = catalogos()
        relatorio = comparar(baseline, baseline, banco)
        self.assertEqual(
            next(
                item["categoria"]
                for item in relatorio["schemas"]
                if item["schema"] == "dbmsx"
            ),
            "negocio",
        )

        with tempfile.TemporaryDirectory() as diretorio:
            caminho_json, caminho_csv = exportar_comparacao_estrutural(
                relatorio,
                Path(diretorio),
            )
            json_lido = json.loads(caminho_json.read_text(encoding="utf-8"))
            self.assertEqual(json_lido["microsservico"], "microsservico_teste")
            self.assertTrue(caminho_csv.is_file())
            self.assertIn("classificacao", caminho_csv.read_text(encoding="utf-8-sig"))

    def test_configuracao_rejeita_categoria_invalida(self):
        with tempfile.TemporaryDirectory() as diretorio:
            caminho = Path(diretorio) / "schemas.json"
            caminho.write_text(
                json.dumps({
                    "padrao": "negocio",
                    "classificacoes": {"dbmsx": "desconhecida"},
                }),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "Categoria de schema inválida"):
                carregar_classificacoes_schemas(caminho)


if __name__ == "__main__":
    unittest.main()
