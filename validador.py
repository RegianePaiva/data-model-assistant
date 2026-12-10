
from pathlib import Path
from pglast import parse_sql, ast

PREFIXOS_TABELA = ("tb_", "th_")

PREFIXOS_COLUNA = (
    "id_", "nm_", "dt_", "ts_", "qt_",
    "fl_", "in_", "nu_", "pc_", "md_",
    "sg_", "sq_", "tx_", "vl_", "cd_"
)

arquivo = Path(__file__).with_name("modelo.sql")
sql = arquivo.read_text(encoding="utf-8")

for comando in parse_sql(sql):

    tabela = comando.stmt

    if not isinstance(tabela, ast.CreateStmt):
        continue

    nome = tabela.relation.relname
    print(f"\nAnalisando tabela: {nome}")

    if len(nome) > 30:
        print(f"AD001: Nome de tabela muito longo: {nome}")

    if not nome.startswith(PREFIXOS_TABELA):
        print(f"AD003: Prefixo inválido: {nome}")

    for coluna in tabela.tableElts or ():

        if not isinstance(coluna, ast.ColumnDef):
            continue

        atributo = coluna.colname

        if len(atributo) > 30:
            print(f"AD002: Nome de coluna muito longo: {atributo}")

        if not atributo.startswith(PREFIXOS_COLUNA):
            print(f"AD004: Prefixo inválido: {atributo}")
