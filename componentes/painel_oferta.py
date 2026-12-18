"""Prepara a comparação de Oferta para consulta local, sem acessar o banco."""
import json
from html import escape
from datetime import datetime
from collections import Counter
from pathlib import Path


INDICADORES = {
    "DIVERGENCIA_ESTRUTURAL": "quantidade_divergencias_estruturais",
    "DIFERENCA_DOCUMENTACAO": "quantidade_diferencas_documentais",
    "DIFERENCA_FORMATACAO": "quantidade_diferencas_formatacao",
    "NAO_AVALIADA": "quantidade_nao_avaliadas",
    "NAO_APLICAVEL": "quantidade_nao_aplicaveis",
}
MODALIDADES = {"baseline_postgresql", "elaboracao_postgresql", "baseline_elaboracao"}
OPCIONAIS = {"origem_replica", "governanca_geracao"}


def usa_painel(nome):
    arquivo = Path(__file__).resolve().parent.parent / "paineis.json"
    return json.loads(arquivo.read_text(encoding="utf-8-sig")).get(nome) == "painel-oferta.html"


def dados_painel(arquivo: Path) -> dict:
    dados = json.loads(arquivo.read_text(encoding="utf-8-sig"))
    if not dados.get("microsservico"):
        raise ValueError("Relatório sem identificação do modelo.")
    datetime.fromisoformat(dados["gerado_em"])
    if dados.get("identificacao", {}).get("situacao_leitura") == "FALHA":
        raise ValueError("Falha de leitura do inventário.")
    if not MODALIDADES <= set(dados.get("modalidades", {})) <= MODALIDADES | OPCIONAIS:
        raise ValueError("Relatório sem as três modalidades de comparação.")
    contagens = Counter()
    for linha in dados["diferencas"]:
        modo, classe = linha["modalidade"], linha["classificacao"]
        if modo not in dados["modalidades"] or classe not in INDICADORES:
            raise ValueError("Modalidade ou classificação desconhecida.")
        contagens[modo, classe] += 1
    for modo, resumo in dados["modalidades"].items():
        if resumo["status"] == "NAO_APLICA" and not any(
            contagens[modo, classe] for classe in INDICADORES
        ):
            continue
        if resumo["status"] != "APLICAVEL" or any(
            resumo.get(campo) != contagens[modo, classe]
            for classe, campo in INDICADORES.items()
        ):
            raise ValueError(f"Indicadores incompatíveis com as linhas de {modo}.")
    campos = ("gerado_em", "microsservico", "arquivo_baseline", "arquivo_em_elaboracao",
              "banco", "modalidades", "inventario_em_elaboracao", "diferencas",
              "tabelas_sem_owner")
    return {"origem": arquivo.name, **{campo: dados[campo] for campo in campos}}


def gerar_painel(arquivo: Path) -> Path:
    """Mantém o mesmo identificador de execução do par JSON e CSV."""
    dados = dados_painel(arquivo)
    pasta = Path(__file__).resolve().parent
    template = (pasta.parent / "templates" / "painel-oferta.html").read_text(encoding="utf-8")
    aba = (pasta / "painel_oferta.html").read_text(encoding="utf-8")
    if (template.count("</main>") != 1 or not template.rstrip().endswith("</html>")
            or aba.count("/*DADOS_OFERTA*/") != 1 or 'id="relatorio">' not in aba
            or "function init(" not in template or "function save(" not in template):
        raise ValueError("Estrutura inesperada do template de Oferta.")
    if not usa_painel(dados["microsservico"]):
        # Reaproveita apenas a moldura e o Excel embarcado. As abas legadas
        # contêm um PDM e um dump específicos de Oferta.
        topo, marco, _ = template.partition("<details id=load>")
        _, separador, excel = template.rpartition("</script><script>")
        if not marco or not separador or "XLSX" not in excel:
            raise ValueError("Não foi possível separar as abas específicas de Oferta.")
        topo = topo.replace("Oferta", escape(dados["microsservico"])).replace(' onclick="save()"', "")
        template = topo + "<nav></nav></main><script>" + excel
    # Um comentário de modelo pode conter texto HTML, inclusive </script>.
    conteudo = json.dumps(dados, ensure_ascii=False, allow_nan=False).replace("<", r"\u003c")
    destino = arquivo.with_suffix(".html")
    # Insere a aba depois das tabelas originais para preservar os seletores legados.
    corpo, scripts = aba.split('<script type=', 1)
    html = template.replace("</main>", corpo + "</main>")
    scripts = '<script type=' + scripts.replace("/*DADOS_OFERTA*/", conteudo, 1)
    destino.write_text(html.rpartition("</html>")[0] + scripts + "</html>", encoding="utf-8")
    return destino
