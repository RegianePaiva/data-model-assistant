"""Publicação local do último lote estrutural concluído."""
import os
import tempfile
import webbrowser
from pathlib import Path

from .painel_oferta import gerar_painel


def publicar_painel(resultados: list[dict]) -> Path:
    """Só publica após todas as comparações e a consolidação terem terminado."""
    if not resultados or any(
        r["status"] != "GERADO" or r["situacao_leitura"] != "OK" for r in resultados
    ):
        raise ValueError("Comparação incompleta. O painel anterior foi preservado.")

    # Ponto de seleção para o futuro painel consolidado. Hoje prioriza o
    # modelo configurado com template completo e depois a ordem do lote.
    principal = next((r for r in resultados if r.get("painel_html")), resultados[0])
    historico = principal.get("painel_html")
    if not historico:
        historico = gerar_painel(Path(principal["relatorio_json"]))
        principal["painel_html"] = str(historico)
    historico = Path(historico)
    conteudo = historico.read_bytes()
    if (b'id="relatorio">' not in conteudo or not conteudo.rstrip().endswith(b"</html>")
            or b"/*DADOS_OFERTA*/" in conteudo):
        raise ValueError("HTML incompleto. O painel anterior foi preservado.")

    destino = historico.with_name("painel.html")
    temporario = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=destino.parent, prefix=".painel-", suffix=".tmp", delete=False
        ) as arquivo:
            temporario = Path(arquivo.name)
            arquivo.write(conteudo)
            arquivo.flush()
            os.fsync(arquivo.fileno())
        temporario.replace(destino)
    finally:
        if temporario is not None:
            temporario.unlink(missing_ok=True)
    return destino


def abrir_painel(caminho: Path) -> None:
    try:
        if webbrowser.open(caminho.resolve().as_uri(), new=2):
            return
    except (OSError, webbrowser.Error):
        pass
    print(f"Não foi possível iniciar o navegador. Abra manualmente {caminho}")
