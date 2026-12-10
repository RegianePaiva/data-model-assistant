
from pathlib import Path
import json
from pglast import parse_sql, ast

# Identifica a pasta principal do projeto
BASE_DIR = Path(__file__).resolve().parent

# Carrega os padrões de administração de dados
arquivo_padroes = BASE_DIR / "padroes.json"

with arquivo_padroes.open(encoding="utf-8") as arquivo:
    padroes = json.load(arquivo)

# Recupera as regras de validação
LIMITE_TABELA = padroes["limite_nome_tabela"]
LIMITE_COLUNA = padroes["limite_nome_coluna"]

PREFIXOS_TABELA = tuple(padroes["prefixos_tabela"])
PREFIXOS_COLUNA = tuple(padroes["prefixos_coluna"])

# Carrega a DDL
arquivo_sql = BASE_DIR / "modelo.sql"
sql = arquivo_sql.read_text(encoding="utf-8")

# Interpreta os comandos SQL
for comando in parse_sql(sql):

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
