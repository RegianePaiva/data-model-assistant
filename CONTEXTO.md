# Contexto do Assistente AD

O projeto local data-model-assistant auxilia a Administração de Dados do SISTEC na comparação dos modelos físicos SAP PowerDesigner com os metadados PostgreSQL de uma cópia do ambiente DSV. A equipe precisa localizar diferenças por objeto, decidir se uma mudança é esperada e, futuramente, rastreá-la até uma história de usuário (HU) ou regra de negócio (RNG).

## Como retomar no Windows

A partir da raiz do projeto, no PowerShell, confira primeiro as opções disponíveis.

```powershell
.\.venv\Scripts\python.exe -B .\gerenciar_modelos.py --help
```

Para repetir o piloto de Oferta com o ambiente local configurado, use o comando registrado em dezembro de 2026. Ele gera relatórios locais.

```powershell
.\.venv\Scripts\python.exe -B .\gerenciar_modelos.py comparar-estrutural --pasta microsservico_oferta
```

Para executar a suíte de testes, use o comando abaixo após conferir a configuração local.

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
```

## Onde investigar

- gerenciar_modelos.py coordena a seleção dos modelos e os comandos. O comando validar é distinto do comando de comparação estrutural.
- interpretadores/powerdesigner.py e interpretadores/postgresql.py tratam as origens. Localize comparacao_estrutural.py para verificar as regras e o formato das saídas.
- O inventário cobre Curso, Instituição, Oferta e Usuário e seus quatro modelos de auditoria. A comparação detalhada foi analisada no piloto de Oferta.
- O modelo de Oferta reúne dbmsoferta, dbmsmatricula, dbmsoferta_curso, dbmsoferta_instituicao, dbmsoferta_usuario e em_elaboracao. Confira o Owner de cada objeto. Auditoria de Oferta possui modelo separado.
- As saídas JSON e CSV ficam em relatorios. A equipe aprovou o visual de painel-oferta.html. Localize a versão aprovada antes de editar o painel. A integração estrutural ainda precisa ser validada.
