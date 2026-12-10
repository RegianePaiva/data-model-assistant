
from pathlib import Path
import json
from pglast import parse_sql, ast
from pglast.enums import ConstrType
from componentes.tipos import normalizar_tipo
from componentes.auditoria import validar_auditoria
from pglast.parser import ParseError


# Identifica a pasta principal do projeto
BASE_DIR = Path(__file__).resolve().parent

# Carrega os padrões de administração de dados
arquivo_padroes = BASE_DIR / "padroes.json"

try:
    with arquivo_padroes.open(encoding="utf-8") as arquivo:
        padroes = json.load(arquivo)

except FileNotFoundError:
    print("CFG001: Arquivo padroes.json não encontrado.")
    raise SystemExit(1)

except json.JSONDecodeError as erro:
    print("CFG002: Arquivo JSON inválido.")
    print(f"Linha: {erro.lineno}")
    print(f"Coluna: {erro.colno}")
    print(f"Detalhe: {erro.msg}")
    raise SystemExit(1)

# Recupera as regras de validação
LIMITE_TABELA = padroes["limite_nome_tabela"]
LIMITE_COLUNA = padroes["limite_nome_coluna"]

PREFIXOS_TABELA = tuple(padroes["prefixos_tabela"])
PREFIXOS_COLUNA = tuple(padroes["prefixos_coluna"])

# Carrega a DDL
arquivo_sql = BASE_DIR / "modelo.sql"
try:
    sql = arquivo_sql.read_text(encoding="utf-8")
    comandos = parse_sql(sql)

except FileNotFoundError:
    print("SQL001: Arquivo SQL não encontrado.")
    raise SystemExit(1)

except ParseError as erro:
    print("SQL002: Erro de sintaxe na DDL.")
    print(f"Detalhe: {erro}")
    raise SystemExit(1)

# Interpreta os comandos SQL
for comando in comandos:

    tabela = comando.stmt

    if not isinstance(tabela, ast.CreateStmt):
        continue

    nome = tabela.relation.relname

    print(f"\nAnalisando tabela: {nome}")

    # Validação do tamanho do nome da tabela
    if len(nome) > LIMITE_TABELA:
        print(f"AD001: Nome de tabela muito longo: {nome}")

    # Validação do prefixo da tabela
    if not nome.startswith(PREFIXOS_TABELA):
        print(f"AD003: Prefixo inválido: {nome}")

    for coluna in tabela.tableElts or ():

        if not isinstance(coluna, ast.ColumnDef):
            continue

        atributo = coluna.colname

        # Validação do tamanho do nome da coluna
        if len(atributo) > LIMITE_COLUNA:
            print(f"AD002: Nome de coluna muito longo: {atributo}")

        # Validação do prefixo da coluna
        if not atributo.startswith(PREFIXOS_COLUNA):
            print(f"AD004: Prefixo inválido: {atributo}")


# AD005 - Validação de chaves primárias

print("\n--- Validação de chaves primárias ---")

tabelas = {}


for comando in comandos:

    stmt = comando.stmt

    if isinstance(stmt, ast.CreateStmt):

        chave = (
            stmt.relation.schemaname,
            stmt.relation.relname
        )

        tabelas[chave] = False

        for elemento in stmt.tableElts or ():

            # PK declarada na tabela
            if isinstance(elemento, ast.Constraint):
                if elemento.contype == ConstrType.CONSTR_PRIMARY:
                    tabelas[chave] = True

            # PK declarada na coluna
            if isinstance(elemento, ast.ColumnDef):
                for constraint in elemento.constraints or ():
                    if constraint.contype == ConstrType.CONSTR_PRIMARY:
                        tabelas[chave] = True

# Identifica PKs declaradas por ALTER TABLE
for comando in comandos:

    stmt = comando.stmt

    if isinstance(stmt, ast.AlterTableStmt):

        chave = (
            stmt.relation.schemaname,
            stmt.relation.relname
        )

        for alteracao in stmt.cmds or ():

            constraint = alteracao.def_

            if isinstance(constraint, ast.Constraint):

                if constraint.contype == ConstrType.CONSTR_PRIMARY:
                    if chave in tabelas:
                        tabelas[chave] = True

# Exibe o resultado das validações
for (schema, nome), possui_pk in tabelas.items():

    tabela = f"{schema}.{nome}" if schema else nome

    if possui_pk:
        print(f"OK: {tabela} possui chave primária")
    else:
        print(f"AD005: {tabela} não possui chave primária")


# Identificação de chaves estrangeiras

print("\n--- Identificação de chaves estrangeiras ---")


def nome_completo(relacao):
    if relacao.schemaname:
        return f"{relacao.schemaname}.{relacao.relname}"

    return relacao.relname


# Catálogo dos atributos existentes no modelo

catalogo = {}

for comando in comandos:

    stmt = comando.stmt

    if isinstance(stmt, ast.CreateStmt):

        tabela = nome_completo(stmt.relation)

        catalogo[tabela] = {}

        for coluna in stmt.tableElts or ():

            if isinstance(coluna, ast.ColumnDef):

                catalogo[tabela][coluna.colname] = (
                    normalizar_tipo(coluna)
                )

def exibir_fk(origem, constraint, coluna=None):

    if constraint.contype != ConstrType.CONSTR_FOREIGN:
        return

    destino = nome_completo(constraint.pktable)

    colunas_fk = [
        atributo.sval
        for atributo in constraint.fk_attrs or ()
    ]

    if not colunas_fk and coluna:
        colunas_fk = [coluna]

    colunas_pk = [
        atributo.sval
        for atributo in constraint.pk_attrs or ()
    ]

    print(f"\nFK: {constraint.conname or 'Sem nome explícito'}")
    print(f"Tabela origem: {origem}")
    print(f"Colunas FK: {', '.join(colunas_fk)}")
    print(f"Tabela destino: {destino}")
    print(f"Colunas referenciadas: {', '.join(colunas_pk) or 'Implícitas'}")


    # AD006 - Padronização dos tipos de dados

    if not colunas_pk or len(colunas_fk) != len(colunas_pk):
        print("AD006: Validação não realizada")
        return

    for fk, pk in zip(colunas_fk, colunas_pk):

        tipo_fk = catalogo.get(origem, {}).get(fk)
        tipo_pk = catalogo.get(destino, {}).get(pk)

        if tipo_fk is None or tipo_pk is None:
            print("AD006: Tipo não avaliado")
            continue

        print(f"Tipo FK: {tipo_fk}")
        print(f"Tipo referenciado: {tipo_pk}")

        if tipo_fk == tipo_pk:
            print("OK: Tipos padronizados")
        else:
            print("AD006: Divergência entre os tipos")


for comando in comandos:

    stmt = comando.stmt

    if isinstance(stmt, ast.CreateStmt):

        origem = nome_completo(stmt.relation)

        for elemento in stmt.tableElts or ():

            if isinstance(elemento, ast.Constraint):
                exibir_fk(origem, elemento)

            if isinstance(elemento, ast.ColumnDef):
                for constraint in elemento.constraints or ():
                    exibir_fk(
                        origem,
                        constraint,
                        elemento.colname
                    )

    if isinstance(stmt, ast.AlterTableStmt):

        origem = nome_completo(stmt.relation)

        for alteracao in stmt.cmds or ():

            if isinstance(alteracao.def_, ast.Constraint):
                exibir_fk(origem, alteracao.def_)

                
validar_auditoria(catalogo, padroes)