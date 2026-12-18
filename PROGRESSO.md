# Progresso do Assistente AD

Registre cada entrega acima da anterior. Inclua data, objetivo, mudanças, verificação, limitações e próxima ação.

## 17/12/2026 • Catálogo de conhecimento — diagnóstico funcional

- Comando catalogar para os modelos de negócio selecionados. Curso V6, Instituição V43, Oferta V6 e Usuário V20 somam 306 tabelas. Os quatro PDMs de auditoria estão fora do recorte. Replicação e elaboração são campos independentes da função.
- Primeira execução com 112 de negócio, 80 candidatas a domínio, 69 associativas, 26 históricas, cinco de configuração, cinco técnicas, quatro de log, nenhuma de auditoria e cinco sem classificação. Das 80 candidatas, 64 têm confiança alta e 16 média. Há listas ou exemplos documentados em 76. As 61 possíveis réplicas incluem 58 origens sugeridas. Foram identificadas 13 estruturas em elaboração.
- Gerados JSON e Excel com resumo, domínios, tabelas, valores documentados e dependências. O catálogo completo e a configuração de decisões permanecem locais. Chaves conferidas entre JSON, Excel, decisões e estado. A simulação da execução seguinte manteve 306 pendências. 93 testes aprovados. Hash do painel inalterado. Nenhuma leitura de registros de negócio.
- A AD deve revisar as sugestões, incluindo colunas descritivas inferidas por código, vínculos de origem e os casos sem documentação. Somente depois da confirmação será avaliada a extração dos valores cadastrados.

## 17/12/2026 • Endereço local fixo do painel

- O comando comparar-estrutural passou a publicar painel.html no fim de uma execução bem-sucedida. A publicação conserva os históricos, mantém o último arquivo válido em caso de falha e aceita --abrir-painel.
- Validação de Oferta em 17/12/2026 às 19h51 de Brasília, com DSV local somente leitura. A cópia fixa coincidiu byte a byte com o HTML histórico. No Chrome offline, conferidas a data, as cinco abas, os totais e filtros, o detalhe SQL de matrícula e o inventário de elaboração. Os indicadores permaneceram iguais aos da execução anterior.
- Suíte com 86 testes aprovados, incluindo lote incompleto, falha de substituição, HTML truncado, histórico e outra pasta sem dados legados. A chamada ao navegador padrão foi simulada nos testes para não abrir uma janela no desktop.
- A seleção da visão principal está isolada em componentes/publicacao.py. O endereço fixo exibe um modelo por vez. A navegação consolidada entre modelos continua pendente.

## 17/12/2026 • Finalidades, geração automática e apresentação por objeto

- Integração dos cinco perfis ao comparador estrutural, exceções por tabela, validação de replicação parcial e governança de geração. A modalidade de implantação continua independente. A configuração local não declara réplicas em Oferta. Cobertura de replicação e exceções de auditoria verificadas com dados sintéticos.
- JSON, CSV e painel individualizam restrições e índices. Conferidos quatro CHECKs no PDM V6 e três no DSV para dbmsmatricula.tb_matricula. Apenas ck03_condicao_migratoria está ausente no DSV. A apresentação inicial omite formatação e não aplicáveis, com filtros explícitos, indicadores e detalhes SQL.
- Comparativo com a execução anterior às mudanças. V5 × DSV passou de 39 para 32 estruturais, V6 × DSV de 41 para 34, V5 × V6 permaneceu em 12. Na V6 foram consolidados cinco defaults de sequência, CHECK passou de seis grupos divergentes para três ocorrências e FK de quatro grupos para cinco ocorrências. Permaneceram 97 documentais, 309 de formatação e 578 não aplicáveis nas comparações com DSV. As 11 não avaliadas passaram a 13 por individualização de sete índices em cinco tabelas, além das seis CHECKs pendentes. Entre versões, as não avaliadas passaram de 12 para 14.
- 81 testes aprovados. Verificados no Chrome filtros, indicadores, navegação e detalhe SQL da matrícula. Motivos vazios na V6 × DSV passaram de 447 para zero. Nenhuma alteração em PDM ou no banco.
- Próxima ação da AD: confirmar perfis e campos recebidos, identificadores técnicos e exceções antes de aplicar as políticas às réplicas reais. Confirmar CHECKs incompletas e unicidade de índices.

## 17/12/2026 • Métodos de acesso dos índices de Oferta

- Comparação de 18h45 com o DSV local em leitura. Na V6, o XML identifica PostgreSQL pelo DBMS/Shortcut. Dos 45 índices, dez têm PhysicalOptions (nove WHERE e um NULLS NOT DISTINCT). Nenhum especifica o método. Os ExtendedAttributesText PostgreSQL observados pertencem a User e indicam Schema. As opções de pacote examinadas não definem método. O perfil do PDM não determina a versão instalada.
- V6 × DSV: as 36 linhas não avaliadas por tabela correspondem a 41 pares com método igual, um com nomes diferentes. Os três índices em elaboração ficam fora da implantação. O índice uk01_usuario não tem par explícito comparável e permanece não aplicável. Das 47 linhas não avaliadas restam 11, seis de CHECK e cinco de definições de índice. A inferência não preenche unicidade.
- V5 × DSV passou de 47 para 11 não avaliadas e V5 × V6 de 49 para 12. Nenhuma nova divergência de método. As quantidades de divergências estruturais permanecem 39, 41 e 12, respectivamente para V5 × DSV, V6 × DSV e V5 × V6.
- 71 testes aprovados. Conferidas 2.690 linhas de diferenças no JSON e CSV e reproduzidas as modalidades e diferenças em memória com hashes dos PDMs inalterados. Casos de métodos explícitos e atributos estendidos de índice são sintéticos. Próximo passo: obter evidências para unicidade e CHECK pendentes.

