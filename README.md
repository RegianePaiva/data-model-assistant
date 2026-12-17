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

## Comparação PDM–PostgreSQL

No Windows, execute na raiz do projeto:

```powershell
.\.venv\Scripts\python.exe .\comparar_modelo.py
```

Por padrão, o comando lê
`modelos\mfd_sistec_oferta_pgsql_v6_em_elaboracao.pdm` e conecta ao PostgreSQL
local usando `localhost:5432`, banco `postgres` e usuário `assistente_ad`.
O cliente `psql` usa a autenticação local configurada pelo PostgreSQL
(por exemplo, `pgpass.conf`); o programa não lê nem exibe o arquivo de senha.

A extração consulta apenas `pg_catalog`, inicia uma transação
`READ ONLY` e não lê dados de negócio nem modifica o banco. Caracteres
inválidos para XML são removidos apenas da cópia em memória; o PDM não é
reescrito.

Os artefatos são gerados localmente em `modelos\catalogo_banco.json` e
`relatorios\comparacao_<data-hora>.xlsx`. Esses caminhos e as configurações
locais são ignorados pelo Git. O relatório consolida inventário, divergências,
comentários, baseline, governança, dependências, sugestões e avisos.

Para selecionar outro modelo:

```powershell
.\.venv\Scripts\python.exe .\comparar_modelo.py --pdm .\caminho\modelo.pdm
```

O caminho de baseline padrão é independente por modelo:
`modelos\baselines\<nome-do-pdm>.json`. A baseline nunca é criada nem
substituída automaticamente. Também é possível informar uma baseline aprovada
explicitamente com `--baseline`.

## Testes

Os testes sintéticos usam `unittest`, incluído no Python:

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
```
