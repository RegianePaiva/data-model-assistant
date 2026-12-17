"""Extração de metadados PostgreSQL sem leitura de dados de negócio."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parent.parent

SQL_CATALOGO = r"""
BEGIN TRANSACTION READ ONLY;
SELECT pg_catalog.jsonb_build_object(
    'banco', current_database(),
    'versao', current_setting('server_version'),
    'somente_leitura', current_setting('transaction_read_only') = 'on',
    'schemas', COALESCE((
        SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
            'nome', n.nspname,
            'comentario', pg_catalog.obj_description(n.oid, 'pg_namespace'),
            'tabelas', COALESCE((
                SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
                    'nome', t.relname,
                    'tipo_objeto', CASE t.relkind
                        WHEN 'p' THEN 'partitioned_table'
                        ELSE 'table'
                    END,
                    'comentario', pg_catalog.obj_description(t.oid, 'pg_class'),
                    'colunas', COALESCE((
                        SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
                            'nome', a.attname,
                            'tipo', pg_catalog.format_type(a.atttypid, a.atttypmod),
                            'tipo_base', typ.typname,
                            'schema_tipo', typ_ns.nspname,
                            'comprimento', CASE
                                WHEN typ.typname IN ('varchar', 'bpchar')
                                     AND a.atttypmod >= 4
                                THEN a.atttypmod - 4
                            END,
                            'precisao', CASE
                                WHEN typ.typname = 'numeric' AND a.atttypmod >= 4
                                THEN ((a.atttypmod - 4) >> 16) & 65535
                            END,
                            'escala', CASE
                                WHEN typ.typname = 'numeric' AND a.atttypmod >= 4
                                THEN (a.atttypmod - 4) & 2047
                            END,
                            'obrigatorio', a.attnotnull,
                            'default', pg_catalog.pg_get_expr(d.adbin, d.adrelid, true),
                            'comentario', pg_catalog.col_description(t.oid, a.attnum),
                            'identity', a.attidentity::text,
                            'generated', a.attgenerated::text
                        ) ORDER BY a.attnum)
                        FROM pg_catalog.pg_attribute a
                        JOIN pg_catalog.pg_type typ ON typ.oid = a.atttypid
                        JOIN pg_catalog.pg_namespace typ_ns ON typ_ns.oid = typ.typnamespace
                        LEFT JOIN pg_catalog.pg_attrdef d
                            ON d.adrelid = t.oid AND d.adnum = a.attnum
                        WHERE a.attrelid = t.oid
                          AND a.attnum > 0
                          AND NOT a.attisdropped
                    ), '[]'::jsonb),
                    'constraints', COALESCE((
                        SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
                            'nome', k.conname,
                            'tipo', CASE k.contype
                                WHEN 'p' THEN 'PRIMARY KEY'
                                WHEN 'f' THEN 'FOREIGN KEY'
                                WHEN 'u' THEN 'UNIQUE'
                                WHEN 'c' THEN 'CHECK'
                            END,
                            'definicao', pg_catalog.pg_get_constraintdef(k.oid, true),
                            'colunas', COALESCE((
                                SELECT pg_catalog.jsonb_agg(a.attname ORDER BY key_col.ord)
                                FROM pg_catalog.unnest(k.conkey)
                                     WITH ORDINALITY AS key_col(attnum, ord)
                                JOIN pg_catalog.pg_attribute a
                                  ON a.attrelid = t.oid AND a.attnum = key_col.attnum
                            ), '[]'::jsonb),
                            'schema_referenciado', ref_ns.nspname,
                            'tabela_referenciada', ref_table.relname,
                            'colunas_referenciadas', COALESCE((
                                SELECT pg_catalog.jsonb_agg(a.attname ORDER BY ref_col.ord)
                                FROM pg_catalog.unnest(k.confkey)
                                     WITH ORDINALITY AS ref_col(attnum, ord)
                                JOIN pg_catalog.pg_attribute a
                                  ON a.attrelid = ref_table.oid AND a.attnum = ref_col.attnum
                            ), '[]'::jsonb),
                            'validada', k.convalidated,
                            'adiavel', k.condeferrable,
                            'inicialmente_adiada', k.condeferred
                        ) ORDER BY k.contype, k.conname)
                        FROM pg_catalog.pg_constraint k
                        LEFT JOIN pg_catalog.pg_class ref_table
                            ON ref_table.oid = k.confrelid
                        LEFT JOIN pg_catalog.pg_namespace ref_ns
                            ON ref_ns.oid = ref_table.relnamespace
                        WHERE k.conrelid = t.oid
                          AND k.contype IN ('p', 'f', 'u', 'c')
                    ), '[]'::jsonb),
                    'indices', COALESCE((
                        SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
                            'nome', idx.relname,
                            'unico', ix.indisunique,
                            'metodo', am.amname,
                            'predicado', pg_catalog.pg_get_expr(ix.indpred, ix.indrelid, true),
                            'definicao', pg_catalog.pg_get_indexdef(idx.oid),
                            'constraint', constraint_info.conname,
                            'criado_por_constraint', constraint_info.conname IS NOT NULL,
                            'colunas', COALESCE((
                                SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
                                    'posicao', pos.n,
                                    'nome', att.attname,
                                    'expressao', pg_catalog.pg_get_indexdef(idx.oid, pos.n, true),
                                    'chave', pos.n <= ix.indnkeyatts
                                ) ORDER BY pos.n)
                                FROM pg_catalog.generate_series(1, ix.indnatts) AS pos(n)
                                LEFT JOIN pg_catalog.pg_attribute att
                                  ON att.attrelid = t.oid
                                 AND att.attnum = ix.indkey[pos.n - 1]
                            ), '[]'::jsonb)
                        ) ORDER BY idx.relname)
                        FROM pg_catalog.pg_index ix
                        JOIN pg_catalog.pg_class idx ON idx.oid = ix.indexrelid
                        JOIN pg_catalog.pg_am am ON am.oid = idx.relam
                        LEFT JOIN LATERAL (
                            SELECT k.conname
                            FROM pg_catalog.pg_constraint k
                            WHERE k.conindid = idx.oid
                            ORDER BY k.conname
                            LIMIT 1
                        ) constraint_info ON true
                        WHERE ix.indrelid = t.oid
                    ), '[]'::jsonb)
                ) ORDER BY t.relname)
                FROM pg_catalog.pg_class t
                WHERE t.relnamespace = n.oid
                  AND t.relkind IN ('r', 'p')
            ), '[]'::jsonb),
            'sequences', COALESCE((
                SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
                    'nome', seq.relname,
                    'tipo', pg_catalog.format_type(q.seqtypid, NULL),
                    'inicio', q.seqstart,
                    'incremento', q.seqincrement,
                    'minimo', q.seqmin,
                    'maximo', q.seqmax,
                    'cache', q.seqcache,
                    'ciclo', q.seqcycle,
                    'tabela_proprietaria', owner_table.relname,
                    'coluna_proprietaria', owner_column.attname,
                    'dependencia', owner_dep.deptype::text
                ) ORDER BY seq.relname)
                FROM pg_catalog.pg_class seq
                JOIN pg_catalog.pg_sequence q ON q.seqrelid = seq.oid
                LEFT JOIN LATERAL (
                    SELECT d.refobjid, d.refobjsubid, d.deptype
                    FROM pg_catalog.pg_depend d
                    WHERE d.classid = 'pg_catalog.pg_class'::pg_catalog.regclass
                      AND d.objid = seq.oid
                      AND d.refclassid = 'pg_catalog.pg_class'::pg_catalog.regclass
                      AND d.deptype IN ('a', 'i')
                    ORDER BY d.deptype
                    LIMIT 1
                ) owner_dep ON true
                LEFT JOIN pg_catalog.pg_class owner_table
                    ON owner_table.oid = owner_dep.refobjid
                LEFT JOIN pg_catalog.pg_attribute owner_column
                    ON owner_column.attrelid = owner_table.oid
                   AND owner_column.attnum = owner_dep.refobjsubid
                WHERE seq.relnamespace = n.oid AND seq.relkind = 'S'
            ), '[]'::jsonb),
            'views', COALESCE((
                SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
                    'nome', v.relname,
                    'materializada', v.relkind = 'm',
                    'definicao', pg_catalog.pg_get_viewdef(v.oid, true),
                    'comentario', pg_catalog.obj_description(v.oid, 'pg_class')
                ) ORDER BY v.relname)
                FROM pg_catalog.pg_class v
                WHERE v.relnamespace = n.oid AND v.relkind IN ('v', 'm')
            ), '[]'::jsonb),
            'uso_permitido', pg_catalog.has_schema_privilege(current_user, n.oid, 'USAGE'),
            'criacao_permitida', pg_catalog.has_schema_privilege(current_user, n.oid, 'CREATE')
        ) ORDER BY n.nspname)
        FROM pg_catalog.pg_namespace n
        WHERE n.nspname <> 'information_schema'
          AND pg_catalog.left(n.nspname, 3) <> 'pg_'
    ), '[]'::jsonb)
)::text;
COMMIT;
"""


def localizar_psql(executavel: str | Path | None = None) -> str:
    """Localiza o cliente PostgreSQL sem consultar nem manipular credenciais."""
    if executavel is not None:
        caminho = Path(executavel)
        if caminho.is_file():
            return str(caminho)
        encontrado = shutil.which(str(executavel))
        if encontrado:
            return encontrado
        raise FileNotFoundError(f"Executável psql não encontrado: {executavel}")

    encontrado = shutil.which("psql")
    if encontrado:
        return encontrado

    raiz = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    instalacoes = raiz / "PostgreSQL"
    candidatos = sorted(
        instalacoes.glob("*/bin/psql.exe"),
        key=lambda item: tuple(
            int(parte) if parte.isdigit() else 0
            for parte in item.parts[-3].split(".")
        ),
        reverse=True,
    )
    if candidatos:
        return str(candidatos[0])

    raise FileNotFoundError(
        "psql não encontrado no PATH nem em Program Files\\PostgreSQL."
    )


def extrair_catalogo(
    host: str = "localhost",
    porta: int = 5432,
    banco: str = "postgres",
    usuario: str = "assistente_ad",
    executavel: str | Path | None = None,
    timeout: int = 60,
) -> dict[str, Any]:
    """Lê exclusivamente pg_catalog em transação somente leitura via psql/pgpass."""
    psql = localizar_psql(executavel)
    ambiente = os.environ.copy()
    ambiente.pop("PGPASSWORD", None)
    opcoes = ambiente.get("PGOPTIONS", "").strip()
    ambiente["PGOPTIONS"] = f"{opcoes} -c default_transaction_read_only=on".strip()
    comando = [
        psql,
        "-X",
        "-w",
        "-q",
        "-A",
        "-t",
        "-v",
        "ON_ERROR_STOP=1",
        "-h",
        host,
        "-p",
        str(porta),
        "-U",
        usuario,
        "-d",
        banco,
        "-c",
        SQL_CATALOGO,
    ]
    resultado = subprocess.run(
        comando,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=ambiente,
        timeout=timeout,
        check=False,
    )
    if resultado.returncode:
        detalhe = resultado.stderr.strip() or "psql encerrou com erro."
        raise RuntimeError(f"Falha ao extrair metadados PostgreSQL: {detalhe}")

    linhas = [linha.strip() for linha in resultado.stdout.splitlines() if linha.strip()]
    if len(linhas) != 1:
        raise RuntimeError(
            "Resposta inesperada do psql: era esperado um único catálogo JSON."
        )
    try:
        catalogo = json.loads(linhas[0])
    except json.JSONDecodeError as erro:
        raise RuntimeError("O PostgreSQL retornou metadados em formato inválido.") from erro
    if not catalogo.get("somente_leitura"):
        raise RuntimeError("A sessão PostgreSQL não confirmou modo somente leitura.")
    catalogo["ferramenta"] = "PostgreSQL pg_catalog"
    return catalogo


def salvar_catalogo(
    catalogo: dict[str, Any],
    destino: str | Path = BASE_DIR / "config_local" / "catalogo_banco.json",
) -> Path:
    """Persiste o catálogo de metadados fora do versionamento do projeto."""
    caminho = Path(destino)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(
        json.dumps(catalogo, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return caminho