## 17/12/2026 • Cobertura e expansão do piloto

- Execução local das 18h28 em modo de leitura do DSV. Os oito modelos geraram JSON e CSV. Conferidas a quantidade de linhas e as chaves de comparação nos oito pares. Todos os schemas físicos mapeados foram encontrados e classificados. Sem Owner pendente. O schema dbmsinstituicao aparece na auditoria e no modelo de negócio. O consolidado considera a união das tabelas por fonte, mantendo os detalhes individuais.
- Baseline × DSV em oito modelos, 616 linhas estruturais e 486 objetos distintos no consolidado. Elaboração × DSV em três modelos, 119 linhas e 111 objetos. Baseline × elaboração nesses três, 36 linhas e 36 objetos. Não somar modalidades. CHECK e índices podem representar conjuntos por tabela.
- Oferta manteve as mesmas chaves e classificações da execução das 16h34. Na V6 × DSV, sete colunas têm diferenças de geração ou DEFAULT. Cinco têm as duas propriedades afetadas pela sequência no DSV. Quatro indicam nenhuma geração no PDM e uma indica identity. Confirmar a intenção com AD, inclusive nas tabelas sincronizadas.
- Permanecem 47 linhas não avaliadas na V6 × DSV, com 36 métodos de índice, seis conjuntos de CHECK e cinco de índices. Agora o leitor sinaliza índices parcialmente resolvidos e o comparador reconhece métodos USING explícitos. Não inferir unicidade ou método de opções omitidas.
- 65 testes aprovados, incluindo obrigatoriedade, referências parciais, CHECK, métodos, compartilhamento e retenção. No Chrome, conferidos os 15 indicadores, filtros e abas. A simulação de manter duas execuções por modelo apontou oito arquivos e 26.773.853 bytes. Nenhuma exclusão ou política automática.
- Próxima ação: validar as pendências com AD e iniciar a rastreabilidade de HU e RNG quando solicitado.

## 17/12/2026 • Painel estrutural de Oferta

- Integração ao comando comparar-estrutural. O HTML usa o JSON da mesma execução e acrescenta uma aba ao template aprovado, preservando as quatro consultas originais e a exportação Excel. Os dados históricos do template permanecem separados da nova aba.
- Na execução de referência das 16h34, o Chrome confirmou os 15 indicadores da tabela abaixo e os filtros combinados de schema, tabela, coluna e classificação nas três modalidades. A consulta separada listou 11 tabelas e 42 colunas em elaboração. A navegação pelas cinco abas foi verificada.
- Suíte local com 60 testes aprovados, incluindo ausência de baseline ou elaboração, falha simulada de conexão, inconsistência de indicadores e incorporação segura do JSON. Nenhuma nova consulta ao DSV. A exportação Excel e a carga manual de PDM ainda dependem de conferência funcional pela equipe.
- Próxima ação prevista na etapa 2: revisar geração e DEFAULT, CHECK e índices incompletos antes de expandir o piloto.

## 17/12/2026 • Referência para retomada do piloto de Oferta

Consolidação dos relatórios fornecidos pela equipe. A execução de referência foi gerada às 16h34, identificador 20261217_163459_357990. A anterior foi 20261217_152116_710576. Os pares JSON e CSV representam os mesmos dados dentro de cada execução.

O inventário registrou oito modelos lidos com sucesso, 456 tabelas e 3.977 colunas somadas por modelo. A Oferta V6 tem 85 tabelas e 596 colunas, incluindo 11 tabelas em elaboração. A baseline de Oferta é a V5.

| Comparação | Estruturais | Documentais | Formatação | Não avaliadas | Não aplicáveis |
|---|---:|---:|---:|---:|---:|
| V5 × DSV | 39 | 97 | 309 | 47 | 578 |
| V6 × DSV | 41 | 97 | 309 | 47 | 578 |
| V5 × V6 | 12 | 0 | 0 | 49 | 596 |

Na V6 × DSV saíram oito falsos positivos de precisão e entraram quatro diferenças de geração. O total estrutural passou de 45 para 41. As 47 propriedades não avaliadas correspondem a 36 métodos de índice, 6 definições de CHECK e 5 definições de índice. As 309 ocorrências de formatação ficaram separadas das 97 documentais.

O relatório de implementação anterior aos últimos ajustes indicava 51 testes aprovados. A suíte posterior aos ajustes ainda precisa de confirmação local. O inventário de oito modelos não comprova que os oito passaram por comparação estrutural.

**Próxima ação** — Conferir o estado local, localizar o template aprovado e validar a integração do painel com o JSON. Consultar ROADMAP.md antes de iniciar a implementação.
