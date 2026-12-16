# Arquitetura Técnica da FinanceirAne

Este documento descreve a arquitetura atual da FinanceirAne, incluindo a persistência adicionada na Sprint 4. O plano de migração para `src/financeirane/` abaixo registra fases já realizadas e propostas futuras.

O objetivo é orientar a evolução técnica sem confundir infraestrutura implementada com funcionalidades já disponíveis no Telegram.

## Visão Geral

A FinanceirAne é um bot financeiro pessoal executado em Python. A interface atual é o Telegram, a interpretação de linguagem natural é feita pelo Gemini e a persistência atual é uma planilha do Google Sheets.

Fluxo principal de registro:

```text
Usuário no Telegram
        ↓
main.py
        ↓
financeirane.interfaces.telegram_bot
        ↓
financeirane.ai_service
        ↓
financeirane.domain.models + financeirane.domain.validators
        ↓
financeirane.sheets_service
        ↓
Google Sheets
```

Fluxo principal de consulta:

```text
Usuário no Telegram
        ↓
main.py
        ↓
financeirane.interfaces.telegram_bot
        ↓
financeirane.ai_service
        ↓
dict com intenção consultar, mês/ano ou especificação de período e filtros opcionais
        ↓
financeirane.domain.periodos_consulta (validação e limites inclusivos)
        ↓
financeirane.sheets_service
        ↓
Google Sheets
        ↓
resposta formatada para Telegram
```

Os fluxos acima usam somente a aba de movimentações realizadas. Os repositórios de `Compromissos` e `Receitas Previstas` existem no pacote, mas ainda não são chamados pela interface Telegram.

O contrato mensal (`mes`, `ano`) permanece válido. A extensão usa `periodo` para mês atual/anterior, ano atual/específico, intervalo `DD/MM/AAAA` ou últimos N dias. A IA identifica a intenção temporal, mas o Python valida datas e resolve limites inclusivos; períodos relativos recebem referência em `America/Bahia` (últimos N dias inclui hoje). Datas sem ano em intervalos e estruturas ambíguas são rejeitadas. O serviço consulta somente `Movimentações`, somando com `Decimal` e filtrando por tipo, categoria, forma de pagamento e conta/cartão. A oitava coluna ausente em linhas históricas não impede consultas gerais, mas exclui essas linhas do filtro por conta/cartão.

A interface detecta referências temporais conflitantes e pede um único período, sem executar consulta. A detecção é deliberadamente limitada a expressões relativas suportadas, intervalos numéricos, meses nomeados e construções de comparação comuns; não substitui um parser completo. Um intervalo explícito identificado no texto tem precedência, seguido por um período relativo inequívoco, e só então pela especificação da IA. Para respostas acima de 4096 unidades UTF-16, o serviço reduz apenas os detalhes exibidos; total, período, filtros, contagem de movimentações válidas e avisos permanecem. Estas mudanças da Sprint 5 estão em desenvolvimento e ainda não foram implantadas em produção.

## Pontos De Entrada

- `main.py`: entry point de compatibilidade para execução antiga.
- `financeirane.main.main()`: configura logging, cria o bot e inicia `infinity_polling()`.
- `financeirane.__main__`: delega para `financeirane.main.main()` para suportar `python -m financeirane`.
- `financeirane.interfaces.telegram_bot.criar_bot()`: conecta ao Google Sheets, cria `telebot.TeleBot` e registra handlers.
- `financeirane.interfaces.telegram_bot.registrar_handlers(bot, planilha)`: registra o handler que processa mensagens recebidas.

## Mapa De Módulos

```text
main.py
└── financeirane.main

financeirane.__main__
└── financeirane.main

financeirane.main
├── financeirane.logging_config
└── financeirane.interfaces.telegram_bot

financeirane.interfaces.telegram_bot
├── financeirane.ai_service
├── financeirane.config
├── financeirane.domain.models
├── financeirane.logging_config
├── financeirane.sheets_service
└── telebot

ai_service.py
└── financeirane.ai_service

financeirane.ai_service
├── financeirane.config
├── financeirane.domain.exceptions
├── financeirane.logging_config
├── financeirane.domain.models
├── financeirane.domain.validators
└── google-genai

sheets_service.py
└── financeirane.sheets_service

financeirane.sheets_service
├── financeirane.config
├── financeirane.logging_config
├── gspread
└── biblioteca padrão: calendar, datetime, decimal, logging, time

financeirane.domain.validators
├── financeirane.config
├── financeirane.domain.exceptions
├── financeirane.domain.models
└── datetime

financeirane.domain.compromissos / financeirane.domain.receitas_previstas
└── financeirane.domain.exceptions

financeirane.repositories.compromissos / financeirane.repositories.receitas_previstas
├── respectivo modelo de domínio
├── financeirane.domain.exceptions
└── biblioteca padrão: dataclasses, typing.Protocol, uuid

financeirane.repositories.compromissos_sheets / financeirane.repositories.receitas_previstas_sheets
├── respectivo modelo e contrato de repositório
├── financeirane.domain.exceptions
├── gspread
└── biblioteca padrão e requests.exceptions.Timeout

config.py
└── financeirane.config

financeirane.config
├── python-dotenv
├── os
└── logging

logging_config.py
└── financeirane.logging_config

financeirane.logging_config
├── logging
├── os
└── time.perf_counter
```

