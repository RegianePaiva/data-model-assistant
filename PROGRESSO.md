# Progresso do Assistente AD

Registre cada entrega acima da anterior. Inclua data, objetivo, mudanças, verificação, limitações e próxima ação.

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
