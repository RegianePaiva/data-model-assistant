# Roteiro do Assistente AD

## 1. Integrar o comparador ao painel de Oferta

- [x] Localizar o HTML aprovado e identificar como os dados são carregados. Preservar o visual, a navegação e as funcionalidades existentes.
- [x] Consumir os relatórios gerados sem fixar datas, versões ou contagens no código. Mostrar a origem e a data de cada execução.
- [x] Permitir selecionar a modalidade e filtrar por schema, categoria, tabela, coluna, objeto, propriedade e classificação.
- [x] Exibir os valores originais das três fontes lado a lado, com o motivo da classificação. Diferenciar ausente, nulo e não avaliado.
- [x] Conferir totais e filtros com o JSON da mesma execução. Testar ausência de baseline, de modelo em elaboração e de conexão. Não representar falha de leitura como zero divergências.

## 2. Aumentar a cobertura e expandir o piloto

- [x] Revisar as cinco ocorrências de geração e a sobreposição com DEFAULT. Verificar CHECK e índices incompletos e testar colunas opcionais e obrigatórias.
- [x] Validar o mapeamento de schemas por modelo e expandir para os demais microsserviços e auditorias. Evitar dupla contagem de objetos compartilhados.
- [x] Avaliar retenção dos relatórios com prévia dos arquivos afetados. Ainda não há política automática aprovada.

### Validação por finalidade e revisão do painel

- [x] Separar origem × réplica da implantação e validar geração de identificadores conforme o perfil.
- [x] Individualizar constraints, comparar CHECKs pela expressão e validar o caso de matrícula.
- [x] Exibir SQL legível, motivos e indicadores filtrados. Deixar formatação e não aplicáveis sob demanda.
- [ ] AD confirmar os mapeamentos de replicação e auditoria no ambiente local.

### Acesso ao painel

- [x] Publicar o último painel válido em endereço local fixo, com histórico, data e hora e abertura opcional pelo navegador.
- [ ] Consolidar a navegação de todos os microsserviços no painel em uma etapa futura.

## Catálogo de conhecimento — etapa 1

- [x] Diagnosticar as tabelas dos quatro modelos de negócio e separar função, replicação e elaboração.
- [x] Identificar candidatas a domínio, conceitos, colunas, exemplos documentados, consumidoras e possíveis origens.
- [x] Preservar decisões da AD, catálogo completo e revisão incremental em JSON e Excel. Reservar vínculos com HU, RNG, glossário e dependências.
- [ ] AD revisar as sugestões e confirmar os domínios e seus campos.
- [ ] Após confirmação, planejar a leitura dos valores cadastrados nos domínios aprovados.

## 3. Rastrear requisitos e impactos

- [ ] Relacionar HU, critério de aceitação, RNG, campo de tela, schema, tabela, coluna e campo de exportação. Guardar a evidência e a versão da fonte.
- [ ] Distinguir validação da aplicação, integridade do banco e regras dependentes de decisão. Testar com carga horária semipresencial e transferência interna de matrícula.
- [ ] Permitir busca nos dois sentidos, da HU até os objetos e do objeto até as funcionalidades impactadas.
