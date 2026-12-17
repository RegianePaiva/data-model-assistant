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
- Manter o painel aprovado e separar diferenças estruturais, documentais e de formatação. Exibir a modalidade e a unidade de contagem. Uma linha de comparação de definições pode reunir várias constraints.
- Tratar possíveis renomeações como hipóteses para revisão. Exemplo observado em Oferta é o par nm_edicao_cnct e nm_edicao_cntc.

## Questões abertas

Confirmar a geração dos identificadores em tabelas sincronizadas, o significado de propriedades XML omitidas e a cobertura dos métodos de índice e CHECK. Não definir correções de DDL apenas com base no relatório.
