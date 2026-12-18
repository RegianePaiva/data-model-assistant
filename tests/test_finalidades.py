import csv
import json
import tempfile
import unittest
from pathlib import Path

from componentes.comparacao_estrutural import (
    carregar_classificacoes_schemas, comparar_catalogos_detalhados, exportar_comparacao_estrutural,
)
from componentes.perfis import estrategia
from test_comparacao_estrutural import catalogos


class Finalidades(unittest.TestCase):
    def setUp(self):
        self.m, self.b = catalogos()
        self.t = self.m["tabelas"][0]
        self.pg = self.b["schemas"][0]["tabelas"][0]
        self.regra = {"perfil": "NEGOCIO"}
        self.cfg = {"classificacoes": {"dbmsx": "negocio"}, "padrao": "nao_classificado",
                    "tabelas": {"dbmsx.tb_item": self.regra}}

    def resultado(self):
        return comparar_catalogos_detalhados("piloto", None, self.m, self.b,
                                            classificacoes_schemas=self.cfg)

    def linhas(self, modo="elaboracao_postgresql"):
        return [i for i in self.resultado()["diferencas"] if i["modalidade"] == modo]

    def origem(self):
        self.regra.update(perfil="REPLICACAO", origem="externo.tb", campos={"id": "id_item"})
        self.b["schemas"].append({"nome": "externo", "tabelas": [{
            "nome": "tb", "colunas": [{"nome": "id", "tipo": "serial"},
                                       {"nome": "extra", "tipo": "date"}],
            "constraints": [{"tipo": "PRIMARY KEY", "colunas": ["id"]}]}]})
        self.pg["colunas"][0]["default"] = None
        self.t["atributos"][0].update(tipo="integer", identity=False)

    def test_parcial_sem_herdar_geracao_ou_documentacao(self):
        self.origem()
        self.assertFalse(self.linhas("origem_replica"))
        self.assertFalse(self.linhas("governanca_geracao"))
        self.assertTrue(any(i["propriedade"] == "comentario" and i["perfil"] == "REPLICACAO"
                            for i in self.linhas()))
        self.pg["colunas"][0]["identity"] = "d"
        self.assertEqual(len(self.linhas("governanca_geracao")), 1)

    def test_cobertura_e_tecnicos(self):
        self.regra.update(perfil="REPLICACAO", tecnicos={"ts_sync": "timestamp"})
        linhas = self.linhas("origem_replica")
        self.assertEqual({i["propriedade"] for i in linhas}, {"cobertura", "existencia"})
        self.assertEqual(linhas[0]["classificacao"], "NAO_AVALIADA")

    def test_dimensoes_e_tipos(self):
        self.origem()
        for a, b, props in [("numeric(7,3)", "numeric(6,2)", {"precisao", "escala"}),
                            ("varchar(40)", "varchar(20)", {"comprimento"}),
                            ("bigserial", "integer", {"tipo"})]:
            self.b["schemas"][1]["tabelas"][0]["colunas"][0]["tipo"] = a
            self.pg["colunas"][0]["tipo"] = b
            self.assertEqual({i["propriedade"] for i in self.linhas("origem_replica")}, props)

    def test_auditoria_e_excecoes(self):
        self.regra.update(perfil="AUDITORIA", copiados=["id_item"])
        self.assertEqual(len(self.linhas("governanca_geracao")), 1)
        for k in ("ids_tecnicos", "permitir_geracao"):
            self.regra[k] = ["id_item"]
            self.assertFalse(self.linhas("governanca_geracao"))
            del self.regra[k]

    def test_fk_e_estrategias(self):
        self.pg["constraints"].append({"tipo": "FOREIGN KEY", "colunas": ["id_item"]})
        self.assertIn("estrangeira", self.linhas("governanca_geracao")[0]["motivo"])
        for tipo in ("serial", "smallserial", "BIGSERIAL"):
            self.assertEqual(estrategia({"tipo": tipo}), "sequence")
        self.assertEqual(estrategia({"default": "pg_catalog.nextval ('s')"}), "sequence")
        self.assertEqual(estrategia({"identity": True}), "identity")

    def test_sem_duplicar_default_de_sequence(self):
        self.t["atributos"][0].update(tipo="integer", identity=False)
        linhas = [i for i in self.linhas() if i["objeto"] == "id_item"
                  and i["classificacao"] == "DIVERGENCIA_ESTRUTURAL"]
        self.assertEqual([i["propriedade"] for i in linhas], ["geracao"])
        self.assertIn("nextval", linhas[0]["default_postgresql"])

    def test_excecao_de_escopo(self):
        self.regra.update(perfil="EM_ELABORACAO")
        self.assertFalse(self.linhas())
        self.assertEqual(len(self.resultado()["inventario_em_elaboracao"]), 1)

    def test_perfil_por_schema_e_tabela(self):
        with tempfile.TemporaryDirectory() as p:
            f = Path(p) / "config.json"
            self.cfg["classificacoes"]["dbmsx"] = "sincronizacao"
            f.write_text(json.dumps(self.cfg), encoding="utf-8")
            self.cfg = carregar_classificacoes_schemas(f)
            self.assertFalse(self.linhas("origem_replica"))
            self.cfg["tabelas"].clear()
            self.assertEqual(self.linhas("origem_replica")[0]["perfil"], "REPLICACAO")

    def test_matricula_quatro_checks_contra_tres(self):
        self.t["schema"] = self.b["schemas"][0]["nome"] = "dbmsmatricula"
        self.t["codigo"] = self.pg["nome"] = "tb_matricula"
        checks = [
            ("ck01_contrato_aprendizagem",
             "(fl_contrato_aprendizagem = true AND cd_cnpj_contrato_aprendizagem IS NOT NULL "
             "AND cd_cnpj_contrato_aprendizagem ~ '^[0-9]{14}$' AND nullif(btrim(nm_razao_social), '') IS NOT NULL) "
             "OR (fl_contrato_aprendizagem = false AND cd_cnpj_contrato_aprendizagem IS NULL AND nm_razao_social IS NULL)"),
            ("ck02_modalidade_concorrencia",
             "(fl_modalidade_concorrencia = true AND id_modalidade_concorrencia IS NOT NULL) OR "
             "(fl_modalidade_concorrencia = false AND id_modalidade_concorrencia IS NULL)"),
            ("ck04_matricula_origem", "id_matricula_origem IS NULL OR id_matricula_origem <> id_matricula"),
            ("ck03_condicao_migratoria", "fl_condicao_migratoria = TRUE OR id_condicao_migratoria IS NULL"),
        ]
        for nome, expr in checks:
            self.t["atributos"][0]["checks"].append({"nome": nome, "definicao": expr})
        for nome, expr in checks[:3]:
            expr = expr.replace("btrim(nm_razao_social)", "btrim(nm_razao_social::text)")
            expr = expr.replace(" ~ ", "::text ~ ").replace("{14}$'", "{14}$'::text")
            self.pg["constraints"].append({"tipo": "CHECK", "nome": nome, "definicao": f"CHECK (({expr}))"})
        linhas = [i for i in self.linhas() if i["tipo_objeto"] == "CHECK"]
        self.assertEqual([i["objeto"] for i in linhas], ["ck03_condicao_migratoria"])
        self.assertIn(checks[-1][1], linhas[0]["valor_em_elaboracao"])
        self.assertEqual(linhas[0]["estado_postgresql"], "AUSENTE")

    def test_motivos_e_csv(self):
        self.t["comentario"] = "Item\n"
        self.t["atributos"][0]["comentario"] = "  Identificador"
        self.t["atributos"][1]["comentario"] = ""
        r = self.resultado()
        motivos = [i["motivo"] for i in r["diferencas"]]
        for trecho in ("Quebras", "Espaços", "Comentário ausente"):
            self.assertTrue(any(trecho in m for m in motivos))
        with tempfile.TemporaryDirectory() as p:
            _, arq = exportar_comparacao_estrutural(r, Path(p))
            with arq.open(encoding="utf-8-sig", newline="") as f:
                self.assertEqual([x["motivo"] for x in csv.DictReader(f)], motivos)
        self.assertTrue(all(motivos))

