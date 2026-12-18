# Contexto do Assistente AD

O projeto local data-model-assistant auxilia a Administração de Dados do SISTEC na comparação dos modelos físicos SAP PowerDesigner com os metadados PostgreSQL de uma cópia do ambiente DSV. A equipe precisa localizar diferenças por objeto, decidir se uma mudança é esperada e, futuramente, rastreá-la até uma história de usuário (HU) ou regra de negócio (RNG).

## Catálogo de conhecimento

Use `.\.venv\Scripts\python.exe -B .\gerenciar_modelos.py catalogar` para revisar as tabelas dos modelos configurados na categoria negocio. A seleção usa o mesmo inventário de versões em memória. Uma falha de leitura ou seleção interrompe a revisão para evitar ausências artificiais. Não há consulta ao PostgreSQL ou publicação de HTML nesse fluxo.

O relatório JSON e a planilha em relatorios incluem novidades, mudanças, ausências e pendências. Use `--completo` para incluir as confirmadas sem mudança. O JSON lista os registros em tabelas e suas chaves em candidatas_dominio. O estado completo em `config_local/catalogo_conhecimento.json` preserva inferências, ajustes e ausências. A identidade usa microsserviço e ObjectID, com schema e tabela apenas quando não há ObjectID.

### Revisão pela Administração de Dados

1. Localize a chave AD da linha da planilha em `config_local/decisoes_conhecimento.json`. Mantenha a chave e a referência. Edite o JSON de decisões, não o relatório gerado.
2. Para confirmar, copie a sugestão em `ajustes.classificacao` ou informe a correção e defina `confirmada` como verdadeiro. Os ajustes já prevalecem enquanto a confirmação estiver pendente. Exemplo fictício do conteúdo de uma entrada:

```json
{
  "referencia": "cadastro.tb_tipo",
  "confirmada": true,
  "ajustes": {
    "classificacao": "DOMINIO",
    "conceito": "Tipo de atendimento",
    "identificadores": ["id_tipo"],
    "descritiva": "nm_tipo",
    "ativo": "fl_ativo",
    "replicacao": "NAO",
    "em_elaboracao": false,
    "observacao": "Classificação revista pela AD",
    "hus": [], "rngs": [], "glossario": [], "dependencias_funcionais": []
  }
}
```

3. Preencha apenas o que deseja substituir. São aceitos também `origem_possivel` (schema.tabela) e `valores_documentados` (lista de textos). Para confirmar réplica use SIM ou NAO. A confiança e a justificativa referem-se à sugestão automática. Uma alteração de evidência reaparece mesmo com classificação confirmada, preservando a decisão.
4. Execute novamente o comando. Mantenha catálogo e decisões locais juntos. Possível origem exige uma correspondência única em outro serviço com mesmo código, mesma PK e atributos em comum, ou configuração explícita. SEM_EVIDENCIA não certifica ausência de replicação. Consumidoras refletem apenas FKs diretas declaradas. Exemplos não constituem lista oficial de valores cadastrados.

## Acesso local permanente

Abra [o painel local](relatorios/painel.html) diretamente pelo navegador e salve o endereço nos favoritos. O HTML incorpora os dados e funciona sem servidor. Se a aba já estiver aberta, atualize-a com F5. Confira a última atualização em horário de Brasília e o nome do JSON na aba Comparação estrutural.

Para regenerar e abrir no navegador padrão, execute na raiz do projeto:

```powershell
.\.venv\Scripts\python.exe -B .\gerenciar_modelos.py comparar-estrutural --pasta microsservico_oferta --abrir-painel
```

Sem `--abrir-painel`, a publicação também ocorre. A pasta de relatórios configurada recebe uma cópia fixa do HTML histórico. Em lote, o primeiro modelo com painel configurado em `paineis.json` tem prioridade. Se nenhum estiver configurado, usa-se o primeiro resultado. A execução de outra pasta isolada exibe apenas a visão estrutural dessa pasta, sem os dados legados de Oferta. A consolidação interativa de vários modelos fica para uma etapa futura.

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

## Comparação em lote e prévia de retenção

