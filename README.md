# FinanceirAne

> Bot financeiro pessoal com IA para registrar e consultar movimentações pelo Telegram.

## 🧾 Descrição do projeto

FinanceirAne é um agente financeiro pessoal integrado ao Telegram. O bot interpreta mensagens em linguagem natural com Google Gemini, transforma a intenção do usuário em dados estruturados, valida esses dados no domínio da aplicação e registra ou consulta movimentações em uma planilha do Google Sheets.

O projeto foi criado para uso pessoal e portfólio. Ele auxilia no registro e na consulta de gastos e receitas, mas não fornece aconselhamento financeiro, recomendação de investimento, análise patrimonial ou orientação profissional.

As mensagens, valores, IDs e credenciais apresentados nesta documentação são fictícios e servem apenas como exemplos.

| Item | Status |
| --- | --- |
| Versão do MVP | v1.0.0 |
| Evolução atual | V2.1: núcleo de compromissos e receitas previstas implementado; consulta de compromissos pelo bot em desenvolvimento |
| Foco | Uso pessoal e portfólio |
| Próxima etapa | Sprint 5: consultas financeiras em desenvolvimento, ainda não implantadas em produção |
| Repositório | `financeirane-ai-agent` |

## 🎯 Objetivo

Reduzir o atrito de registrar finanças pessoais em planilhas. Em vez de abrir o Google Sheets e preencher linhas manualmente, a pessoa envia mensagens como:

```text
gastei 42 no mercado
```

ou:

```text
comprei uma cadeira de 600 reais em 4 vezes
```

A FinanceirAne interpreta a mensagem, valida os campos e grava os dados de forma organizada.

## ✨ Principais funcionalidades

- Registro de gastos e receitas por texto livre no Telegram.
- Consulta de gastos por mês e ano.
- Interpretação de linguagem natural com Google Gemini.
- Conversão da resposta da IA para o modelo de domínio `RegistroFinanceiro`.
- Validação de data, valor, tipo, categoria, descrição e parcelas antes da persistência.
- Categorias permitidas centralizadas em `financeirane.config`.
- Suporte a compras parceladas.
- Cálculo de parcelas usando centavos inteiros para evitar erros de ponto flutuante.
- Distribuição dos centavos restantes entre as primeiras parcelas.
- Escrita em lote de parcelas no Google Sheets com `append_rows`.
- Retry com backoff progressivo para falhas transitórias do Google Sheets.
- Sanitização contra formula injection em textos enviados para a planilha.
- Restrição de acesso por `AUTHORIZED_CHAT_IDS`.
- Comandos `/id` e `/meu_id` para descobrir o ID do usuário/chat.
- Inicialização do bot organizada em funções testáveis.
- Base inicial de testes automatizados com pytest.

O pacote também contém modelos e repositórios para compromissos financeiros e receitas previstas. O bot pode consultar compromissos; cadastro, pagamento e receitas previstas ainda não são comandos do bot. Nenhuma dessas consultas altera movimentações realizadas.

## 🏗️ Arquitetura atual

```text
Usuário no Telegram
        ↓
main.py ou python -m financeirane
        ↓
financeirane.main
        ↓
financeirane.interfaces.telegram_bot
        ↓
financeirane.ai_service
        ↓
financeirane.domain
        ↓
financeirane.sheets_service
        ↓
Google Sheets
```

