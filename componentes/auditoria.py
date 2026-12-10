
def validar_auditoria(catalogo, padroes):

    regras = padroes.get("auditoria", {})

    if not regras.get("habilitada", False):
        return

    obrigatorios = regras.get(
        "atributos_obrigatorios", []
    )

    print("\n--- Validação de auditoria ---")

    for tabela, atributos in catalogo.items():

        ausentes = [
            atributo
            for atributo in obrigatorios
            if atributo not in atributos
        ]

        if ausentes:
            print(f"AD007: {tabela}")

            for atributo in ausentes:
                print(f"  Atributo ausente: {atributo}")

        else:
            print(f"OK: {tabela} possui auditoria")
