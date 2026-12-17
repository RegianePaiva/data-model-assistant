# Assistente AD • Instruções para o Codex

Trabalhe em português do Brasil. Ao iniciar uma tarefa, leia CONTEXTO.md e a entrada mais recente de PROGRESSO.md na raiz. Consulte DECISOES.md para regras de comparação e ROADMAP.md para prioridades. Em caso de divergência, confira o código, os testes e a execução atual. Registre o que mudou. Os números históricos servem para conferência, nunca como metas fixas.

## Antes de editar

- Confira o estado do Git e preserve alterações locais, inclusive as do Copilot. Verifique o README e a ajuda do comando relevante. Reutilize o fluxo de gerenciar_modelos.py e os interpretadores existentes.
- Restrinja a tarefa ao pedido atual. O roteiro registra planos futuros. Não execute todas as etapas por iniciativa própria.
- Preserve os PDMs originais. Trate caracteres inválidos apenas em memória. Use a cópia local do DSV em modo somente leitura para consultar metadados. Se a conexão falhar, informe o limite da verificação. Não substitua a base por produção.
- Mantenha credenciais, dados pessoais, caminhos privados, dumps e relatórios locais fora dos documentos e do versionamento. Não faça commit, push ou publicação sem pedido explícito.

## Ao concluir uma implementação

1. Execute testes pertinentes e a suíte disponível. Confira os efeitos sobre os resultados anteriores, inclusive o que deixou de aparecer. Se algo não puder ser testado, explique o motivo.
2. Atualize PROGRESSO.md na mesma entrega, com a entrada mais recente no início. Informe data, objetivo, alterações, evidências, limitações e próximo passo. Não registre testes que não executou como se fossem desta sessão.
3. Atualize ROADMAP.md quando houver mudança de etapa, DECISOES.md quando uma decisão for confirmada e CONTEXTO.md quando o funcionamento mudar. Para consultas sem alteração, mantenha os arquivos intactos.
4. Resuma o que mudou, como verificar e o que ainda depende de validação da Administração de Dados.
