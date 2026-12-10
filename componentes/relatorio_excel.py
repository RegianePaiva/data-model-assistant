"""Exportação local das ocorrências de governança para Excel."""
from collections import Counter
from datetime import datetime
from pathlib import Path


def exportar_excel(relatorio, catalogo, pasta):
    """Cria uma fotografia da validação, sem modificar o modelo ou a baseline."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    agora = datetime.now()
    destino = pasta / f"governanca_{agora:%Y%m%d_%H%M%S_%f}.xlsx"
    wb = Workbook()
    resumo = wb.active
    resumo.title = "Resumo"
    ocorrencias = wb.create_sheet("Ocorrencias")
    alternativas = wb.create_sheet("Sugestoes")
    avisos = wb.create_sheet("Avisos")

    def inserir(ws, valores):
        ws.append(valores)
        # Metadados são texto, nunca fórmulas executáveis.
        for cel in ws[ws.max_row]:
            if isinstance(cel.value, str):
                cel.data_type = 's'

    def formatar(ws, larguras, filtro=True):
        ws.freeze_panes = "A2"
        ws.sheet_view.showGridLines = False
        for cel in ws[1]:
            cel.fill = PatternFill("solid", fgColor="17365D")
            cel.font = Font(color="FFFFFF", bold=True)
            cel.alignment = Alignment(vertical="center", wrap_text=True)
        ws.row_dimensions[1].height = 28
        for i, largura in enumerate(larguras, 1):
            ws.column_dimensions[get_column_letter(i)].width = largura
        for linha in ws.iter_rows(min_row=2):
            for cel in linha:
                cel.alignment = Alignment(vertical="top", wrap_text=True)
        if filtro:
            ws.auto_filter.ref = ws.dimensions

    itens = relatorio["resultados"]
    contagem = Counter(i["gravidade"] for i in itens)
    inserir(resumo, ["Indicador", "Valor"])
    for linha in [
        ("Modelo", catalogo.get("arquivo_origem", "")),
        ("Gerado em (hora local)", agora.strftime("%d/%m/%Y %H:%M:%S")),
        ("Tabelas", len(catalogo["tabelas"])),
        ("Colunas", sum(len(t["atributos"]) for t in catalogo["tabelas"])),
        ("Relacionamentos", len(catalogo.get("relacionamentos", []))),
        ("Objetos analisados (tabelas e colunas)", relatorio["objetos_analisados"]),
        ("Objetos novos", relatorio["objetos_novos"] if relatorio["objetos_novos"] is not None else "Não comparado"),
        ("Total de ocorrências", len(itens)),
        ("Erros", contagem["ERRO"]),
        ("Notificações", contagem["NOTIFICACAO"]),
        ("Requer análise", contagem["REQUER_ANALISE"]),
        ("AD019 - Tipos avaliados", relatorio["cobertura_datatype"]["avaliadas"]),
        ("AD019 - Colunas sem regra", relatorio["cobertura_datatype"]["sem_regra"]),
        ("AD019 - Tipos que requerem análise", relatorio["cobertura_datatype"]["requer_analise"]),
    ]:
        inserir(resumo, linha)

    inserir(ocorrencias, ["ID ocorrência", "Gravidade", "Regra", "Objeto", "Propriedade(s)", "Origem", "Mensagem", "Sugestão / observação"])
    inserir(alternativas, ["ID ocorrência", "Regra", "Objeto", "Ordem", "Code sugerido", "Caracteres", "Abreviações"])
    ordem = {"ERRO": 0, "NOTIFICACAO": 1, "REQUER_ANALISE": 2}
    for n, item in enumerate(sorted(itens, key=lambda i: (ordem.get(i["gravidade"], 3), i["objeto"], i["regra"])), 1):
        sugestoes = item.get("sugestoes", [])
        sugestao = sugestoes[0]["codigo"] if sugestoes else item.get("observacao_sugestao", "")
        inserir(ocorrencias, [n, item["gravidade"], item["regra"], item["objeto"], item["propriedade"], item["origem"], item["mensagem"], sugestao])
        for pos, s in enumerate(sugestoes, 1):
            trocas = "; ".join(f"{t['termo']} -> {t['abreviatura']}" for t in s["substituicoes"])
            inserir(alternativas, [n, item["regra"], item["objeto"], pos, s["codigo"], s["tamanho"], trocas])

    inserir(avisos, ["Tipo", "Descrição"])
    for aviso in relatorio.get("avisos", []):
        inserir(avisos, ["Validação", aviso])
    for prefixo, total in sorted(relatorio.get("prefixos_sem_regra", {}).items()):
        inserir(avisos, ["Prefixo sem regra", f"{prefixo}: {total} coluna(s)"])

    formatar(resumo, [48, 42], False)
    formatar(ocorrencias, [14, 22, 11, 48, 25, 20, 76, 45])
    formatar(alternativas, [14, 11, 48, 10, 43, 14, 55])
    formatar(avisos, [24, 100])
    cores = {"ERRO": ("FCE8E6", "9C2222"), "NOTIFICACAO": ("FFF2CC", "805A00"), "REQUER_ANALISE": ("E7EEF8", "24466F")}
    for linha in ocorrencias.iter_rows(min_row=2, max_col=2):
        cel = linha[1]
        if cel.value in cores:
            fundo, texto = cores[cel.value]
            cel.fill = PatternFill("solid", fgColor=fundo)
            cel.font = Font(bold=True, color=texto)
    # Sem altura fixa nas linhas de texto longo: Excel pode expandi-las.
    wb.save(destino)
    return destino
