
TIPOS_EQUIVALENTES = {
    "smallint": "int2",
    "smallserial": "int2",
    "serial2": "int2",
    "integer": "int4",
    "int": "int4",
    "serial": "int4",
    "serial4": "int4",
    "bigint": "int8",
    "bigserial": "int8",
    "serial8": "int8"
}


def normalizar_tipo(coluna):

    partes = [
        item.sval
        for item in coluna.typeName.names
    ]

    tipo = partes[-1]

    if len(partes) > 1 and partes[:-1] != ["pg_catalog"]:
        return None

    if coluna.typeName.arrayBounds:
        return None

    tipo = TIPOS_EQUIVALENTES.get(tipo, tipo)

    if tipo in ("int2", "int4", "int8"):
        return tipo

    return None
