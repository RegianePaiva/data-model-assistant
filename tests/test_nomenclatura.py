import json
import unittest
from pathlib import Path

from componentes.governanca import validar_governanca
from componentes.nomenclatura import analisar_nomenclatura


ROOT = Path(__file__).resolve().parents[1]
GLOSSARIO = {
    "termos": {
        "EDUCACAO_PROFISSIONAL_E_TECNOLOGICA": {
            "tipo": "COMPOSTO",
            "abreviatura": "EPT",
            "situacao": "definida_na_planilha",
        },
        "ACESSO": {
            "tipo": "SIMPLES",
            "abreviatura": "ACSSO",
            "situacao": "definida_na_planilha",
            "rejeitadas": ["ACESS"],
        },
        "CURSO": {
            "tipo": "SIMPLES",
            "abreviatura": "CRSO",
            "situacao": "definida_na_planilha",
        },
        "MUNICIPAL": {
            "tipo": "SIMPLES",
            "abreviatura": None,
            "situacao": "revisar",
        },
    }
}


def _ocorrencias(nome, codigo):
    return analisar_nomenclatura(nome, codigo, 30, GLOSSARIO)[0]


class NomenclaturaTests(unittest.TestCase):
    def test_name_longo_e_code_com_sigla_oficial_sao_semanticamente_conformes(self):
        nome = "tb_educacao_profissional_e_tecnologica"
        codigo = "tb_ept"

        ocorrencias = _ocorrencias(nome, codigo)

        self.assertGreater(len(nome), 30)
        self.assertEqual(ocorrencias, [])
        self.assertEqual(nome, "tb_educacao_profissional_e_tecnologica")
        self.assertEqual(codigo, "tb_ept")

    def test_abreviacao_oficial_permitida_quando_name_cabe_no_limite(self):
        ocorrencias = _ocorrencias("tb_acesso", "tb_acsso")

        self.assertFalse(any(item["regra"] == "AD025" for item in ocorrencias))

    def test_sigla_oficial_e_termo_composto_sao_reconhecidos_em_ambas_direcoes(self):
        self.assertFalse(any(
            item["regra"] in {"AD024", "AD025", "AD026"}
            for item in _ocorrencias("tb_ept", "tb_educacao_profissional_e_tecnologica")
        ))

    def test_diferenca_semantica_entre_termos_conhecidos_emite_ad025(self):
        ad025 = [
            item for item in _ocorrencias("tb_acesso", "tb_curso")
            if item["regra"] == "AD025"
        ]

        self.assertEqual(len(ad025), 1)
        self.assertEqual(ad025[0]["gravidade"], "NOTIFICACAO")

    def test_termos_desconhecidos_requerem_analise_sem_ad025(self):
        ocorrencias = _ocorrencias("tb_xpto", "tb_xpto")

        self.assertFalse(any(item["regra"] == "AD025" for item in ocorrencias))
        analise = [item for item in ocorrencias if item["regra"] == "AD026"]
        self.assertEqual(len(analise), 1)
        self.assertEqual(analise[0]["gravidade"], "REQUER_ANALISE")

    def test_abreviacao_nao_oficial_no_code_requer_analise(self):
        ocorrencias = _ocorrencias("tb_acesso", "tb_acess")

        self.assertFalse(any(item["regra"] == "AD025" for item in ocorrencias))
        analise = [item for item in ocorrencias if item["regra"] == "AD026"]
        self.assertEqual(len(analise), 1)
        self.assertEqual(analise[0]["gravidade"], "REQUER_ANALISE")

    def test_sugestoes_usam_somente_abreviacoes_oficiais(self):
        nome = "tb_educacao_profissional_e_tecnologica_municipal"
        ocorrencias, sugestoes, _ = analisar_nomenclatura(
            nome,
            "tb_curso",
            30,
            GLOSSARIO,
        )

        self.assertTrue(any(item["regra"] == "AD025" for item in ocorrencias))
        self.assertIn("tb_ept_municipal", [item["codigo"] for item in sugestoes])
        self.assertTrue(all(
            troca["abreviatura"] == "ept"
            for item in sugestoes
            for troca in item["substituicoes"]
        ))

    def test_vocabulario_desconhecido_nao_gera_sugestoes(self):
        ocorrencias, sugestoes, _ = analisar_nomenclatura(
            "tb_termo_nao_cadastrado",
            "tb_termo_nao_cadastrado",
            30,
            GLOSSARIO,
        )

        self.assertTrue(any(
            item["regra"] == "AD026"
            and item["gravidade"] == "REQUER_ANALISE"
            for item in ocorrencias
        ))
        self.assertFalse(any(item["regra"] == "AD025" for item in ocorrencias))
        self.assertEqual(sugestoes, [])

    def test_name_abreviado_e_sinalizado_sem_duplicar_ad025(self):
        ocorrencias = _ocorrencias("tb_acsso", "tb_acsso")

        self.assertTrue(any(item["regra"] == "AD024" for item in ocorrencias))
        self.assertFalse(any(item["regra"] == "AD025" for item in ocorrencias))

    def test_prefixos_ad003_ad004_validam_name_e_code_sem_ad025_duplicado(self):
        padroes = json.loads((ROOT / "padroes.json").read_text(encoding="utf-8"))
        catalogo = {
            "tabelas": [
                {
                    "nome": "th_acesso",
                    "codigo": "tb_acesso",
                    "object_id": "TABLE1",
                    "comentario": "Acesso",
                    "atributos": [{
                        "nome": "id_acesso",
                        "codigo": "nm_acesso",
                        "object_id": "COLUMN1",
                        "tipo": "integer",
                        "comentario": "Identificador",
                    }],
                    "chave_primaria": {"situacao": "nao_declarada"},
                },
                {
                    "nome": "acesso",
                    "codigo": "acesso",
                    "object_id": "TABLE2",
                    "comentario": "Acesso",
                    "atributos": [{
                        "nome": "acesso",
                        "codigo": "acesso",
                        "object_id": "COLUMN2",
                        "tipo": "integer",
                        "comentario": "Acesso",
                    }],
                    "chave_primaria": {"situacao": "nao_declarada"},
                },
            ]
        }

        relatorio = validar_governanca(
            catalogo,
            None,
            padroes,
            {},
            GLOSSARIO,
        )
        resultados = relatorio["resultados"]

        self.assertEqual(
            sum(item["regra"] == "AD003" for item in resultados),
            2,
        )
        self.assertEqual(
            sum(item["regra"] == "AD004" for item in resultados),
            2,
        )
        self.assertFalse(any(item["regra"] == "AD025" for item in resultados))
        self.assertEqual(catalogo["tabelas"][0]["nome"], "th_acesso")
        self.assertEqual(catalogo["tabelas"][0]["codigo"], "tb_acesso")

    def test_ad001_ad002_continuam_responsaveis_pelo_limite_do_code(self):
        padroes = json.loads((ROOT / "padroes.json").read_text(encoding="utf-8"))
        nome_tabela = "tb_educacao_profissional_e_tecnologica"
        nome_coluna = "id_educacao_profissional_e_tecnologica"
        catalogo = {
            "tabelas": [{
                "nome": nome_tabela,
                "codigo": nome_tabela,
                "object_id": "TABLE1",
                "comentario": "Educação profissional e tecnológica",
                "atributos": [{
                    "nome": nome_coluna,
                    "codigo": nome_coluna,
                    "object_id": "COLUMN1",
                    "tipo": "integer",
                    "comentario": "Identificador",
                }],
                "chave_primaria": {"situacao": "nao_declarada"},
            }]
        }

        relatorio = validar_governanca(
            catalogo,
            None,
            padroes,
            {},
            GLOSSARIO,
        )
        resultados = relatorio["resultados"]

        self.assertTrue(any(item["regra"] == "AD001" for item in resultados))
        self.assertTrue(any(item["regra"] == "AD002" for item in resultados))
        self.assertFalse(any(item["regra"] == "AD025" for item in resultados))
        self.assertFalse(any(
            item["regra"] in {"AD003", "AD004"}
            for item in resultados
        ))


if __name__ == "__main__":
    unittest.main()