| Módulo | Responsabilidade |
| --- | --- |
| `main.py` | Entry point de compatibilidade que delega para `financeirane.main`. |
| `src/financeirane/main.py` | Entry point real do pacote: configura logging, cria o bot e inicia o polling. |
| `src/financeirane/__main__.py` | Permite executar o pacote com `python -m financeirane`. |
| `src/financeirane/interfaces/telegram_bot.py` | Registra handlers, trata mensagens/comandos do Telegram e orquestra IA/Sheets. |
| `src/financeirane/ai_service.py` | Envia mensagens ao Gemini, exige JSON estruturado e instancia `RegistroFinanceiro`. |
| `src/financeirane/config.py` | Carrega variáveis de ambiente e constantes da aplicação. |
| `src/financeirane/logging_config.py` | Configura logging, mascaramento de IDs e helpers de duração. |
| `src/financeirane/sheets_service.py` | Conecta ao Google Sheets, consulta registros e persiste movimentações. |
| `src/financeirane/domain/` | Define modelos, validações e exceções de domínio. |
| `src/financeirane/repositories/` | Define contratos e implementações em memória e Google Sheets para compromissos e receitas previstas. |
| `src/financeirane/services/consulta_compromissos.py` | Filtra, ordena e soma compromissos sem escrever na planilha. |
| `src/financeirane/formatacao_respostas.py` | Limita respostas extensas do Telegram preservando totais e filtros. |
| `ai_service.py`, `sheets_service.py`, `config.py`, `logging_config.py`, `models.py`, `validators.py`, `exceptions.py` | Wrappers temporários de compatibilidade para imports antigos. |
| `tests/` | Contém testes automatizados com pytest. |
| `scripts/teste_gemini.py` | Lista modelos disponíveis para a chave Gemini configurada. |

Para uma visão técnica detalhada, incluindo acoplamentos atuais e plano incremental de migração para `src/financeirane/`, consulte [`docs/architecture.md`](docs/architecture.md).

### Infraestrutura

A FinanceirAne pode ser executada localmente durante o desenvolvimento ou em uma instância Linux. O ambiente usado no MVP inclui:

- Oracle Cloud Infrastructure (OCI).
- Ubuntu Linux.
- Python 3.12.
- Ambiente virtual (`venv`).
- Execução contínua do bot Telegram.
- Google Sheets como persistência.
- Google Gemini para interpretação das mensagens.

As credenciais permanecem armazenadas localmente na máquina/instância e não fazem parte do repositório.

## 🧰 Tecnologias utilizadas

| Camada | Tecnologia |
| --- | --- |
| Linguagem | Python 3.10+ |
| Interface | Telegram Bot API via `pyTelegramBotAPI` |
| IA | Google Gemini via `google-genai` |
| Persistência | Google Sheets via `gspread` |
| Autenticação Google | `google-auth` e `google-auth-oauthlib` |
| Configuração | `python-dotenv` |
| Testes | `pytest` e `unittest.mock` |
| Infraestrutura do MVP | Oracle Cloud Infrastructure + Ubuntu Linux |

## 📁 Estrutura do projeto

```text
.
├── main.py
├── config.py
├── ai_service.py
├── sheets_service.py
├── models.py
├── validators.py
├── exceptions.py
├── src/
│   └── financeirane/
│       ├── __init__.py
│       ├── __main__.py
│       ├── ai_service.py
│       ├── config.py
│       ├── logging_config.py
│       ├── main.py
│       ├── sheets_service.py
│       ├── interfaces/
│       │   ├── __init__.py
│       │   └── telegram_bot.py
│       ├── domain/
│       │   ├── __init__.py
│       │   ├── compromissos.py
│       │   ├── exceptions.py
│       │   ├── models.py
│       │   ├── receitas_previstas.py
│       │   └── validators.py
│       └── repositories/
│           ├── __init__.py
│           ├── compromissos.py
│           ├── compromissos_sheets.py
│           ├── receitas_previstas.py
│           └── receitas_previstas_sheets.py
├── scripts/
│   └── teste_gemini.py
├── tests/
│   ├── __init__.py
│   ├── test_ai_service.py
│   ├── test_config.py
│   ├── test_logging_config.py
│   ├── test_main_handlers.py
│   ├── test_package_import.py
│   ├── test_compromissos.py
│   ├── test_receitas_previstas.py
│   ├── test_repositorio_compromissos.py
│   ├── test_repositorio_compromissos_sheets.py
│   ├── test_repositorio_receitas_previstas.py
│   ├── test_repositorio_receitas_previstas_sheets.py
│   ├── test_sheets_service.py
│   ├── test_sheets_utils.py
│   └── test_validators.py
├── requirements.txt
├── .env.example
├── .gitignore
├── CHANGELOG.md
├── LICENSE
└── README.md
```

