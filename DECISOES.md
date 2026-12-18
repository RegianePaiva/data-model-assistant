# Decisões de comparação

## Versões e escopo

- Priorizar o modelo em elaboração. Na ausência dele, selecionar a baseline de maior versão. Não simular uma segunda versão quando ela não existir.
- Separar baseline × DSV, elaboração × DSV e baseline × elaboração. A última mostra evolução do modelo. Confirmar a versão implantada antes de atribuir uma diferença a falha de implantação.
- Identificar objetos pelo schema resolvido a partir do Owner, tabela e coluna ou objeto. Preservar referências entre schemas e a ordem das colunas nas chaves compostas. Sinalizar Owner não resolvido.
- Exibir em_elaboracao em grupo próprio, fora da contagem de pendências de implantação. Manter estruturas técnicas e de sincronização visíveis. Classificar por configuração ou evidência. Não deduzir a finalidade apenas pelo prefixo.

## Comparação e apresentação

- Para NUMERIC(5,2), comparar precisão 5 e escala 2. No XML observado, Length representa a precisão total e Precision representa a escala. Conferir o DataType completo e tratar metadados contraditórios como pendência.
- Preservar comentários originais. Para comparar, normalizar espaços, tabulações e quebras de linha. Isolar formatação de conteúdo. Manter acentos, pontuação e ordem dos domínios.
- Distinguir tipo físico, geração, modo de geração e DEFAULT. Uma sequence pode aparecer em mais de uma propriedade. Mostrar os detalhes e identificar o objeto afetado sem somar causas como se fossem independentes.
- Reservar NAO_APLICAVEL para propriedades comprovadamente sem aplicação e NAO_AVALIADA para evidência insuficiente. Ausência no relatório de diferenças, por si só, não comprova conformidade.
- Manter o painel aprovado e separar diferenças estruturais, documentais e de formatação. Exibir a modalidade e a unidade de contagem. Registrar uma restrição ou índice por ocorrência, com nome, colunas, SQL e motivo.
- Tratar possíveis renomeações como hipóteses para revisão. Exemplo observado em Oferta é o par nm_edicao_cnct e nm_edicao_cntc.

## Finalidade e geração

- Classificar pelo schema configurado e aplicar exceções por schema.tabela. Não deduzir replicação pelos nomes. O Owner em elaboração permanece fora da implantação.
- Comparar origem e réplica no catálogo PostgreSQL local usando somente campos mapeados e técnicos configurados. Ausência de mapeamento deixa a cobertura pendente. Preservar separadamente a comparação física de cada versão do PDM contra o DSV.
- Verificar geração indevida em identificadores recebidos, FKs e identificadores de negócio copiados para auditoria. Respeitar os identificadores técnicos próprios e as exceções declaradas. Comparar a família física separadamente da geração. Quando a única diferença de DEFAULT decorre da sequência, guardar a expressão junto à geração e contar uma vez.
- Parear primeiro pela definição normalizada, consumindo cada ocorrência uma vez. Usar o nome como segundo critério. Para CHECK, o local da declaração no PDM não compõe a identidade. A normalização SQL cobre as equivalências suportadas pelo interpretador e não constitui prova geral de equivalência lógica.
- Preservar a expressão original e restringir a árvore sintática ao processamento. Não deduzir unicidade de índices quando o XML a omite. Apenas inferir o método padrão BTREE com PostgreSQL confirmado e opções interpretáveis.

## Publicação local

Manter o histórico por execução e publicar `painel.html` somente após o sucesso de todas as pastas solicitadas e da consolidação do lote, quando aplicável. Escrever o temporário na mesma pasta e substituí-lo atomicamente no destino. Em caso de falha, preservar a versão anterior. A abertura opcional do navegador ocorre depois da publicação. Falha de abertura não invalida o HTML gerado.

## Questões abertas

Confirmar a geração dos identificadores em tabelas sincronizadas, o significado de propriedades XML omitidas e a cobertura dos métodos de índice e CHECK. Não definir correções de DDL apenas com base no relatório.
