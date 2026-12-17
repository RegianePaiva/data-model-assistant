"""Exportação local das ocorrências de governança para Excel."""
from collections import Counter
from datetime import datetime
from pathlib import Path


def _texto_contexto(valor):
    if isinstance(valor, (list, tuple, set)):
        return ", ".join(str(item) for item in valor)
    return valor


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
    em_elaboracao = wb.create_sheet("Em elaboração")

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
    itens_consolidados = [item for item in itens if not item.get("em_elaboracao")]
    itens_em_elaboracao = [
        item for item in itens if item.get("em_elaboracao")
    ]
    contagem = Counter(i["gravidade"] for i in itens_consolidados)
    auditoria = relatorio.get("cobertura_auditoria", {})
    inserir(resumo, ["Indicador", "Valor"])
    for linha in [
        ("Modelo", catalogo.get("arquivo_origem", "")),
        ("Gerado em (hora local)", agora.strftime("%d/%m/%Y %H:%M:%S")),
        ("Tabelas", len(catalogo["tabelas"])),
        ("Colunas", sum(len(t["atributos"]) for t in catalogo["tabelas"])),
        ("Relacionamentos", len(catalogo.get("relacionamentos", []))),
        ("Objetos analisados (tabelas e colunas)", relatorio["objetos_analisados"]),
        (
            "Objetos analisados em elaboração",
            relatorio.get("objetos_em_elaboracao_analisados", 0),
        ),
        ("Objetos novos", relatorio["objetos_novos"] if relatorio["objetos_novos"] is not None else "Não comparado"),
        ("Total de ocorrências", len(itens)),
        ("Ocorrências consolidadas", len(itens_consolidados)),
        ("Ocorrências em elaboração", len(itens_em_elaboracao)),
        ("Erros", contagem["ERRO"]),
        ("Notificações", contagem["NOTIFICACAO"]),
        ("Requer análise", contagem["REQUER_ANALISE"]),
        ("AD019 - Tipos avaliados", relatorio["cobertura_datatype"]["avaliadas"]),
        ("AD019 - Colunas sem regra", relatorio["cobertura_datatype"]["sem_regra"]),
        ("AD019 - Tipos que requerem análise", relatorio["cobertura_datatype"]["requer_analise"]),
        ("Cobertura auditoria habilitada", auditoria.get("habilitada", False)),
        ("Tabelas consolidadas na cobertura de auditoria", auditoria.get("tabelas_consolidadas", 0)),
        ("Tabelas conformes com auditoria", auditoria.get("conformes", 0)),
        ("Tabelas pendentes de auditoria", auditoria.get("pendentes", 0)),
        ("Tabelas em elaboração excluídas da cobertura", auditoria.get("tabelas_em_elaboracao_excluidas", 0)),
    ]:
        inserir(resumo, linha)

    inserir(ocorrencias, [
        "ID ocorrência", "Gravidade", "Regra", "Estrutura", "ObjectID",
        "Owner ObjectID", "Objeto", "Propriedade(s)", "Origem", "Mensagem",
        "Sugestão / observação", "Modelo", "Schema", "Tabela", "Coluna",
        "Tipo encontrado", "Tipo esperado",
    ])
    inserir(alternativas, ["ID ocorrência", "Regra", "Objeto", "Ordem", "Code sugerido", "Caracteres", "Abreviações"])
    ordem = {"ERRO": 0, "NOTIFICACAO": 1, "REQUER_ANALISE": 2}
    for n, item in enumerate(sorted(itens, key=lambda i: (ordem.get(i["gravidade"], 3), i["objeto"], i["regra"])), 1):
        sugestoes = item.get("sugestoes", [])
        sugestao = sugestoes[0]["codigo"] if sugestoes else item.get("observacao_sugestao", "")
        inserir(ocorrencias, [
            n,
            item["gravidade"],
            item["regra"],
            "Em elaboração" if item.get("em_elaboracao") else "Consolidada",
            item.get("object_id"),
            item.get("owner_object_id"),
            item["objeto"],
            item["propriedade"],
            item["origem"],
            item["mensagem"],
            sugestao,
            item.get("modelo"),
            item.get("schema"),
            item.get("tabela"),
            _texto_contexto(item.get("coluna")),
            _texto_contexto(item.get("tipo_encontrado")),
            _texto_contexto(item.get("tipo_esperado")),
        ])
        for pos, s in enumerate(sugestoes, 1):
            trocas = "; ".join(f"{t['termo']} -> {t['abreviatura']}" for t in s["substituicoes"])
            inserir(alternativas, [n, item["regra"], item["objeto"], pos, s["codigo"], s["tamanho"], trocas])

    inserir(avisos, ["Tipo", "Descrição"])
    for aviso in relatorio.get("avisos", []):
        inserir(avisos, ["Validação", aviso])
    for prefixo, total in sorted(relatorio.get("prefixos_sem_regra", {}).items()):
        inserir(avisos, ["Prefixo sem regra", f"{prefixo}: {total} coluna(s)"])
    for prefixo, total in sorted(
        relatorio.get("prefixos_sem_regra_em_elaboracao", {}).items()
    ):
        inserir(avisos, [
            "Prefixo sem regra (em elaboração)",
            f"{prefixo}: {total} coluna(s)",
        ])

    inserir(em_elaboracao, [
        "Tipo", "ObjectID", "Owner ObjectID", "Owner", "Schema",
        "Tabela", "Objeto", "Tipo de dado", "Comentário", "Pendência",
        "Modelo", "Coluna", "Tipo encontrado", "Tipo esperado",
    ])
    for estrutura in relatorio.get("estruturas_em_elaboracao", []):
        inserir(em_elaboracao, [
            estrutura.get("tipo"),
            estrutura.get("object_id"),
            estrutura.get("owner_object_id"),
            estrutura.get("owner_codigo"),
            estrutura.get("schema"),
            estrutura.get("tabela"),
            estrutura.get("objeto"),
            estrutura.get("tipo_dado"),
            estrutura.get("comentario"),
            estrutura.get("status"),
            catalogo.get("arquivo_origem"),
            "",
            "",
            "",
        ])
    for item in itens_em_elaboracao:
        inserir(em_elaboracao, [
            "Pendência de governança",
            item.get("object_id"),
            item.get("owner_object_id"),
            item.get("owner_codigo"),
            "",
            "",
            item.get("objeto"),
            "",
            "",
            f"{item.get('gravidade')} | {item.get('regra')} | {item.get('mensagem')}",
            item.get("modelo"),
            _texto_contexto(item.get("coluna")),
            _texto_contexto(item.get("tipo_encontrado")),
            _texto_contexto(item.get("tipo_esperado")),
        ])

    formatar(resumo, [54, 42], False)
    formatar(ocorrencias, [14, 22, 11, 18, 30, 30, 48, 25, 20, 76, 45, 40, 24, 36, 36, 24, 30])
    formatar(alternativas, [14, 11, 48, 10, 43, 14, 55])
    formatar(avisos, [24, 100])
    formatar(em_elaboracao, [28, 30, 30, 32, 24, 40, 40, 24, 50, 80, 40, 36, 24, 30])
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