## ✅ Pré-requisitos

- Python 3.10 ou superior.
- Conta no Telegram.
- Bot criado no Telegram pelo BotFather.
- Chave da API Gemini.
- Projeto no Google Cloud com Google Sheets API habilitada.
- Conta de serviço do Google Cloud com arquivo JSON de credenciais.
- Planilha compartilhada com o e-mail da conta de serviço.

## ⚙️ Instalação

Clone o repositório:

```bash
git clone <url-do-repositorio>
cd financeirane-ai-agent
```

Crie e ative o ambiente virtual:

```bash
python3 -m venv venv
source venv/bin/activate
```

Instale as dependências:

```bash
python -m pip install -r requirements.txt
```

Instale o pacote em modo editável para desenvolvimento local com `src layout`:

```bash
python -m pip install -e .
```

Instale os hooks de pre-commit:

```bash
python -m pre_commit install
```

## 🔐 Configuração do `.env`

Crie um arquivo `.env` na raiz do projeto usando `.env.example` como referência:

```env
TELEGRAM_TOKEN=1234567890:telegram_token_ficticio
GEMINI_API_KEY=gemini_api_key_ficticia
AUTHORIZED_CHAT_IDS=123456789,987654321
APP_ENV=development
GOOGLE_CREDENTIALS_FILE=credenciais.json
SPREADSHEET_NAME=Financeirane
SPREADSHEET_ID=
LOG_LEVEL=INFO
```

| Variável | Obrigatória | Descrição |
| --- | --- | --- |
| `TELEGRAM_TOKEN` | Sim | Token do bot Telegram. |
| `GEMINI_API_KEY` | Sim | Chave da API Gemini. |
| `AUTHORIZED_CHAT_IDS` | Recomendado | IDs autorizados a usar o bot, separados por vírgula. |
| `APP_ENV` | Não | `development` (padrão) ou `production`. |
| `GOOGLE_CREDENTIALS_FILE` | Não | Caminho do JSON da conta de serviço. Padrão: `credenciais.json`. |
| `SPREADSHEET_NAME` | Não | Nome da planilha, usado como fallback em desenvolvimento. Padrão: `Financeirane`. |
| `SPREADSHEET_ID` | Obrigatório em produção | Identificador da planilha; quando preenchido, a conexão usa `open_by_key`. Deixe vazio para usar o nome em desenvolvimento. |
| `LOG_LEVEL` | Não | Nível de log. Aceita `DEBUG`, `INFO`, `WARNING`, `ERROR` e `CRITICAL`. Padrão: `INFO`. |

Nunca use valores reais no `.env.example`. O arquivo `.env` local não deve ser versionado.

## 🤖 Como obter o `TELEGRAM_TOKEN`

1. Abra o Telegram.
2. Procure por `@BotFather`.
3. Envie o comando:

```text
/newbot
```

4. Escolha um nome e um username para o bot.
5. Copie o token gerado pelo BotFather.
6. Adicione o token ao `.env`:

```env
TELEGRAM_TOKEN=1234567890:telegram_token_ficticio
```

Para descobrir o ID do usuário/chat autorizado, execute o bot e envie:

```text
/id
```

ou:

```text
/meu_id
```

## 🧠 Como obter o `GEMINI_API_KEY`

1. Acesse o Google AI Studio.
2. Crie ou selecione uma chave de API para Gemini.
3. Copie a chave gerada.
4. Adicione a chave ao `.env`:

```env
GEMINI_API_KEY=gemini_api_key_ficticia
```

Para verificar os modelos disponíveis para a chave configurada:

```bash
python scripts/teste_gemini.py
```

## 📊 Como configurar o Google Sheets