## Dependências Entre Módulos

- `main.py -> financeirane.main`: compatibilidade com o entry point antigo.
- `financeirane.__main__ -> financeirane.main`: suporte a `python -m financeirane`.
- `financeirane.main -> financeirane.logging_config`: configuração de logging.
- `financeirane.main -> financeirane.interfaces.telegram_bot`: criação do bot e registro da interface Telegram.
- `financeirane.interfaces.telegram_bot -> financeirane.config`: token, usuários autorizados e limite de mensagem.
- `financeirane.interfaces.telegram_bot -> financeirane.ai_service`: interpretação da mensagem.
- `financeirane.interfaces.telegram_bot -> financeirane.domain.models`: diferenciação entre registro e consulta.
- `financeirane.interfaces.telegram_bot -> financeirane.sheets_service`: persistência e consulta.
- `ai_service.py -> financeirane.ai_service`: wrapper temporário para a integração Gemini.
- `financeirane.ai_service -> financeirane.config`: chave Gemini e categorias permitidas.
- `financeirane.ai_service -> financeirane.domain.models`: criação de `RegistroFinanceiro`.
- `financeirane.ai_service -> financeirane.domain.validators`: validação do registro antes de sair do serviço de IA.
- `financeirane.ai_service -> financeirane.domain.exceptions`: erros de interpretação.
- `financeirane.ai_service -> financeirane.logging_config`: duração de operações.
- `sheets_service.py -> financeirane.sheets_service`: wrapper temporário para persistência e consulta.
- `financeirane.sheets_service -> financeirane.config`: credenciais, nome da planilha, categorias, tipos e limite de parcelas.
- `financeirane.sheets_service -> financeirane.logging_config`: duração de operações.
- `financeirane.domain.validators -> financeirane.config`: categorias, tipos e limite de parcelas.
- `financeirane.repositories.* -> financeirane.domain`: os contratos, repositórios em memória e adaptadores usam modelos e exceções do domínio; o domínio não importa `gspread`.
- `financeirane.repositories.*_sheets -> gspread`: acesso apenas às abas nomeadas `Compromissos` e `Receitas Previstas`.

Acoplamentos relevantes:

- `financeirane.ai_service` instancia `genai.Client` em nível de módulo.
- `financeirane.sheets_service` conhece diretamente `gspread` e o formato da planilha.
- `financeirane.interfaces.telegram_bot` orquestra Telegram, IA e Google Sheets no mesmo handler.
- `financeirane.domain.validators` depende de constantes de `financeirane.config`, mantendo temporariamente categorias e tipos na configuração.
- `financeirane.config` valida variáveis obrigatórias durante import.
- `ai_service.py`, `sheets_service.py`, `config.py`, `logging_config.py`, `models.py`, `validators.py` e `exceptions.py` na raiz são wrappers temporários de compatibilidade.

## Responsabilidades Atuais