Execute `gerenciar_modelos.py comparar-estrutural` sem pasta para comparar todos os modelos e gerar o consolidado estrutural. Consulte os modelos não processados, os schemas por fonte e os objetos distintos por modalidade. O consolidado evita contar como ausente uma tabela do banco presente em outro modelo do mesmo schema e da mesma fonte. Os relatórios individuais conservam seu escopo original.

O resumo por modalidade agrupa geração, modo e DEFAULT por coluna. Os indicadores do painel continuam contando linhas. A consulta `gerenciar_modelos.py previa-retencao --manter 2` simula manter as duas execuções mais recentes por modelo, agrupando JSON, CSV e HTML estruturais. Não exclui arquivos e não inclui consolidados, inventários ou relatórios de governança.

## Evidências dos métodos de índice

O JSON registra em `modalidades.<modalidade>.auditoria_metodos_indices` os pares avaliados individualmente, inclusive iguais. Consulte `fontes` para verificar nome, colunas ordenadas, predicado normalizado, unicidade, opções físicas, método original, método efetivo e origem. A correspondência precisa ser unívoca nos dois sentidos. O nome pode desempatar composições compatíveis. O método não participa da identificação.

Somente o leitor XML infere `btree` com origem `PADRAO_POSTGRESQL` quando o SGBD está identificado e as opções lidas permitem confirmar a omissão. A regra segue a [documentação de CREATE INDEX](https://www.postgresql.org/docs/17/sql-createindex.html). O valor original continua nulo. Opções não reconhecidas, incompletas ou conflitantes impedem a inferência. Releia os PDMs para atualizar catálogos antigos. Os índices associados a constraints seguem o escopo do comparador existente.

## Perfis de validação

Use `perfis.exemplo.json` como referência para complementar o JSON de classificação de schemas. O comando aceita `--classificacao-schemas`. As chaves antigas sincronizacao e nao_classificado correspondem a REPLICACAO e NAO_CLASSIFICADA. As opções de `tabelas` substituem as do perfil para aquela tabela. O arquivo `paineis.json` associa a pasta ao template aprovado.

Em uma réplica, `origem` identifica schema.tabela no mesmo catálogo PostgreSQL e `campos` mapeia coluna de origem para destino. Somente os campos declarados e os de `tecnicos` (nome e tipo esperado) são exigidos. A compatibilidade é conservadora, por família física e dimensões iguais. Em `identificadores`, informe os nomes recebidos no destino. Também são identificados os campos mapeados da PK de origem. Para auditoria, `copiados` contém os identificadores de negócio e `ids_tecnicos` as chaves próprias. `permitir_geracao` é uma lista de exceções por coluna. A configuração de exemplo usa nomes fictícios.

Escolha Origem × réplica para conferir o mapeamento ou Governança de geração para verificar as fontes lado a lado. As comparações físicas continuam disponíveis e podem ser filtradas por finalidade. A tela inicial usa a opção Principais. Selecione Todas para incluir formatação e não aplicáveis. O detalhe de geração apresenta o DEFAULT associado quando consolidado.

## Onde investigar

- gerenciar_modelos.py coordena a seleção dos modelos e os comandos. O comando validar é distinto do comando de comparação estrutural.
- interpretadores/powerdesigner.py e interpretadores/postgresql.py tratam as origens. Localize comparacao_estrutural.py para verificar as regras e o formato das saídas.
- O piloto estrutural abrange Curso, Instituição, Oferta e Usuário e seus quatro modelos de auditoria. As modalidades dependem das fontes disponíveis em cada pasta.
- O modelo de Oferta reúne dbmsoferta, dbmsmatricula, dbmsoferta_curso, dbmsoferta_instituicao, dbmsoferta_usuario e em_elaboracao. Confira o Owner de cada objeto. Auditoria de Oferta possui modelo separado.
- Para Oferta, o comando comparar-estrutural gera JSON, CSV e HTML com o mesmo identificador em relatorios. O gerador requer o template local templates/painel-oferta.html, mantido fora do Git por incorporar metadados internos. Preserve esse arquivo ao configurar outro ambiente.
- Abra o HTML gerado na aba Comparação estrutural para consultar a execução indicada. As quatro abas originais usam os dados históricos incorporados ao template e a carga manual de PDM continua restrita ao fluxo original. A consulta Em elaboração dentro da aba estrutural usa o inventário do JSON.
