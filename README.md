# Data Model Assistant

Ferramentas de validação de governança e comparação de modelos PowerDesigner
com metadados do PostgreSQL.

## Gerenciamento automático de modelos

O arquivo local `config_local/modelos.json` aponta para a raiz compartilhada
no OneDrive, separa as pastas de auditoria e de negócio e define a conexão
PostgreSQL local. Configurações, catálogo PostgreSQL, estado de hashes e
relatórios permanecem fora do Git. O inventário lê arquivos `.pdm` sem
modificá-los; arquivos auxiliares e temporários não são tratados como modelos.

Atualize o inventário e a detecção de alterações/novas versões:

```powershell
.\.venv\Scripts\python.exe .\gerenciar_modelos.py inventario
```

Valide todos os modelos selecionados (governança, modelo–PostgreSQL, baseline–
PostgreSQL e baseline–elaboração):

```powershell
.\.venv\Scripts\python.exe .\gerenciar_modelos.py validar
```

Para validar somente uma pasta:

```powershell
.\.venv\Scripts\python.exe .\gerenciar_modelos.py validar --pasta microsservico_oferta
```

O modelo em elaboração tem prioridade; sem ele, é selecionada a baseline de
maior versão numérica. Empates suspendem a seleção e são apontados no
inventário. A última baseline é mantida separadamente para comparação
histórica. O estado local guarda os catálogos lidos e os hashes SHA-256; se
uma pasta não puder ser sincronizada ou lida, seu último catálogo válido é
preservado. A consulta ao PostgreSQL usa `pgpass.conf` via `psql` e somente
lê metadados em transação `READ ONLY`.

O Owner `em_elaboracao` (configurável pela lista `owners_em_elaboracao` em
`config_local/modelos.json`) mantém tabelas e colunas no inventário e nas
regras de governança, mas fora das divergências e dos indicadores de
implantação/conformidade consolidados e da cobertura obrigatória de auditoria.
As pendências de governança e as referências de tabelas consolidadas a tabelas
em elaboração são apresentadas separadamente na aba **Em elaboração**. Mudanças
de Owner são comparadas pelo ObjectID da tabela, sem perder o ObjectID original
do objeto.

## Nomenclatura Name e Code

O `Name` mantém os termos de negócio por extenso e o prefixo técnico; não
possui limite de 30 caracteres. O `Code` pode usar termos completos ou
abreviações oficiais do glossário, preserva o prefixo técnico correspondente
e tem limite de 30 caracteres, validado por AD001 (tabelas) e AD002 (colunas).
AD003 e AD004 verificam os prefixos de `Name` e `Code` para tabelas e colunas.
Os prefixos de coluna em `padroes.json` devem corresponder às chaves de
`tipos_por_prefixo` em `config_local/prefixos.json`; a validação confere essa
consistência antes de acessar o PostgreSQL. `transaction_id` é a única exceção
de nomenclatura, restrita à tabela `tb_auditoria_transacao`, aos schemas de
auditoria configurados e ao tipo UUID. Usos fora desse contexto geram AD028.

AD025 verifica somente se `Name` e `Code` representam a mesma sequência
semântica. Abreviações oficiais são aceitas mesmo quando o `Name` completo
caberia no limite; termos não reconhecidos ou abreviações não autorizadas geram
AD026 para análise, não uma conclusão automática de divergência semântica.
Sugestões usam somente formas oficiais do glossário. Os valores de `Name` e
`Code` nunca são alterados pela validação. Em futura integração com Power BI,
`Name` deve ser a fonte da nomenclatura amigável.

## Comparação e análise dos modelos

O fluxo centralizado seleciona os PDMs oficiais a partir de
`config_local/modelos.json`; não depende de arquivos PDM nem de catálogos
estáticos em `modelos/`. Para comparar todos os modelos selecionados com o
PostgreSQL, incluindo as comparações de baseline:

```powershell
.\.venv\Scripts\python.exe .\gerenciar_modelos.py validar
```

Para validar uma única pasta:

```powershell
.\.venv\Scripts\python.exe .\gerenciar_modelos.py validar --pasta microsservico_oferta
```

Para executar somente as regras de governança, sem consultar PostgreSQL:

```powershell
.\.venv\Scripts\python.exe .\gerenciar_modelos.py validar --somente-governanca
```

`validar_pdm.py` permanece como adaptador para essa validação offline.
`comparar_modelo.py` também permanece como adaptador para o comando
centralizado; ambos aceitam `--pasta`. Uma baseline JSON aprovada pode ser
informada com `--baseline`, desde que esteja em `config_local/` e seja usada
com uma única pasta.

A extração PostgreSQL consulta somente `pg_catalog`, inicia uma transação
`READ ONLY` e não lê dados de negócio nem altera o banco. O `psql` usa a
autenticação local configurada (por exemplo, `pgpass.conf`); o programa não lê
nem exibe o arquivo de senha. Caracteres inválidos para XML são removidos
apenas da cópia em memória; o PDM não é reescrito.

Catálogos operacionais e configurações permanecem em `config_local/`.
Relatórios Excel e JSON são gerados em `relatorios/`, sem versionamento.

## Comparação estrutural detalhada

Para gerar os diffs baseline–PostgreSQL, elaboração–PostgreSQL e
baseline–elaboração da Oferta em JSON e CSV:

```powershell
.\.venv\Scripts\python.exe .\gerenciar_modelos.py comparar-estrutural --pasta microsservico_oferta
```

Sem `--pasta`, o comando processa os microsserviços configurados. Quando não
há modelo em elaboração, as modalidades que dependem dele são registradas como
`NAO_APLICA`. O Owner `em_elaboracao` permanece em inventário separado e não
gera divergências de implantação. Propriedades sem metadados suficientes são
classificadas como `NAO_AVALIADA`; propriedades fora de contexto são
`NAO_APLICAVEL`. Comentários originais são preservados: diferenças apenas de
espaçamento são `DIFERENCA_FORMATACAO`, separadas das divergências
documentais. Para `NUMERIC`/`DECIMAL` do PowerDesigner, `Length` representa
precisão total e `Precision` representa escala decimal; definições conflitantes
com o `DataType` completo permanecem não avaliadas.

A classificação configurável dos schemas fica em
`config_local/classificacao_schemas.json`. As categorias aceitas são
`negocio`, `sincronizacao`, `auditoria`, `em_elaboracao` e
`nao_classificado`. A classificação organiza os resultados e não remove
tabelas da comparação.

Para inspecionar dependências de uma tabela do modelo selecionado:

```powershell
.\.venv\Scripts\python.exe -m componentes.impacto --pasta microsservico_oferta --tabela tb_oferta
```

O interpretador PowerDesigner também pode ser executado por pasta, usando o
mesmo catálogo selecionado pelo gerenciador:

```powershell
.\.venv\Scripts\python.exe -m interpretadores.powerdesigner --pasta microsservico_oferta
```

## Testes

Os testes sintéticos usam `unittest`, incluído no Python:

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
```