| Módulo | Responsabilidade principal | Responsabilidades secundárias | Delimitação | Risco de manutenção |
| --- | --- | --- | --- | --- |
| `src/financeirane/main.py` | Entry point real do pacote | Configuração de logging e início do polling | Bem delimitado como composição mínima | Baixo |
| `main.py` | Compatibilidade de execução antiga | Delega para `financeirane.main` | Temporário e simples | Baixo |
| `src/financeirane/interfaces/telegram_bot.py` | Interface Telegram e orquestração do fluxo | Autorização, comandos, mensagens de erro, criação do bot | Melhor delimitado, mas ainda concentra caso de uso e interface | Médio |
| `src/financeirane/ai_service.py` | Interpretar mensagem com Gemini | Prompt, parsing JSON, criação e validação de `RegistroFinanceiro`, logs | Parcialmente delimitado; mistura integração externa e normalização de resposta | Médio |
| `src/financeirane/sheets_service.py` | Persistir e consultar Google Sheets | Retry, backoff, cálculo de parcelas, sanitização, formatação de resposta | Funcional, mas mistura repositório, regras financeiras e apresentação | Alto |
| `src/financeirane/domain/validators.py` | Validar regras de negócio | Uso de categorias/tipos configurados | Bem delimitado para o MVP, com dependência temporária de `financeirane.config` | Baixo |
| `src/financeirane/domain/models.py` | Modelo de domínio | Nenhuma relevante | Bem delimitado | Baixo |
| `src/financeirane/domain/compromissos.py` | Modelo imutável de obrigações a pagar | Transições de estado e cálculo determinístico de atraso | Independente de integrações | Baixo |
| `src/financeirane/domain/receitas_previstas.py` | Modelo imutável de valores esperados | Validação monetária, data e estado `prevista` | Independente de integrações | Baixo |
| `src/financeirane/repositories/compromissos.py` e `receitas_previstas.py` | Contratos `Protocol` e repositórios em memória | UUID fora dos modelos de domínio | Separados de Sheets | Baixo |
| `src/financeirane/repositories/compromissos_sheets.py` e `receitas_previstas_sheets.py` | Persistência em abas específicas do Sheets | Serialização, validação de leitura e reconciliação após timeout | Adaptadores de infraestrutura, ainda fora do fluxo Telegram | Médio |
| `src/financeirane/domain/exceptions.py` | Exceções customizadas | Nenhuma relevante | Bem delimitado | Baixo |
| `src/financeirane/config.py` | Configuração via ambiente | Validação em import e constantes de domínio | Útil, mas com efeito colateral no import | Médio |
| `src/financeirane/logging_config.py` | Configuração e helpers de logging | Mascaramento de IDs e medição de duração | Bem delimitado | Baixo |
| `ai_service.py`, `sheets_service.py`, `config.py` e `logging_config.py` | Compatibilidade de imports antigos | Reexportam a implementação do pacote | Temporário e simples | Baixo |

## Fronteiras Atuais

A estrutura atual é uma arquitetura plana por módulos, com separação pragmática por responsabilidade. Ela não implementa Clean Architecture, Hexagonal Architecture ou DDD formal.

O que existe de fato:

- Domínio simples: `src/financeirane/domain/models.py`, `compromissos.py`, `receitas_previstas.py`, `validators.py` e `exceptions.py`.
- Interface Telegram e orquestração atual: `src/financeirane/interfaces/telegram_bot.py`.
- Entry point real: `src/financeirane/main.py`; `main.py` permanece como compatibilidade.
- Integração com IA: `src/financeirane/ai_service.py`, com wrapper temporário na raiz.
- Integração com persistência: `src/financeirane/sheets_service.py` para movimentações realizadas, com wrapper temporário na raiz; adaptadores em `src/financeirane/repositories/` para compromissos e receitas previstas. O bot usa o adaptador de compromissos somente para consultas; receitas previstas ainda não estão integradas.
- Configuração e observabilidade: `src/financeirane/config.py`, `src/financeirane/logging_config.py`, com wrappers temporários na raiz.
- Testes automatizados cobrindo fluxos principais e utilitários.

## Persistência Financeira Da Sprint 4

`RegistroFinanceiro` representa uma movimentação já realizada (`gasto` ou `receita`) na primeira aba da planilha. `CompromissoFinanceiro` representa uma obrigação a pagar; `ReceitaPrevista` representa uma entrada esperada, não dinheiro recebido ou disponível. Essas previsões não são somadas às movimentações realizadas. Marcar um compromisso como `pago` altera somente o objeto de domínio; não cria uma linha de despesa em `Movimentações`.

Os dois novos modelos usam `@dataclass(frozen=True)`, `Decimal` positivo arredondado para duas casas com `ROUND_HALF_UP` e `date` puro. Compromissos têm tipo `conta`, `assinatura`, `parcela` ou `outro` e estado `pendente` ou `pago`; atraso é calculado por `esta_atrasado(data_referencia)` sem persistir um terceiro estado. Receitas previstas têm somente o estado `prevista`: confirmação de recebimento e recorrência ainda não foram implementadas.