1. Crie um projeto no Google Cloud.
2. Habilite a Google Sheets API.
3. Crie uma conta de serviço.
4. Baixe o arquivo JSON de credenciais.
5. Salve o arquivo localmente como `credenciais.json`, ou ajuste `GOOGLE_CREDENTIALS_FILE`.
6. Em desenvolvimento, configure `SPREADSHEET_ID` ou crie uma planilha com o nome definido em `SPREADSHEET_NAME`. Em produção, `SPREADSHEET_ID` é obrigatório.
7. Compartilhe a planilha com o e-mail da conta de serviço.

Nunca versione `credenciais.json`.

### Formato esperado da planilha

A primeira aba, usada para movimentações realizadas, deve ter estas colunas nesta ordem:

```text
Data | Tipo | Valor | Descrição | Parcelas | Categoria | Forma de pagamento | Conta/Cartão
```

| Coluna | Exemplo | Observação |
| --- | --- | --- |
| `Data` | `25/07/2026` | Formato `DD/MM/AAAA`. |
| `Tipo` | `gasto` | Valores aceitos: `gasto` ou `receita`. |
| `Valor` | `33,34` | Usa vírgula decimal. |
| `Descrição` | `Mercado` | Texto sanitizado antes da escrita. |
| `Parcelas` | `3` | Inteiro entre `1` e `MAX_PARCELAS`. |
| `Categoria` | `Feira` | Deve estar em `CATEGORIAS_PERMITIDAS`. |
| `Forma de pagamento` | `Pix` | `Crédito`, `Débito`, `Pix` ou `Dinheiro`. |
| `Conta/Cartão` | `Banco do Brasil` | Valor permitido em `CONTAS_CARTOES_PERMITIDOS`. |

Os registros novos são adicionados ao final da primeira aba. Em compras parceladas, cada parcela vira uma linha, com descrição indicando `Parcela 1/N`, `Parcela 2/N` e assim por diante. `sheets_service.py` acessa essa aba por `sheet1`; não seleciona a aba pelo nome nem valida seu cabeçalho como fazem os novos adaptadores.

Para evitar erros de ponto flutuante, o valor total é convertido para centavos inteiros antes da divisão. Os centavos restantes são distribuídos entre as primeiras parcelas. Por exemplo, R$ 100,00 em 3 parcelas gera:

```text
33,34
33,33
33,33
```

A soma das parcelas é exatamente igual a R$ 100,00. As linhas de uma compra parcelada são gravadas em uma única chamada `append_rows`, reduzindo o risco de gravação parcial causada por loops de escrita na aplicação.

O Google Sheets não oferece transação real nem rollback. A escrita em lote melhora a atomicidade no nível da aplicação, mas não substitui uma transação de banco de dados.

### Compromissos e receitas previstas

Uma **movimentação realizada** registra dinheiro efetivamente recebido (`receita`) ou gasto (`gasto`) na primeira aba. Um **compromisso financeiro** representa uma obrigação a pagar; uma **receita prevista** representa dinheiro esperado, ainda não recebido e que não deve ser contado como disponível. Nenhum dos dois cria uma movimentação automaticamente. Marcar um compromisso como pago altera apenas seu estado; não lança uma despesa realizada.

Os adaptadores de repositório usam abas próprias, que precisam ser criadas **manualmente** na planilha antes do uso. Não criam abas nem modificam a primeira aba:

| Aba | Cabeçalho exato, na ordem exigida |
| --- | --- |
| `Compromissos` | `ID | Descrição | Valor | Vencimento | Tipo | Status` |
| `Receitas Previstas` | `ID | Descrição | Valor previsto | Data prevista | Status` |

Nessas duas abas, `ID` é um UUID textual, por exemplo `00000000-0000-4000-8000-000000000001`. Valores são gravados com duas casas e vírgula decimal (`1.234,56`); datas usam `DD/MM/AAAA`. `Compromissos` aceita os tipos `conta`, `assinatura`, `parcela` e `outro`, e os estados `pendente` e `pago`. `Receitas Previstas` aceita apenas o estado `prevista`. O cabeçalho e os registros lidos são validados; UUID duplicado ou dados inválidos impedem a operação.

