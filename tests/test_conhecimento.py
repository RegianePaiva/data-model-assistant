import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook

import gerenciar_modelos as gerente
from componentes.conhecimento import diagnosticar, produzir, revisar


CFG = {"classificacoes": {}, "padrao": "nao_classificado"}


def modelo():
    return {"arquivo_origem": "teste.pdm", "tabelas": [{
        "object_id": "abc", "codigo": "tb_tipo", "schema": "s",
        "comentario": "Tipos de evento.\nDomínio:\n1 - Entrada\n2 - Saída\n\nFonte: equipe",
        "atributos": [{"codigo": "id_tipo"}, {"codigo": "nm_tipo"}, {"codigo": "fl_ativo"}],
        "chave_primaria": {"atributos": ["id_tipo"]},
    }], "relacionamentos": [{
        "schema_pai": "s", "tabela_pai": "tb_tipo", "schema_filha": "outro",
        "tabela_filha": "tb_evento", "atributos": [{"atributo_filha": "id_tipo"}],
    }]}


class ConhecimentoTests(unittest.TestCase):
    def setUp(self):
        self.m = modelo()
        self.t = self.m["tabelas"][0]
        self.uid = "servico:abc"
        self.dados = diagnosticar({"servico": self.m}, CFG, None)

    def test_dominio_com_valores_e_consumidora(self):
        r = self.dados[self.uid]
        self.assertEqual(r["classificacao"], "DOMINIO")
        self.assertEqual(r["descritiva"], "nm_tipo")
        self.assertEqual(r["ativo"], "fl_ativo")
        self.assertEqual(r["consumidoras"], ["outro.tb_evento"])
        self.assertEqual(r["valores_documentados"][0]["texto"], "1 - Entrada\n2 - Saída")

    def test_nome_so_nao_classifica(self):
        self.t.update(atributos=[], comentario="", chave_primaria={})
        self.m["relacionamentos"] = []
        r = diagnosticar({"servico": self.m}, CFG, None)[self.uid]
        self.assertEqual(r["classificacao"], "NAO_CLASSIFICADA")

    def test_replica_e_elaboracao_independentes(self):
        replica = deepcopy(self.m)
        t = replica["tabelas"][0]
        t.update(schema="rascunho")
        t["atributos"].append({"codigo": "ts_sincronizacao"})
        r = diagnosticar({"origem": self.m, "dest": replica}, CFG, ["rascunho"])["dest:abc"]
        self.assertTrue(r["em_elaboracao"])
        self.assertEqual(r["classificacao"], "DOMINIO")
        self.assertEqual(r["replicacao"], "CANDIDATA")
        self.assertEqual(r["origem_possivel"], "s.tb_tipo")
        sem_par = diagnosticar({"outra": self.m, "origem": self.m, "dest": replica}, CFG, ["rascunho"])
        self.assertIsNone(sem_par["dest:abc"]["origem_possivel"])

    def test_chave_composta_e_associacao(self):
        self.t.update(codigo="tb_relacao", comentario="Associa itens.", chave_primaria={"atributos": ["a", "b"]})
        self.m["relacionamentos"] = [dict(schema_pai="s", tabela_pai=v, schema_filha="s",
            tabela_filha="tb_relacao", atributos=[{"atributo_filha": v}]) for v in ("a", "b")]
        self.assertEqual(diagnosticar({"servico": self.m}, CFG, None)[self.uid]["classificacao"], "ASSOCIATIVA")

    def test_revisao_persistente_alteracao_ausencia_retorno(self):
        decisoes = {}
        cat, linhas = revisar(self.dados, {}, decisoes)
        self.assertEqual(linhas[0]["estado"], "NOVA")
        cat, linhas = revisar(self.dados, cat, decisoes)
        self.assertEqual(linhas[0]["estado"], "PENDENTE")
        decisoes[self.uid].update(confirmada=True, ajustes={"classificacao": "TECNICA", "hus": ["HU01"]})
        cat, linhas = revisar(self.dados, cat, decisoes)
        self.assertEqual(linhas[0]["classificacao"], "TECNICA")
        cat, linhas = revisar(self.dados, cat, decisoes)
        self.assertFalse(linhas)
        self.assertEqual(len(revisar(self.dados, cat, decisoes, True)[1]), 1)
        self.t["codigo"] = "tb_renomeada"
        novos = diagnosticar({"servico": self.m}, CFG, None)
        cat, linhas = revisar(novos, cat, decisoes)
        self.assertEqual(linhas[0]["estado"], "ALTERADA")
        self.assertEqual(linhas[0]["classificacao"], "TECNICA")
        self.assertEqual(linhas[0]["hus"], ["HU01"])
        cat, linhas = revisar({}, cat, decisoes)
        self.assertEqual(linhas[0]["estado"], "AUSENTE")
        self.assertEqual(revisar(novos, cat, decisoes)[1][0]["estado"], "ALTERADA")

    def test_duplicidade_e_decisao_invalida(self):
        self.m["tabelas"].append(self.t)
        with self.assertRaises(ValueError):
            diagnosticar({"servico": self.m}, CFG, None)
        with self.assertRaises(ValueError):
            revisar(self.dados, {}, {self.uid: {"ajustes": {"classificacao": "OUTRA"}}})

    def test_excel_e_json_sem_banco_nem_painel(self):
        with tempfile.TemporaryDirectory() as p, patch.object(gerente.postgresql, "extrair_catalogo") as banco, \
                patch.object(gerente, "publicar_painel") as painel:
            raiz = Path(p)
            self.t["comentario"] = "=1+1"
            def gerar():
                return produzir({"servico": self.m}, CFG, None, raiz, raiz, gerente.salvar_json_atomico)[0]
            arq = gerar()
            wb = load_workbook(arq.with_suffix(".xlsx"))
            self.assertEqual(wb["Domínios"].max_row, 5)
            self.assertFalse(any(c.data_type == "f" for ws in wb for linha in ws for c in linha))
            wb.close()
            cfg = raiz / "decisoes_conhecimento.json"
            d = json.loads(cfg.read_text(encoding="utf-8"))
            d["decisoes"][self.uid].update(confirmada=True, ajustes={"classificacao": "DOMINIO"})
            cfg.write_text(json.dumps(d), encoding="utf-8")
            self.assertFalse(json.loads(gerar().read_text(encoding="utf-8"))["tabelas"])
            self.assertIn(self.uid, json.loads((raiz/"catalogo_conhecimento.json").read_text(encoding="utf-8"))["tabelas"])
            banco.assert_not_called()
            painel.assert_not_called()