def exportar_comparacao(relatorio, pasta):
    """Exporta comparação, governança e baseline em um relatório único."""
    import json

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    agora = datetime.now()
    destino = pasta / f"comparacao_{agora:%Y%m%d_%H%M%S_%f}.xlsx"
    workbook = Workbook()
    workbook.remove(workbook.active)

    comparacao = relatorio["comparacao"]
    baseline = relatorio["baseline"]
    governanca = relatorio["governanca"]
    divergencias = comparacao["divergencias"]
    comentarios = comparacao["comentarios"]
    inventario = list(
        comparacao.get("inventario_modelagem", comparacao["inventario"])
    )
    inventario.extend(relatorio.get("inventario_banco", []))
    governanca_consolidada = [
        item for item in governanca.get("resultados", [])
        if not item.get("em_elaboracao")
    ]

    sugestoes = list(comparacao["sugestoes"])
    for item in governanca.get("resultados", []):
        for sugestao in item.get("sugestoes", []):
            sugestoes.append(
                {
                    "tipo": "SUGESTAO_CODE",
                    "gravidade": item.get("gravidade"),
                    "schema": "",
                    "tabela": item.get("objeto"),
                    "modelo": sugestao.get("codigo"),
                    "banco": "",
                    "mensagem": item.get("mensagem"),
                }
            )
        if item.get("observacao_sugestao"):
            sugestoes.append(
                {
                    "tipo": "OBSERVACAO_GOVERNANCA",
                    "gravidade": item.get("gravidade"),
                    "schema": "",
                    "tabela": item.get("objeto"),
                    "modelo": "",
                    "banco": "",
                    "mensagem": item["observacao_sugestao"],
                }
            )

    avisos = list(comparacao["avisos"])
    avisos.extend(relatorio.get("avisos", []))
    for problema in relatorio.get("problemas_leitura", []):
        avisos.append(
            {
                "categoria": problema.get("codigo", "LEITURA_PDM"),
                "gravidade": "NOTIFICACAO",
                "schema": "",
                "tabela": "",
                "objeto": "",
                "propriedade": "",
                "mensagem": problema.get("mensagem", ""),
                "ocorrencias": problema.get("ocorrencias", []),
            }
        )
    if not relatorio["baseline_disponivel"]:
        avisos.append(
            {
                "categoria": "BASELINE_AUSENTE",
                "gravidade": "NOTIFICACAO",
                "schema": "",
                "tabela": "",
                "objeto": "",
                "propriedade": "",
                "mensagem": (
                    "Não há baseline independente para este modelo; objetos novos, "
                    "alterados e removidos não foram calculados."
                ),
            }
        )

    def texto(valor):
        if valor is None:
            return ""
        if isinstance(valor, (dict, list, tuple)):
            return json.dumps(valor, ensure_ascii=False, sort_keys=True)
        if isinstance(valor, bool):
            return "Sim" if valor else "Não"
        return valor

    def inserir(ws, valores):
        ws.append([texto(valor) for valor in valores])
        for celula in ws[ws.max_row]:
            if isinstance(celula.value, str):
                celula.data_type = "s"

    def criar_aba(nome, cabecalhos, linhas):
        ws = workbook.create_sheet(nome)
        inserir(ws, cabecalhos)
        for linha in linhas:
            inserir(ws, linha)
        ws.freeze_panes = "A2"
        ws.sheet_view.showGridLines = False
        ws.auto_filter.ref = ws.dimensions
        for celula in ws[1]:
            celula.fill = PatternFill("solid", fgColor="17365D")
            celula.font = Font(color="FFFFFF", bold=True)
            celula.alignment = Alignment(vertical="center", wrap_text=True)
        ws.row_dimensions[1].height = 30
        for indice, coluna in enumerate(ws.columns, 1):
            valores = [
                len((str(celula.value or "").splitlines() or [""])[0])
                for celula in list(coluna)[:200]
            ]
            ws.column_dimensions[get_column_letter(indice)].width = min(
                max(max(valores, default=12) + 2, 12),
                60,
            )
        for linha in ws.iter_rows(min_row=2):
            for celula in linha:
                celula.alignment = Alignment(vertical="top", wrap_text=True)
        return ws

    contagem_gravidade = Counter(item.get("gravidade") for item in divergencias)
    contagem_comentarios = Counter(item["classificacao"] for item in comentarios)
    resumo = [
        ("Modelo PDM", relatorio.get("arquivo_modelo")),
        ("Banco PostgreSQL", relatorio.get("banco")),
        ("Versão PostgreSQL", relatorio.get("versao_postgresql")),
        ("Schemas analisados", ", ".join(comparacao["schemas_modelo"])),
        ("Schemas comparados para implantação", ", ".join(comparacao["schemas_comparados"])),
        ("Schemas excluídos da implantação", ", ".join(comparacao["schemas_excluidos"])),
        ("Tabelas no PDM", relatorio.get("tabelas_modelo", 0)),
        ("Colunas no PDM", relatorio.get("colunas_modelo", 0)),
        ("Relacionamentos no PDM", relatorio.get("relacionamentos_modelo", 0)),
        ("Baseline independente disponível", relatorio["baseline_disponivel"]),
        ("Estruturas consolidadas inventariadas", len(comparacao["inventario"])),
        (
            "Estruturas em elaboração inventariadas",
            len(relatorio.get("estruturas_em_elaboracao", [])),
        ),
        ("Divergências de implantação", len(divergencias)),
        ("Erros", contagem_gravidade["ERRO"]),
        ("Notificações", contagem_gravidade["NOTIFICACAO"]),
        ("Requer análise", contagem_gravidade["REQUER_ANALISE"]),
        ("Comentários comparados", len(comentarios)),
        ("Comentários conforme", contagem_comentarios["CONFORME"]),
        ("Possíveis renomeações", len(comparacao["sugestoes"])),
        ("Objetos novos desde a baseline", len(baseline["novos"])),
        ("Objetos alterados desde a baseline", len(baseline["alterados"])),
        ("Objetos removidos desde a baseline", len(baseline["removidos"])),
        ("Ocorrências de governança consolidadas", len(governanca_consolidada)),
        (
            "Ocorrências de governança em elaboração",
            len(governanca.get("resultados_em_elaboracao", [])),
        ),
        (
            "Referências consolidadas para estruturas em elaboração",
            len(relatorio.get("referencias_em_elaboracao", [])),
        ),
        (
            "Tabelas consolidadas na cobertura de auditoria",
            governanca.get("cobertura_auditoria", {}).get(
                "tabelas_consolidadas", 0
            ),
        ),
        (
            "Tabelas em elaboração excluídas da cobertura de auditoria",
            governanca.get("cobertura_auditoria", {}).get(
                "tabelas_em_elaboracao_excluidas", 0
            ),
        ),
        (
            "Tabelas consolidadas conformes com auditoria",
            governanca.get("cobertura_auditoria", {}).get("conformes", 0),
        ),
        (
            "Tabelas consolidadas pendentes de auditoria",
            governanca.get("cobertura_auditoria", {}).get("pendentes", 0),
        ),
        (
            "AD019 - Tipos avaliados em elaboração",
            governanca.get("cobertura_datatype_em_elaboracao", {}).get(
                "avaliadas", 0
            ),
        ),
        ("Avisos", len(avisos)),
    ]
    criar_aba("Resumo", ["Indicador", "Valor"], resumo)

    criar_aba(
        "Inventário",
        ["Tipo", "Schema", "Tabela", "Objeto", "Status", "Colunas", "Constraints", "Índices"],
        [
            [
                item.get("tipo"),
                item.get("schema"),
                item.get("tabela"),
                item.get("objeto"),
                item.get("status"),
                item.get("colunas"),
                item.get("constraints"),
                item.get("indices"),
            ]
            for item in inventario
        ],
    )
    criar_aba(
        "Divergências",
        [
            "Gravidade", "Categoria", "Schema", "Tabela", "Coluna",
            "Propriedade", "Valor no PDM", "Valor no PostgreSQL",
            "Mensagem", "Cobrar implantação", "Confirmada",
        ],
        [
            [
                item.get("gravidade"), item.get("categoria"), item.get("schema"),
                item.get("tabela"), item.get("coluna"), item.get("propriedade"),
                item.get("modelo"), item.get("banco"), item.get("mensagem"),
                item.get("cobrar_implantacao"), item.get("confirmada"),
            ]
            for item in divergencias
        ],
    )
    criar_aba(
        "Comentários",
        ["Schema", "Tabela", "Objeto", "Classificação", "Comentário PDM", "Comentário PostgreSQL"],
        [
            [
                item.get("schema"), item.get("tabela"), item.get("objeto"),
                item.get("classificacao"), item.get("modelo"), item.get("banco"),
            ]
            for item in comentarios
        ],
    )
    for nome_aba, chave in (
        ("Objetos novos", "novos"),
        ("Objetos alterados", "alterados"),
        ("Objetos removidos", "removidos"),
    ):
        linhas = []
        for item in baseline[chave]:
            linhas.append(
                [
                    item.get("tipo"),
                    item.get("object_id"),
                    item.get("objeto"),
                    item.get("mudancas"),
                ]
            )
        criar_aba(
            nome_aba,
            ["Tipo", "ObjectID", "Objeto", "Propriedades / mudanças"],
            linhas,
        )
    criar_aba(
        "Governança",
        [
            "Gravidade", "Regra", "Escopo", "ObjectID", "Owner ObjectID",
            "Owner", "Objeto", "Propriedade", "Origem", "Mensagem",
            "Modelo", "Schema", "Tabela", "Coluna", "Tipo encontrado",
            "Tipo esperado",
        ],
        [
            [
                item.get("gravidade"),
                item.get("regra"),
                "Em elaboração" if item.get("em_elaboracao") else "Consolidada",
                item.get("object_id"),
                item.get("owner_object_id"),
                item.get("owner_codigo"),
                item.get("objeto"),
                item.get("propriedade"),
                item.get("origem"),
                item.get("mensagem"),
                item.get("modelo"),
                item.get("schema"),
                item.get("tabela"),
                _texto_contexto(item.get("coluna")),
                _texto_contexto(item.get("tipo_encontrado")),
                _texto_contexto(item.get("tipo_esperado")),
            ]
            for item in governanca.get("resultados", [])
        ],
    )
    linhas_em_elaboracao = []
    for item in relatorio.get("estruturas_em_elaboracao", []):
        linhas_em_elaboracao.append([
            item.get("tipo"),
            item.get("object_id"),
            item.get("owner_object_id"),
            item.get("owner", {}).get("codigo"),
            item.get("schema"),
            item.get("tabela"),
            "",
            item.get("objeto"),
            item.get("tipo_dado"),
            item.get("comentario") or item.get("status"),
            item.get("modelo"),
            "",
            "",
            "",
            "",
            "",
        ])
    for item in relatorio.get("pendencias_estruturais_em_elaboracao", []):
        linhas_em_elaboracao.append([
            "Pendência de governança",
            item.get("object_id"),
            item.get("owner_object_id"),
            item.get("owner_codigo"),
            "",
            "",
            "",
            item.get("objeto"),
            item.get("regra"),
            f"{item.get('gravidade')} | {item.get('mensagem')}",
            item.get("modelo"),
            item.get("schema"),
            item.get("tabela"),
            _texto_contexto(item.get("coluna")),
            _texto_contexto(item.get("tipo_encontrado")),
            _texto_contexto(item.get("tipo_esperado")),
        ])
    for item in relatorio.get("referencias_em_elaboracao", []):
        linhas_em_elaboracao.append([
            "Dependência de implantação",
            item.get("object_id"),
            item.get("owner_pai", {}).get("object_id"),
            item.get("owner_pai", {}).get("codigo"),
            item.get("schema_filha"),
            item.get("tabela_filha"),
            item.get("schema_pai"),
            item.get("tabela_pai"),
            item.get("constraint_fk") or item.get("codigo"),
            item.get("mensagem"),
            "",
            "",
            "",
            "",
            "",
            "",
        ])
    criar_aba(
        "Em elaboração",
        [
            "Tipo", "ObjectID", "Owner ObjectID", "Owner", "Schema origem",
            "Tabela origem", "Schema alvo", "Tabela/objeto", "Tipo/regra",
            "Comentário / pendência", "Modelo", "Schema ocorrência",
            "Tabela ocorrência", "Coluna", "Tipo encontrado", "Tipo esperado",
        ],
        linhas_em_elaboracao,
    )
    criar_aba(
        "Dependências",
        [
            "ObjectID", "FK", "Schema/tabela origem", "Colunas origem",
            "Schema/tabela destino", "Colunas destino", "Status",
        ],
        [
            [
                item.get("object_id"),
                item.get("constraint_fk") or item.get("codigo"),
                f"{item.get('schema_filha') or ''}.{item.get('tabela_filha') or ''}",
                [join.get("atributo_filha") for join in item.get("atributos", [])],
                f"{item.get('schema_pai') or ''}.{item.get('tabela_pai') or ''}",
                [join.get("atributo_pai") for join in item.get("atributos", [])],
                item.get("situacao"),
            ]
            for item in relatorio.get("dependencias", [])
        ],
    )
    criar_aba(
        "Sugestões",
        ["Tipo", "Gravidade", "Schema", "Tabela/objeto", "Modelo", "PostgreSQL", "Mensagem"],
        [
            [
                item.get("tipo"), item.get("gravidade"), item.get("schema"),
                item.get("tabela"), item.get("modelo"), item.get("banco"),
                item.get("mensagem"),
            ]
            for item in sugestoes
        ],
    )
    criar_aba(
        "Avisos",
        ["Categoria", "Gravidade", "Schema", "Tabela", "Objeto", "Propriedade", "Mensagem"],
        [
            [
                item.get("categoria"), item.get("gravidade"), item.get("schema"),
                item.get("tabela"), item.get("objeto"), item.get("propriedade"),
                item.get("mensagem"),
            ]
            for item in avisos
        ],
    )

    cores = {
        "ERRO": ("FCE8E6", "9C2222"),
        "NOTIFICACAO": ("FFF2CC", "805A00"),
        "REQUER_ANALISE": ("E7EEF8", "24466F"),
    }
    for nome_aba in ("Divergências", "Governança", "Sugestões", "Avisos"):
        ws = workbook[nome_aba]
        cabecalhos = [celula.value for celula in ws[1]]
        if "Gravidade" not in cabecalhos:
            continue
        indice = cabecalhos.index("Gravidade") + 1
        for linha in ws.iter_rows(min_row=2):
            celula = linha[indice - 1]
            if celula.value in cores:
                fundo, cor = cores[celula.value]
                celula.fill = PatternFill("solid", fgColor=fundo)
                celula.font = Font(bold=True, color=cor)

    workbook.save(destino)
    return destino