Os adaptadores oferecem criar, buscar, listar e atualizar por UUID. O bot agora consulta compromissos por estado (`pendente`, `pago`, `atrasados` ou todos) e vencimento (data, intervalo inclusivo, hoje, próximos N dias, mês ou todos os vencimentos). Consultas operacionais de vencimentos de hoje e próximos N dias usam `pendente` por padrão, salvo pedido explícito por pagos ou todos. Os próximos N dias incluem hoje e terminam em hoje + N - 1 dias. Atraso é calculado em relação à data de `America/Bahia`, sem novo estado persistido. A resposta mostra período, filtro, quantidade, total e detalhes em ordem de vencimento; se ficar extensa, os detalhes são reduzidos sem alterar o total. A aba `Compromissos` precisa existir para essa consulta. O modelo não guarda a data efetiva de pagamento: perguntas sobre *quando* um compromisso foi pago não podem ser respondidas usando seu vencimento. Estados contraditórios pedem esclarecimento; a classificação textual cobre apenas expressões comuns e não é um parser completo. O bot ainda não cadastra nem marca compromissos como pagos e não consulta receitas previstas; não há confirmação de recebimento, vínculo com receitas realizadas ou recorrência. A persistência foi validada de forma controlada na planilha de desenvolvimento na Sprint 4 (PR #30). Esta extensão da Sprint 5 ainda não foi implantada em produção.

Em criações com timeout, o adaptador tenta confirmar o UUID gravado sem repetir automaticamente a escrita. Quando não consegue confirmar, a exceção de criação indeterminada preserva esse UUID para reconciliação antes de qualquer nova tentativa. O Google Sheets não oferece atualização condicional por UUID nem transação entre abas: mesmo verificando o ID antes da atualização, edições concorrentes podem causar inconsistências. A implementação pressupõe uma única instância realizando escritas automáticas.

## ▶️ Como executar

Com o ambiente virtual ativo, execute pelo pacote:

```bash
python -m financeirane
```

O entry point antigo continua disponível por compatibilidade:

```bash
python main.py
```

Exemplos de mensagens aceitas:

```text
gastei 42 no mercado
```

```text
comprei uma cadeira de 600 reais em 4 vezes
```

```text
recebi 1500 de freelas
```

```text
quanto eu tenho para pagar este mês?
```

```text
quanto gastei em junho de 2026?
```

## 🧪 Como executar os testes

A base de testes usa pytest.

Execute as verificações de lint e formatação:

```bash
python -m ruff check .
```

```bash
python -m ruff format --check .
```

Formate os arquivos Python localmente quando necessário:

```bash
python -m ruff format .
```

Execute os hooks de pre-commit em todos os arquivos:

```bash
python -m pre_commit run --all-files
```

Os hooks executam lint e verificação/formatação com Ruff antes do commit. Eles não executam pytest; a suíte completa continua rodando manualmente e na CI.

Execute a suíte completa:

```bash
python -m pytest -v
```

A execução normal da suíte já gera a cobertura automaticamente:

A configuração do projeto já gera relatório no terminal com linhas não cobertas e também o relatório HTML em `htmlcov/`.

Para abrir o relatório HTML:

```bash
xdg-open htmlcov/index.html
```

Se preferir, abra manualmente o arquivo `htmlcov/index.html` no navegador.

Execute verificações rápidas de compilação:

```bash
python -m compileall .
```

```bash
python -m py_compile main.py ai_service.py sheets_service.py models.py validators.py exceptions.py config.py logging_config.py src/financeirane/ai_service.py src/financeirane/config.py src/financeirane/logging_config.py src/financeirane/sheets_service.py src/financeirane/main.py src/financeirane/__main__.py src/financeirane/interfaces/telegram_bot.py src/financeirane/domain/models.py src/financeirane/domain/validators.py src/financeirane/domain/exceptions.py
```

Áreas cobertas atualmente:

| Arquivo de teste | Cobertura principal |
| --- | --- |
| `tests/test_config.py` | Parsing de `AUTHORIZED_CHAT_IDS`. |
| `tests/test_logging_config.py` | Configuração de logs, nível por ambiente, mascaramento e duração. |
| `tests/test_main_handlers.py` | Fluxo de autorização e respostas iniciais do Telegram. |
| `tests/test_compromissos.py`, `tests/test_receitas_previstas.py` | Modelos, validações e estados do novo domínio. |
| `tests/test_repositorio_compromissos.py`, `tests/test_repositorio_receitas_previstas.py` | Contratos e repositórios em memória. |
| `tests/test_repositorio_compromissos_sheets.py`, `tests/test_repositorio_receitas_previstas_sheets.py` | Adaptadores Sheets com operações externas mockadas. |
| `tests/test_sheets_utils.py` | Utilitários puros de datas, valores, texto e normalização. |
| `tests/test_validators.py` | Validações de domínio e `RegistroFinanceiro`. |

O CI executa `ruff check .`, `ruff format --check .` e `pytest`.

## 🔒 Como funciona a autorização por `AUTHORIZED_CHAT_IDS`

`AUTHORIZED_CHAT_IDS` define quais usuários podem interagir com o bot. A variável aceita IDs numéricos separados por vírgula:

```env
AUTHORIZED_CHAT_IDS=123456789,987654321
```

Quando uma mensagem chega, `main.py` obtém o ID do usuário com:

```python
user_id = getattr(getattr(message, "from_user", None), "id", None)
```

Se o ID não estiver em `AUTHORIZED_CHAT_IDS`, a mensagem é ignorada. Nesse caso, a aplicação não chama o Gemini, não registra movimentações e não consulta o Google Sheets.

Se `AUTHORIZED_CHAT_IDS` estiver vazio, o bot registra um aviso em log e ignora mensagens de todos os usuários.

## 🔁 Fluxo simplificado do bot

```text
1. Usuário envia mensagem no Telegram
2. financeirane.interfaces.telegram_bot verifica se o usuário está autorizado
3. financeirane.interfaces.telegram_bot trata comandos rápidos, mensagens vazias e limite de tamanho
4. financeirane.ai_service interpreta a mensagem com Gemini
5. financeirane.ai_service converte registros em RegistroFinanceiro
6. financeirane.domain.validators valida as regras de negócio
7. financeirane.sheets_service registra ou consulta dados no Google Sheets
8. financeirane.interfaces.telegram_bot envia a resposta ao usuário no Telegram
```

## 🛡️ Boas práticas

- Não versione `.env`.
- Não versione `credenciais.json`.
- Não publique tokens do Telegram.
- Não publique chaves Gemini.
- Não inclua dados financeiros reais em commits, issues, prints ou documentação.
- Use valores fictícios em exemplos.
- Revise logs antes de compartilhá-los.
- Mantenha `AUTHORIZED_CHAT_IDS` restrito.
- Compartilhe a planilha somente com a conta de serviço necessária.
- Rode os testes antes de alterar fluxos de autorização, validação ou persistência.
- Evite alterar regras de negócio junto com mudanças de documentação.

O `.gitignore` já cobre arquivos sensíveis e artefatos locais comuns, incluindo `.env`, `credenciais.json`, `venv/`, caches Python, `.pytest_cache/` e arquivos `.pyc`.

## 📋 Logs e observabilidade

A FinanceirAne usa o módulo `logging` da biblioteca padrão. Os logs são enviados para stdout/stderr, o que funciona bem com `systemd` e `journald` em uma instância Ubuntu na Oracle Cloud Infrastructure.

Configure o nível de log pelo `.env`:

```env
LOG_LEVEL=INFO
```

Valores aceitos:

```text
DEBUG, INFO, WARNING, ERROR, CRITICAL
```

Valores inválidos usam `INFO` como fallback seguro.

Política de logs:

- registrar módulo, operação, intenção, duração em milissegundos e tipo da exceção quando útil;
- registrar quantidades técnicas, como número de parcelas ou linhas processadas;
- mascarar identificadores de usuário quando forem necessários para diagnóstico;
- preservar stack trace em erros inesperados com `logger.exception`;
- não registrar mensagens completas do usuário, descrições financeiras, valores financeiros, tokens, chaves, credenciais, resposta bruta do Gemini ou conteúdo completo da planilha.

## Consultas de movimentações

O bot consulta gastos registrados por padrão; é possível filtrar por `gasto` ou `receita`, categoria, forma de pagamento e conta/cartão, inclusive combinando filtros. O filtro de conta/cartão usa a oitava coluna de `Movimentações` e não representa saldo bancário. Linhas históricas sem conta/cartão continuam nas consultas gerais, mas não entram em consultas filtradas por conta/cartão.

Consultas mensais com `mes` e `ano` continuam compatíveis. Também são aceitos mês atual ou anterior, ano específico ou atual, intervalos explícitos `DD/MM/AAAA` e últimos N dias (de 1 a 3660). Os limites são inclusivos; “últimos N dias” inclui hoje. Os períodos relativos usam a data de `America/Bahia`, nunca o timezone implícito do servidor. Datas ambíguas, inexistentes, intervalos invertidos e N inválido são rejeitados, sem trocar silenciosamente por outro período.

Os valores são somados em Python com `Decimal`. Uma linha potencialmente correspondente com valor ou descrição inválidos é ignorada e gera aviso de total possivelmente incompleto. A consulta não grava na planilha. Receitas previstas e compromissos pendentes não participam desses totais.

Mensagens com períodos conflitantes ou múltiplos períodos não suportados pedem que a pessoa informe **um único período**; não há comparação entre períodos. A detecção cobre as expressões relativas suportadas, intervalos numéricos explícitos, meses nomeados e construções de comparação comuns, mas não é um parser completo de linguagem natural. Um intervalo explícito válido não é substituído por uma referência relativa incidental, e uma referência relativa inequívoca prevalece sobre um intervalo divergente da IA. Se o resumo exceder o limite conservador de 4096 unidades UTF-16 do Telegram, a listagem de detalhes é reduzida, mas o total continua considerando todas as movimentações válidas; período, filtros, contagem e avisos permanecem na resposta. Estas melhorias da Sprint 5 ainda estão em desenvolvimento e **não foram implantadas em produção**.

## ⚠️ Limitações atuais

- O Google Sheets não oferece transações reais nem rollback.
- O Telegram consulta compromissos, mas ainda não permite cadastrá-los ou pagá-los; receitas previstas seguem sem comandos no bot.
- A interpretação depende da resposta do Gemini e das regras do prompt.
- A aplicação está configurada para uso pessoal e uma planilha.
- As consultas de movimentações não incluem saldos, faturas ou compromissos pendentes; estes têm uma consulta separada.
- Ainda não há dashboard implementado.
- Ainda não há suporte multiusuário completo.
- A integração contínua com GitHub Actions está configurada e executa as verificações de qualidade e testes.

## 🗺️ Roadmap

| Versão | Foco | Status |
| --- | --- | --- |
| V1 | MVP funcional: Telegram, Gemini, Google Sheets, validação, escrita em lote, segurança básica e documentação. | Concluído |
| V2 | Testes automatizados com pytest, integração contínua com GitHub Actions, tratamento específico de exceções e melhorias na experiência do Telegram. | Em evolução |
| V3 | Relatórios e análises financeiras, dashboard interativo, observabilidade e avaliação futura de banco de dados relacional. | Planejado |

## 🤝 Contribuição

Este projeto é pessoal e de portfólio, mas sugestões são bem-vindas. Para contribuir:

1. Abra uma issue descrevendo o problema ou melhoria.
2. Crie uma branch com nome descritivo.
3. Faça alterações pequenas e focadas.
4. Rode os testes.
5. Abra um pull request explicando o contexto e o impacto.

Evite incluir credenciais, dados financeiros reais ou prints com informações sensíveis.

## 📄 Licença

Placeholder: defina aqui a licença oficial do projeto. O repositório inclui um arquivo `LICENSE`; revise-o antes de publicar ou distribuir este software.