Cada modelo permanece independente de Google Sheets. Os contratos `RepositorioCompromissos` e `RepositorioReceitasPrevistas` usam `Protocol` e têm implementações em memória e em Sheets. `CompromissoIdentificado` e `ReceitaPrevistaIdentificada` associam um UUID ao modelo sem inserir o identificador na dataclass de domínio. `salvar()` sempre cria uma nova ocorrência com novo UUID, mesmo para dados iguais; `atualizar(identificador, objeto)` substitui a ocorrência existente preservando esse UUID. `buscar()` e `listar()` recuperam os registros, e identificadores inexistentes ou inválidos geram erros explícitos.

Os adaptadores selecionam por nome duas abas **criadas manualmente**, sem usar `sheet1`:

| Aba | Cabeçalho exato | Valores persistidos |
| --- | --- | --- |
| `Compromissos` | `ID | Descrição | Valor | Vencimento | Tipo | Status` | UUID textual, valor brasileiro, data `DD/MM/AAAA`, tipo e status pelos valores dos enums |
| `Receitas Previstas` | `ID | Descrição | Valor previsto | Data prevista | Status` | UUID textual, valor brasileiro, data `DD/MM/AAAA`, status `prevista` |

As leituras validam cabeçalhos, formatos, dados do domínio e UUIDs duplicados. Linhas vazias intermediárias não mudam o número físico usado em atualizações. Antes de atualizar, o adaptador confere novamente o UUID da célula; se a linha mudou, relê e tenta localizar o registro novamente, sem usar a posição como identidade.

Na criação, `append_row` é chamado uma vez com `value_input_option="RAW"`. Após um timeout, o adaptador relê a aba e procura o UUID original: retorna o registro apenas se os dados corresponderem; se não puder confirmar, lança uma exceção de criação indeterminada que mantém o UUID e o timeout para reconciliação. Não repete automaticamente a escrita. Dados divergentes ou UUID duplicado continuam sendo erros explícitos.

