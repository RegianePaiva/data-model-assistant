"""Planilha de revisão do catálogo. Os textos do PDM são sempre literais."""
from math import ceil

from .conhecimento import CLASSES
from .relatorio_excel import _texto_contexto


def exportar(relatorio, destino):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    wb.remove(wb.active)
    azul, verde, cinza = "12354D", "08766F", "486576"
    linhas = relatorio["tabelas"]
    dominios = [r for r in linhas if r["classificacao"] == "DOMINIO"]

    def escrever(ws, n, col, valor, fundo, cor, tamanho=10, forte=False):
        cel = ws.cell(n, col)
        cel.value = valor
        if isinstance(valor, str):
            cel.data_type = "s"
        cel.fill = PatternFill("solid", fgColor=fundo)
        cel.font = Font(name="Calibri", size=tamanho, color=cor, bold=forte)
        cel.alignment = Alignment(vertical="center", wrap_text=True)
        return cel

    def titulo(ws, texto, nota, largura):
        ws.sheet_view.showGridLines = False
        ws.sheet_properties.tabColor = verde
        for n, valor, altura in [(1, texto, 34), (2, nota, 33)]:
            ws.merge_cells(start_row=n, start_column=1, end_row=n, end_column=largura)
            escrever(ws, n, 1, valor, azul if n == 1 else "E2F3F0",
                     "FFFFFF" if n == 1 else azul, 15 if n == 1 else 11, n == 1)
            ws.row_dimensions[n].height = altura

    ws = wb.create_sheet("Resumo")
    titulo(ws, "Assistente AD   /   Catálogo de conhecimento",
           "Metadados dos PDMs · " + relatorio["gerado_em"][:19].replace("T", " ") +
           " · Sugestões para avaliação da Administração de Dados", 7)
    for col, largura in enumerate((24, 16, 18, 18, 17, 19, 18), 1):
        ws.column_dimensions[get_column_letter(col)].width = largura
    resumo = relatorio["resumo"]
    for j, (rotulo, total) in enumerate([
        ("Tabelas atuais", resumo["ativas"]), ("Exibidas", len(linhas)),
        ("Domínios atuais", resumo["por_classe"].get("DOMINIO", 0)),
        ("Domínios exibidos", len(dominios)), ("Em elaboração", resumo["em_elaboracao"]),
        ("A confirmar", resumo["pendentes"]), ("Ausentes", resumo["estados"].get("AUSENTE", 0))], 1):
        escrever(ws, 4, j, rotulo, verde, "FFFFFF", forte=True)
        escrever(ws, 5, j, total, "EBF6F6", azul, 16, True)
    ws.row_dimensions[4].height = 27
    ws.row_dimensions[5].height = 32
    for j, rotulo in enumerate(["Função sugerida ou revista", "Atuais", "Exibidas", "Alta", "Média", "Baixa", "Confirmadas"], 1):
        escrever(ws, 7, j, rotulo, azul, "FFFFFF", forte=True)
    ws.row_dimensions[7].height = 32
    for n, k in enumerate(CLASSES, 8):
        grupo = [r for r in linhas if r["classificacao"] == k]
        vals = [k, resumo["por_classe"].get(k, 0), len(grupo),
                *(sum(r["confianca"] == g for r in grupo) for g in ("ALTA", "MEDIA", "BAIXA")),
                sum(r["confirmada"] for r in grupo)]
        for j, v in enumerate(vals, 1):
            escrever(ws, n, j, v, "EDF4F8" if n % 2 == 0 else "FFFFFF", azul, forte=j == 1)
        ws.row_dimensions[n].height = 21
    for n, (servico, modelo) in enumerate(relatorio["modelos"].items(), 18):
        escrever(ws, n, 1, servico.removeprefix("microsservico_").capitalize(), verde, "FFFFFF", forte=True)
        escrever(ws, n, 2, modelo["tabelas"], "E2F3F0", azul, forte=True)
        ws.merge_cells(start_row=n, end_row=n, start_column=3, end_column=7)
        escrever(ws, n, 3, modelo["arquivo"], "F1F5F8", cinza)
        ws.row_dimensions[n].height = 23
    notas = [
        "Atuais inclui o catálogo completo sem ausências. As colunas de confiança e confirmação consideram as linhas exibidas.",
        "Domínios inclui candidatas e decisões da AD. Consulte Valores para ler os trechos completos e sua origem. Nenhum registro foi consultado.",
        "As relações são FKs declaradas. Replicação e elaboração são propriedades independentes da função.",
        "Registre decisões em config_local/decisoes_conhecimento.json pela chave AD. Editar esta planilha não altera o catálogo.",
    ]
    for n, nota in enumerate(notas, 19 + len(relatorio["modelos"])):
        ws.merge_cells(start_row=n, end_row=n, start_column=1, end_column=7)
        escrever(ws, n, 1, nota, "EEF5F7", cinza)
        ws.row_dimensions[n].height = 28

    identidade = [("microsservico", "Microsserviço", 23), ("schema", "Schema", 27), ("tabela", "Tabela", 39)]
    controle = [("estado", "Estado", 17), ("confirmada", "Confirmada", 16),
                ("classificacao", "Função vigente", 21), ("sugestao", "Sugestão", 21),
                ("confianca", "Confiança da sugestão", 18)]
    contexto = [("replicacao", "Replicação", 20), ("origem_possivel", "Origem possível", 46),
                ("em_elaboracao", "Em elaboração", 18), ("evidencia_replicacao", "Indícios de replicação", 47)]
    conceito = [("conceito", "Conceito", 36), ("identificadores", "Identificador / PK", 35),
                ("descritiva", "Descritiva", 35), ("ativo", "Controle de ativo", 32)]
    parecer = [("justificativa", "Justificativa da sugestão", 59), ("observacao", "Parecer AD", 36),
               ("comentario", "Comentário do modelo", 69), ("id", "Chave AD", 52)]
    def folha(nome, nota, campos, registros):
        ws = wb.create_sheet(nome)
        titulo(ws, "Assistente AD   /   " + nome, nota, min(7, len(campos)))
        ws.freeze_panes = "D5"
        for j, (_, label, largura) in enumerate(campos, 1):
            ws.column_dimensions[get_column_letter(j)].width = largura
            escrever(ws, 4, j, label, verde, "FFFFFF", forte=True)
        ws.row_dimensions[4].height = 34
        for n, r in enumerate(registros, 5):
            altura = 2
            for j, (campo, _, largura) in enumerate(campos, 1):
                valor = _texto_contexto(r.get(campo))
                if isinstance(valor, bool):
                    valor = "Sim" if valor else "Não"
                if campo == "microsservico":
                    valor = valor.removeprefix("microsservico_").capitalize()
                texto = str(valor or "—")
                if campo == "trecho" and not valor:
                    texto = "Sem lista identificada"
                if campo in ("comentario", "valores", "consumidoras", "referencias") and len(texto) > 350:
                    texto = texto[:340] + "… [ver JSON]"
                altura = max(altura, sum(max(1, ceil(len(l) / (largura * .88))) for l in texto.splitlines()))
                fundo = "F0F5F8" if n % 2 else "FFFFFF"
                if campo == "confianca":
                    fundo = {"ALTA": "D6F3EA", "MEDIA": "FFF0CD", "BAIXA": "FCE0D9"}[texto]
                escrever(ws, n, j, texto, fundo, azul, forte=campo in ("tabela", "classificacao"))
            ws.row_dimensions[n].height = min(390 if nome == "Valores" else 150, 15 * altura + 10)
        ws.auto_filter.ref = f"A4:{get_column_letter(len(campos))}{ws.max_row}"

    valores = []
    for r in dominios:
        blocos = {}
        for v in r["valores_documentados"]:
            item = v if isinstance(v, dict) else {"fonte": "AD", "rotulo": "Complemento", "texto": str(v)}
            blocos.setdefault(item["texto"], []).append(f"{item['fonte']} · {item['rotulo']}")
        for texto, fontes in blocos.items():
            valores.append({**r, "fontes": fontes, "trecho": texto})
    folha("Domínios", "Candidatas por estrutura física. Exemplos não comprovam o conteúdo do banco.",
          identidade + conceito + [("valores", "Valores / exemplos documentados", 56),
          ("consumidoras", "Tabelas consumidoras", 52)] + contexto + controle + parecer,
          [{**r, "valores": "\n".join(dict.fromkeys(v["texto"] if isinstance(v, dict) else v
           for v in r["valores_documentados"])) or "Sem lista identificada"} for r in dominios])
    folha("Tabelas", "Função, justificativa e situação da revisão. Os campos de replicação e elaboração não alteram a função.",
          identidade + controle + conceito + contexto + [("referencias", "Referências funcionais", 48),
          ("consumidoras", "Tabelas consumidoras", 50)] + parecer, linhas)
    folha("Valores", "Trechos dos comentários de candidatas a domínio. A mesma redação pode constar em mais de uma fonte.",
          identidade + [("fontes", "Propriedade e rótulo", 41), ("trecho", "Texto documentado", 96)], valores)
    folha("Dependências", "Tabela referenciada → consumidora. Apenas relações diretas presentes nos modelos.",
          identidade + [("consumidora", "Consumidora (schema.tabela)", 61)],
          [dict(r, consumidora=cons) for r in linhas for cons in r["consumidoras"]])
    wb.save(destino)
    wb.close()
