# Roteiro do Assistente AD

## 1. Integrar o comparador ao painel de Oferta

- [ ] Localizar o HTML aprovado e identificar como os dados são carregados. Preservar o visual, a navegação e as funcionalidades existentes.
- [ ] Consumir os relatórios gerados sem fixar datas, versões ou contagens no código. Mostrar a origem e a data de cada execução.
- [ ] Permitir selecionar a modalidade e filtrar por schema, categoria, tabela, coluna, objeto, propriedade e classificação.
- [ ] Exibir os valores originais das três fontes lado a lado, com o motivo da classificação. Diferenciar ausente, nulo e não avaliado.
- [ ] Conferir totais e filtros com o JSON da mesma execução. Testar ausência de baseline, de modelo em elaboração e de conexão. Não representar falha de leitura como zero divergências.

## 2. Aumentar a cobertura e expandir o piloto

- [ ] Revisar as cinco ocorrências de geração e a sobreposição com DEFAULT. Verificar CHECK e índices incompletos e testar colunas opcionais e obrigatórias.
- [ ] Validar o mapeamento de schemas por modelo e expandir para os demais microsserviços e auditorias. Evitar dupla contagem de objetos compartilhados.
- [ ] Avaliar retenção dos relatórios com prévia dos arquivos afetados. Ainda não há política automática aprovada.

## 3. Rastrear requisitos e impactos

- [ ] Relacionar HU, critério de aceitação, RNG, campo de tela, schema, tabela, coluna e campo de exportação. Guardar a evidência e a versão da fonte.
- [ ] Distinguir validação da aplicação, integridade do banco e regras dependentes de decisão. Testar com carga horária semipresencial e transferência interna de matrícula.
- [ ] Permitir busca nos dois sentidos, da HU até os objetos e do objeto até as funcionalidades impactadas.