Google Sheets não oferece transações ou atualização condicional atômica por UUID. Entre a conferência da célula e `update`, edições concorrentes podem causar inconsistência; a premissa atual é uma única instância realizando escritas automáticas. Os adaptadores foram testados com mocks e validados de forma controlada na planilha de desenvolvimento na Sprint 4 (PR #30). A consulta de compromissos agora usa `RepositorioCompromissosSheets` pelo nome da aba e o caso de uso `services/consulta_compromissos.py`; o Telegram encaminha a intenção interpretada pelo Gemini, mas filtros, atraso, ordenação e soma são resolvidos em Python. Consultas de vencimentos próximos usam `pendente` por padrão, preservando pedidos explícitos por `pago` ou `todos`; estados contraditórios pedem esclarecimento antes da leitura. O modelo não contém data efetiva de pagamento, portanto perguntas sobre essa data não são respondidas pelo vencimento. A classificação de intenção e estado reconhece padrões comuns, sem pretender interpretar toda linguagem natural. O repositório é aberto somente ao consultar compromissos, em modo de leitura. Cadastro e alteração de compromissos, bem como receitas previstas, ainda não estão integrados ao Telegram; `Movimentações` permanece separada. Esta extensão da Sprint 5 não foi implantada em produção.

## Dependências Externas

| Dependência | Uso |
| --- | --- |
| `pyTelegramBotAPI` | Interface com Telegram. |
| `google-genai` | Cliente Gemini. |
| `gspread` | Acesso ao Google Sheets. |
| `google-auth`, `google-auth-oauthlib` | Autenticação Google. |
| `python-dotenv` | Carregamento de variáveis de ambiente. |
| `pytest`, `pytest-cov` | Testes e cobertura. |
| `ruff` | Lint e formatação. |
| `pre-commit` | Hooks locais de qualidade. |

## Pontos Fortes Atuais

- Cobertura de testes alta nos módulos críticos.
- Validação de domínio antes da persistência.
- Exceções customizadas para interpretação da IA e entrada inválida.
- Escrita em lote no Google Sheets para compras parceladas.
- Cálculo financeiro em centavos inteiros, com distribuição dos centavos restantes.
- Sanitização contra formula injection.
- Retry com backoff para falhas transitórias do Google Sheets.
- Logging estruturado com duração, operação e política de privacidade.
- Autorização por `AUTHORIZED_CHAT_IDS`.
- CI com Ruff, formatação e pytest.
- Pre-commit configurado com Ruff.
- Inicialização de `main.py` testável, sem polling no import.

## Dívidas E Limitações

### Alta Prioridade

- `financeirane.sheets_service` mistura persistência, regra financeira, parsing de consulta e formatação de resposta.
- `src/financeirane/interfaces/telegram_bot.py` ainda concentra interface Telegram e caso de uso, o que dificulta adicionar novas interfaces sem uma camada de aplicação.
- Google Sheets é a persistência atual e não oferece transações reais.

### Média Prioridade

- `financeirane.ai_service` instancia o cliente Gemini em nível de módulo.
- `financeirane.config` executa validação durante import.
- Categorias e tipos ficam em `financeirane.config`, embora sejam conceitos de domínio.
- A resposta de consulta ainda usa `dict`; registro usa `RegistroFinanceiro`.
- Imports ainda assumem módulos na raiz, o que dificulta migração direta para pacote.

### Baixa Prioridade

- Estrutura plana é suficiente para o MVP, mas fica menos clara conforme novos recursos entrarem.
- `scripts/teste_gemini.py` é utilitário operacional fora do pacote.
- Algumas mensagens de usuário são montadas dentro de serviços, não em uma camada de apresentação.

## Arquitetura-Alvo Incremental

Uma estrutura futura possível, ajustada ao tamanho atual do projeto:

```text
src/
└── financeirane/
    ├── __init__.py
    ├── main.py
    ├── config.py
    ├── logging_config.py
    ├── domain/
    │   ├── __init__.py
    │   ├── models.py
    │   ├── validators.py
    │   └── exceptions.py
    ├── services/
    │   ├── __init__.py
    │   ├── ai_service.py
    │   └── finance_service.py
    ├── repositories/
    │   ├── __init__.py
    │   └── sheets_repository.py
    └── interfaces/
        ├── __init__.py
        └── telegram_bot.py
```

Essa estrutura não deve ser criada de uma vez. O alvo é separar responsabilidades gradualmente:

- `domain/`: modelos, validações e exceções.
- `services/`: casos de uso e integrações de aplicação.
- `repositories/`: persistência em Google Sheets hoje, outra persistência no futuro.
- `interfaces/`: Telegram hoje, outras interfaces no futuro.
- `config.py` e `logging_config.py`: infraestrutura transversal mínima.

## Plano De Migração Incremental

### Fase 1: Preparar Imports Para Pacote

- Objetivo: mapear imports atuais e reduzir dependência de imports implícitos da raiz.
- Arquivos envolvidos: documentação, testes e eventualmente imports em módulos existentes.
- Risco: baixo.
- Testes que protegem: suíte completa de 168 testes.
- Critério de conclusão: mapa de imports validado e estratégia definida.
- Rollback: reverter apenas ajustes de imports se houver alteração.

### Fase 2: Criar Pacote Vazio

- Objetivo: criar `src/financeirane/__init__.py` sem mover lógica.
- Arquivos envolvidos: `src/financeirane/__init__.py`, configuração de pytest/Ruff se necessário.
- Risco: baixo.
- Testes que protegem: pytest completo, Ruff e pre-commit.
- Critério de conclusão: pacote importável sem alterar execução atual.
- Rollback: remover diretório `src/`.
- Status: estrutura mínima preparada em `src/financeirane/`, sem migração de lógica.

### Fase 3: Migrar Domínio

- Objetivo: mover `models.py`, `validators.py` e `exceptions.py` para `financeirane/domain/`.
- Arquivos envolvidos: domínio, imports e testes correspondentes.
- Risco: médio.
- Testes que protegem: `tests/test_validators.py`, `tests/test_ai_service.py`, `tests/test_sheets_service.py`.
- Critério de conclusão: domínio importável pelo pacote e comportamento preservado.
- Rollback: restaurar arquivos na raiz e imports anteriores.
- Status: concluída com wrappers temporários na raiz para compatibilidade.

### Fase 4: Migrar Configuração E Logging

- Objetivo: mover `config.py` e `logging_config.py` para o pacote, mantendo compatibilidade de execução.
- Arquivos envolvidos: configuração, logging, entry point e testes.
- Risco: médio.
- Testes que protegem: `tests/test_config.py`, `tests/test_logging_config.py`, `tests/test_main_handlers.py`.
- Critério de conclusão: `LOG_LEVEL`, `.env`, logging e validação de ambiente funcionando como antes.
- Rollback: retornar módulos à raiz.
- Status: concluída com `financeirane.config` e `financeirane.logging_config` como fonte real, mantendo wrappers temporários na raiz.

### Fase 5: Migrar Integração Gemini

- Objetivo: mover `ai_service.py` para o pacote, sem mudar prompt ou modelo.
- Arquivos envolvidos: `ai_service.py`, imports e testes.
- Risco: médio.
- Testes que protegem: `tests/test_ai_service.py`.
- Critério de conclusão: Gemini mockado nos testes, modelo preservado e sem chamada real.
- Rollback: restaurar módulo e imports.
- Status: concluída com `financeirane.ai_service` como fonte real, mantendo wrapper temporário na raiz.

### Fase 6: Migrar Integração Google Sheets

- Objetivo: mover `sheets_service.py` para o pacote, preservando regras financeiras já testadas.
- Arquivos envolvidos: `sheets_service.py`, `src/financeirane/sheets_service.py` e testes.
- Risco: alto.
- Testes que protegem: `tests/test_sheets_service.py`, `tests/test_sheets_utils.py`.
- Critério de conclusão: lote, retry, centavos, consulta e sanitização preservados.
- Rollback: restaurar implementação na raiz.
- Status: concluída com `financeirane.sheets_service` como fonte real, mantendo wrapper temporário na raiz.

### Fase 7: Extrair Interface Telegram

- Objetivo: mover a integração específica com Telegram para `financeirane.interfaces.telegram_bot`, deixando `main.py` como entry point.
- Arquivos envolvidos: `main.py`, `src/financeirane/interfaces/telegram_bot.py` e testes.
- Risco: alto.
- Testes que protegem: `tests/test_main_handlers.py`.
- Critério de conclusão: comportamento do bot preservado, sem chamadas reais em testes, e `main.py` iniciando apenas logging, criação do bot e polling.
- Rollback: retornar lógica ao `main.py`.
- Status: concluída com a interface Telegram extraída; serviço de aplicação dedicado fica para fase posterior.

### Fase 8: Atualizar Entry Point

- Objetivo: permitir execução por pacote sem quebrar `python main.py`.
- Arquivos envolvidos: `main.py`, `src/financeirane/main.py`, `src/financeirane/__main__.py`, README e testes.
- Risco: médio.
- Testes que protegem: testes de inicialização e CI.
- Critério de conclusão: `python main.py` e `python -m financeirane` suportados, com implementação real única em `financeirane.main`.
- Rollback: remover `financeirane.__main__` e restaurar implementação no entry point antigo.
- Status: concluída com `financeirane.main` como fonte real e `main.py` como wrapper de compatibilidade.

## Decisões Que Merecem ADR

- Usar Google Sheets como persistência atual do MVP.
- Manter Gemini como camada de interpretação, não como fonte de verdade de regras de negócio.
- Validar dados da IA antes da persistência.
- Registrar compras parceladas em lote com `append_rows`.
- Usar Telegram como adapter principal de interface.
- Adotar layout `src/financeirane/` de forma incremental.
- Manter contratos `Protocol` e UUIDs externos aos modelos para compromissos e receitas previstas.
- Manter logging em texto estruturado, sem JSON logs nesta etapa.
- Manter autorização por `AUTHORIZED_CHAT_IDS` para uso pessoal.

## O Que Não Fazer

- Não fazer big-bang refactor.
- Não mover todos os arquivos para `src/` em uma única mudança.
- Não introduzir framework web sem necessidade real.
- Não criar interfaces ou classes abstratas sem pelo menos duas implementações ou um caso concreto.
- Não trocar Google Sheets apenas por estética arquitetural.
- Não quebrar módulos só para aumentar pureza.
- Não alterar prompt, modelo Gemini ou formato da planilha durante migração estrutural.
- Não misturar migração arquitetural com mudanças de regra financeira.
- Não reduzir testes, logging ou proteção contra vazamento de dados.

## Critérios De Segurança Para Refatoração

Toda fase de migração deve preservar:

- suíte completa verde;
- CI com Ruff, Ruff Format e pytest;
- pre-commit passando;
- nenhuma chamada real a Telegram, Gemini ou Google Sheets nos testes;
- nenhuma exposição de `.env`, tokens, chaves, credenciais ou dados financeiros reais;
- comportamento externo do bot;
- formato da planilha;
- escrita em lote de parcelas;
- cálculo em centavos;
- sanitização contra formula injection;
- política de logs sem dados sensíveis.

Antes de cada fase:

```bash
venv/bin/python -m pytest -v
venv/bin/python -m ruff check .
venv/bin/python -m ruff format --check .
venv/bin/python -m pre_commit run --all-files
git diff --check
```

Depois de cada fase, comparar o comportamento observado do bot em um ambiente de teste controlado antes de promover a mudança.
