import os
from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest
from gspread.exceptions import APIError

os.environ.setdefault("TELEGRAM_TOKEN", "telegram-token-ficticio")
os.environ.setdefault("GEMINI_API_KEY", "gemini-api-key-ficticia")
os.environ.setdefault("AUTHORIZED_CHAT_IDS", "123456789")

import financeirane.sheets_service as sheets_service
from config import (
    GOOGLE_CREDENTIALS_FILE,
    MAX_PARCELAS,
    SPREADSHEET_NAME,
)
from financeirane.domain.models import RegistroFinanceiro
from financeirane.sheets_service import (
    PlanilhaEscritaError,
    conectar_planilha,
    consultar_gastos_mes,
    erro_transiente_google,
    inserir_linhas_com_retry,
    obter_status_code_google,
    registrar_movimentacao,
)


class TimeoutFakeError(Exception):
    pass


class ConnectionFakeError(Exception):
    pass


def criar_api_error(status_code):
    resposta = SimpleNamespace(status_code=status_code, text="erro ficticio")
    resposta.json = Mock(
        return_value={
            "error": {
                "code": status_code,
                "message": "erro ficticio",
                "status": "STATUS_FICTICIO",
            }
        }
    )
    return APIError(resposta)


def criar_registro(**overrides):
    dados = {
        "data": "31/01/2026",
        "tipo": "gasto",
        "valor_total": 100.0,
        "descricao": "Mercado",
        "parcelas": 1,
        "categoria": "Outros",
        "forma_pagamento": "Pix",
        "conta_cartao": "Banco do Brasil",
    }
    dados.update(overrides)
    return RegistroFinanceiro(**dados)


def test_conectar_planilha_usa_nome_configurado_quando_id_nao_existe(monkeypatch):
    planilha = object()
    arquivo = SimpleNamespace(sheet1=planilha)
    cliente = SimpleNamespace(open=Mock(return_value=arquivo), open_by_key=Mock())
    service_account = Mock(return_value=cliente)
    monkeypatch.setattr(sheets_service.gspread, "service_account", service_account)

    resultado = conectar_planilha()

    assert resultado is planilha
    service_account.assert_called_once_with(filename=GOOGLE_CREDENTIALS_FILE)
    cliente.open.assert_called_once_with(SPREADSHEET_NAME)
    cliente.open_by_key.assert_not_called()


def test_conectar_planilha_prefere_id_configurado(monkeypatch):
    planilha = object()
    arquivo = SimpleNamespace(sheet1=planilha)
    cliente = SimpleNamespace(open=Mock(), open_by_key=Mock(return_value=arquivo))
    service_account = Mock(return_value=cliente)
    monkeypatch.setattr(sheets_service.gspread, "service_account", service_account)
    monkeypatch.setattr(sheets_service, "SPREADSHEET_ID", "spreadsheet-id-ficticio")

    resultado = conectar_planilha()

    assert resultado is planilha
    service_account.assert_called_once_with(filename=GOOGLE_CREDENTIALS_FILE)
    cliente.open_by_key.assert_called_once_with("spreadsheet-id-ficticio")
    cliente.open.assert_not_called()


def test_obter_status_code_google_retorna_status_quando_existe():
    erro = criar_api_error(503)

    assert obter_status_code_google(erro) == 503


def test_obter_status_code_google_retorna_none_sem_response_ou_status():
    assert obter_status_code_google(Exception("erro")) is None
    assert obter_status_code_google(SimpleNamespace(response=object())) is None


@pytest.mark.parametrize("status_code", [408, 429, 500, 502, 503, 504])
def test_erro_transiente_google_reconhece_api_error_transitorio(status_code):
    assert erro_transiente_google(criar_api_error(status_code)) is True


@pytest.mark.parametrize("status_code", [400, 401, 403, 404])
def test_erro_transiente_google_rejeita_api_error_nao_transitorio(status_code):
    assert erro_transiente_google(criar_api_error(status_code)) is False


@pytest.mark.parametrize("erro", [TimeoutFakeError(), ConnectionFakeError()])
def test_erro_transiente_google_reconhece_timeout_e_connection_error(erro):
    assert erro_transiente_google(erro) is True


def test_erro_transiente_google_rejeita_erro_comum():
    assert erro_transiente_google(ValueError("erro")) is False


def test_inserir_linhas_com_retry_sucesso_na_primeira_tentativa(monkeypatch):
    sleep = Mock()
    planilha = SimpleNamespace(append_rows=Mock())
    linhas = [["01/08/2026", "gasto"]]
    monkeypatch.setattr(sheets_service.time, "sleep", sleep)

    inserir_linhas_com_retry(planilha, linhas)

    planilha.append_rows.assert_called_once_with(linhas)
    sleep.assert_not_called()


def test_inserir_linhas_com_retry_erro_transitorio_seguido_de_sucesso(monkeypatch):
    sleep = Mock()
    erro = TimeoutFakeError("timeout")
    planilha = SimpleNamespace(append_rows=Mock(side_effect=[erro, None]))
    linhas = [["01/08/2026", "gasto"]]
    monkeypatch.setattr(sheets_service.time, "sleep", sleep)

    inserir_linhas_com_retry(planilha, linhas)

    assert planilha.append_rows.call_count == 2
    sleep.assert_called_once_with(sheets_service.TEMPO_ESPERA_INICIAL)


def test_inserir_linhas_com_retry_erro_nao_transitorio_gera_erro_customizado(
    monkeypatch,
):
    sleep = Mock()
    erro = ValueError("erro permanente")
    planilha = SimpleNamespace(append_rows=Mock(side_effect=erro))
    linhas = [["01/08/2026", "gasto"]]
    monkeypatch.setattr(sheets_service.time, "sleep", sleep)

    with pytest.raises(PlanilhaEscritaError) as capturado:
        inserir_linhas_com_retry(planilha, linhas)

    assert capturado.value.__cause__ is erro
    planilha.append_rows.assert_called_once_with(linhas)
    sleep.assert_not_called()


def test_inserir_linhas_com_retry_esgota_tentativas_com_backoff(monkeypatch):
    sleep = Mock()
    erro = criar_api_error(503)
    planilha = SimpleNamespace(append_rows=Mock(side_effect=erro))
    linhas = [["01/08/2026", "gasto"], ["01/09/2026", "gasto"]]
    monkeypatch.setattr(sheets_service.time, "sleep", sleep)

    with pytest.raises(PlanilhaEscritaError) as capturado:
        inserir_linhas_com_retry(planilha, linhas)

    assert capturado.value.__cause__ is erro
    assert planilha.append_rows.call_count == sheets_service.MAX_TENTATIVAS_ESCRITA
    assert sleep.call_args_list == [
        call(sheets_service.TEMPO_ESPERA_INICIAL),
        call(sheets_service.TEMPO_ESPERA_INICIAL * 2),
    ]


def test_inserir_linhas_com_retry_loga_quantidade_de_linhas_sem_conteudo(caplog):
    planilha = SimpleNamespace(append_rows=Mock())
    linhas = [["01/08/2026", "gasto", "987654321", "mercado secreto"]]

    with caplog.at_level("INFO", logger="sheets_service"):
        inserir_linhas_com_retry(planilha, linhas)

    assert "total_linhas=1" in caplog.text
    assert "987654321" not in caplog.text
    assert "mercado secreto" not in caplog.text
    assert str(linhas) not in caplog.text


def test_registrar_movimentacao_gasto_simples_adiciona_lote_no_final(monkeypatch):
    inserir = Mock()
    monkeypatch.setattr(sheets_service, "inserir_linhas_com_retry", inserir)
    planilha = object()

    resposta = registrar_movimentacao(planilha, criar_registro())

    inserir.assert_called_once_with(
        planilha,
        [
            [
                "31/01/2026",
                "gasto",
                "100,00",
                "Mercado",
                1,
                "Outros",
                "Pix",
                "Banco do Brasil",
            ]
        ],
    )
    assert resposta == "✅ Registado!\nAdicionado: Mercado (Outros) - R$ 100.00."


def test_registrar_movimentacao_receita_simples_preserva_tipo_categoria(monkeypatch):
    inserir = Mock()
    monkeypatch.setattr(sheets_service, "inserir_linhas_com_retry", inserir)
    registro = criar_registro(
        tipo="receita",
        valor_total="2500.50",
        descricao="Freela",
        categoria="Outros",
    )

    resposta = registrar_movimentacao(object(), registro)

    linha = inserir.call_args.args[1][0]
    assert linha == [
        "31/01/2026",
        "receita",
        "2500,50",
        "Freela",
        1,
        "Outros",
        "Pix",
        "Banco do Brasil",
    ]
    assert resposta == "✅ Registado!\nAdicionado: Freela (Outros) - R$ 2500.50."


def test_registrar_movimentacao_compra_parcelada_adiciona_linhas_no_final(
    monkeypatch,
):
    inserir = Mock()
    monkeypatch.setattr(sheets_service, "inserir_linhas_com_retry", inserir)
    registro = criar_registro(valor_total=100, parcelas=3, categoria="Feira")

    resposta = registrar_movimentacao(object(), registro)

    linhas = inserir.call_args.args[1]
    assert linhas == [
        [
            "31/01/2026",
            "gasto",
            "33,34",
            "Mercado (Parcela 1/3)",
            3,
            "Feira",
            "Pix",
            "Banco do Brasil",
        ],
        [
            "28/02/2026",
            "gasto",
            "33,33",
            "Mercado (Parcela 2/3)",
            3,
            "Feira",
            "Pix",
            "Banco do Brasil",
        ],
        [
            "31/03/2026",
            "gasto",
            "33,33",
            "Mercado (Parcela 3/3)",
            3,
            "Feira",
            "Pix",
            "Banco do Brasil",
        ],
    ]
    assert sum(int(linha[2].replace(",", "")) for linha in linhas) == 10000
    inserir.assert_called_once()
    assert (
        resposta
        == "✅ Registado!\nCompra de R$ 100.00 (Feira) dividida em 3x lançada na planilha."
    )


def test_registrar_movimentacao_aplica_texto_seguro_na_descricao(monkeypatch):
    inserir = Mock()
    monkeypatch.setattr(sheets_service, "inserir_linhas_com_retry", inserir)
    registro = criar_registro(descricao=" =SOMA(A1:A2)\n")

    registrar_movimentacao(object(), registro)

    linha = inserir.call_args.args[1][0]
    assert linha[3] == "'=SOMA(A1:A2)"
    assert len(linha) == 8


def test_registrar_movimentacao_preserva_conta_cartao_na_oitava_coluna(monkeypatch):
    inserir = Mock()
    monkeypatch.setattr(sheets_service, "inserir_linhas_com_retry", inserir)

    registrar_movimentacao(
        object(), criar_registro(forma_pagamento="Crédito", conta_cartao="Nubank")
    )

    linha = inserir.call_args.args[1][0]
    assert len(linha) == 8
    assert linha[6:] == ["Crédito", "Nubank"]


@pytest.mark.parametrize(
    ("campo", "valor", "mensagem"),
    [
        ("valor_total", 0, "valor_total deve ser maior que zero"),
        ("parcelas", 0, "parcelas deve estar entre"),
        ("parcelas", MAX_PARCELAS + 1, "parcelas deve estar entre"),
    ],
)
def test_registrar_movimentacao_rejeita_valores_invalidos(
    monkeypatch, campo, valor, mensagem
):
    inserir = Mock()
    monkeypatch.setattr(sheets_service, "inserir_linhas_com_retry", inserir)
    registro = criar_registro(**{campo: valor})

    with pytest.raises(ValueError, match=mensagem):
        registrar_movimentacao(object(), registro)

    inserir.assert_not_called()


def test_registrar_movimentacao_logs_nao_expoem_dados_financeiros(
    monkeypatch,
    caplog,
):
    inserir = Mock()
    monkeypatch.setattr(sheets_service, "inserir_linhas_com_retry", inserir)
    registro = criar_registro(valor_total=987654321, descricao="mercado secreto")

    with caplog.at_level("INFO", logger="sheets_service"):
        registrar_movimentacao(object(), registro)

    assert "mercado secreto" not in caplog.text
    assert "987654321" not in caplog.text
    assert "Outros" not in caplog.text


def test_consultar_gastos_mes_retorna_resumo_com_soma_e_fallback_categoria():
    linhas = [
        ["Data", "Tipo", "Valor", "Descrição", "Parcelas", "Categoria"],
        ["05/08/2026", "gasto", "10,50", "Mercado", "1", "Feira"],
        ["15/08/2026", "gasto", "20,00", "Internet", "1"],
        ["20/08/2026", "receita", "999,99", "Salario", "1", "Outros"],
        ["05/09/2026", "gasto", "50,00", "Outro mes", "1", "Outros"],
    ]
    planilha = SimpleNamespace(get_all_values=Mock(return_value=linhas))

    resposta = consultar_gastos_mes(planilha, "08", "2026")

    assert "📊 *Resumo de gastos (08/2026)*" in resposta
    assert "• [Feira] Mercado: R$ 10.50" in resposta
    assert "• [Outros] Internet: R$ 20.00" in resposta
    assert "Salario" not in resposta
    assert "Outro mes" not in resposta
    assert "💰 *Total de gastos registrados: R$ 30.50*" in resposta
    assert "Filtros:" not in resposta
    planilha.get_all_values.assert_called_once()


def test_consultar_gastos_mes_sem_gastos_retorna_mensagem_de_vazio():
    planilha = SimpleNamespace(
        get_all_values=Mock(
            return_value=[
                ["Data", "Tipo", "Valor", "Descrição", "Parcelas", "Categoria"],
                ["05/08/2026", "receita", "100,00", "Freela", "1", "Outros"],
            ]
        )
    )

    resposta = consultar_gastos_mes(planilha, "08", "2026")

    assert resposta == "🔍 Não encontrei nenhum gasto registrado para o mês 08/2026."


def test_consultar_gastos_mes_ignora_linhas_invalidas_sem_interromper():
    linhas = [
        ["Data", "Tipo", "Valor", "Descrição", "Parcelas", "Categoria"],
        ["invalida", "gasto", "10,00", "Data invalida", "1", "Outros"],
        ["05/08/2026", "gasto", "valor", "Valor invalido", "1", "Outros"],
        ["05/08/2026", "gasto"],
        ["06/08/2026", "gasto", "5,00", "Valido", "1", "Outros"],
    ]
    planilha = SimpleNamespace(get_all_values=Mock(return_value=linhas))

    resposta = consultar_gastos_mes(planilha, "08", "2026")

    assert "Valido: R$ 5.00" in resposta
    assert "Data invalida" not in resposta
    assert "Valor invalido" not in resposta
    assert "o total pode estar incompleto" in resposta


def test_consultar_gastos_mes_nao_altera_conteudo_da_planilha():
    linhas = [
        ["Data", "Tipo", "Valor", "Descrição", "Parcelas", "Categoria"],
        ["05/08/2026", "gasto", "10,00", "Mercado", "1", "Feira"],
    ]
    copia_original = [linha.copy() for linha in linhas]
    planilha = SimpleNamespace(get_all_values=Mock(return_value=linhas))

    consultar_gastos_mes(planilha, "08", "2026")

    assert linhas == copia_original


def test_consultar_gastos_mes_logs_nao_expoem_conteudo_da_planilha(caplog):
    linhas = [
        ["Data", "Tipo", "Valor", "Descrição", "Parcelas", "Categoria"],
        ["05/08/2026", "gasto", "987654321,00", "mercado secreto", "1", "Feira"],
    ]
    planilha = SimpleNamespace(get_all_values=Mock(return_value=linhas))

    with caplog.at_level("INFO", logger="sheets_service"):
        consultar_gastos_mes(planilha, "08", "2026")

    assert "mercado secreto" not in caplog.text
    assert "987654321" not in caplog.text
    assert str(linhas) not in caplog.text
    assert sheets_service.GOOGLE_CREDENTIALS_FILE not in caplog.text


@pytest.mark.parametrize(
    ("filtros", "esperados", "nao_esperados", "total_esperado", "filtros_esperados"),
    [
        (
            {"tipo": "receita"},
            ["Salario", "Freela"],
            ["Mercado"],
            "1234.57",
            "tipo: receita",
        ),
        (
            {"categoria": "Feira"},
            ["Mercado"],
            ["Salario", "Cafe"],
            "0.10",
            "categoria: Feira",
        ),
        (
            {"forma_pagamento": "Pix"},
            ["Mercado"],
            ["Cafe", "Legado"],
            "0.10",
            "forma de pagamento: Pix",
        ),
        (
            {"tipo": "gasto", "categoria": "Feira", "forma_pagamento": "Pix"},
            ["Mercado"],
            ["Cafe", "Legado", "Salario"],
            "0.10",
            "tipo: gasto; categoria: Feira; forma de pagamento: Pix",
        ),
    ],
)
def test_consultar_gastos_mes_filtra_movimentacoes(
    filtros, esperados, nao_esperados, total_esperado, filtros_esperados
):
    linhas = [
        [
            "Data",
            "Tipo",
            "Valor",
            "Descrição",
            "Parcelas",
            "Categoria",
            "Forma de pagamento",
            "Conta/Cartão",
        ],
        [
            "05/08/2026",
            "gasto",
            "0,10",
            "Mercado",
            "1",
            "Feira",
            "Pix",
            "Banco do Brasil",
        ],
        [
            "06/08/2026",
            "gasto",
            "0,20",
            "Cafe",
            "1",
            "Alimentação",
            "Crédito",
            "Nubank",
        ],
        ["07/08/2026", "gasto", "0,30", "Legado", "1", "Outros"],
        [
            "08/08/2026",
            "receita",
            "1.234,56",
            "Salario",
            "1",
            "Outros",
            "Pix",
            "Banco do Brasil",
        ],
        [
            "09/08/2026",
            "receita",
            "0,01",
            "Freela",
            "1",
            "Outros",
            "Dinheiro",
            "Dinheiro",
        ],
    ]
    planilha = SimpleNamespace(get_all_values=Mock(return_value=linhas))

    resposta = consultar_gastos_mes(planilha, "08", "2026", **filtros)

    for texto in esperados:
        assert texto in resposta
    for texto in nao_esperados:
        assert texto not in resposta
    if filtros.get("tipo") == "receita":
        assert f"Total de receitas registradas: R$ {total_esperado}" in resposta
    else:
        assert f"Total de gastos registrados: R$ {total_esperado}" in resposta
    assert filtros_esperados in resposta
    assert "o total pode estar incompleto" not in resposta
    planilha.get_all_values.assert_called_once()


def test_consultar_gastos_mes_soma_decimal_exatamente_e_ignora_historico_invalido():
    linhas = [
        ["Data", "Tipo", "Valor", "Descrição"],
        ["05/08/2026", "gasto", "0,10", "Um"],
        ["05/08/2026", "gasto", "0,20", "Dois"],
        ["05/08/2026", "gasto", "NaN", "Invalido"],
        ["05/08/2026", "gasto", "0,01", "Tres"],
    ]
    planilha = SimpleNamespace(get_all_values=Mock(return_value=linhas))

    resposta = consultar_gastos_mes(planilha, "08", "2026")

    assert "Total de gastos registrados: R$ 0.31" in resposta
    assert "Invalido" not in resposta
    assert "[Outros] Um" in resposta
    assert "o total pode estar incompleto" in resposta


def test_consultar_gastos_mes_sem_resultado_para_filtro():
    planilha = SimpleNamespace(get_all_values=Mock(return_value=[["Data", "Tipo"]]))
    resposta = consultar_gastos_mes(planilha, "08", "2026", tipo="receita")
    assert resposta == (
        "🔍 Não encontrei nenhuma receita registrada para o mês 08/2026.\n"
        "Filtros: tipo: receita"
    )


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("116,50", Decimal("116.50")),
        ("116.50", Decimal("116.50")),
        ("1.234,56", Decimal("1234.56")),
        ("0,01", Decimal("0.01")),
        ("R$ 1.234,56", Decimal("1234.56")),
        ("R$116,50", Decimal("116.50")),
    ],
)
def test_ler_valor_monetario_aceita_formatos_validos(texto, esperado):
    assert sheets_service.ler_valor_monetario(texto) == esperado


@pytest.mark.parametrize(
    "texto",
    [
        "1.23,45",
        "12.34,56",
        "1,234.56",
        "1.234",
        "1,234",
        "0,001",
        "116.500",
        "1e3",
        "NaN",
        "Infinity",
        "-1,00",
        "0,00",
        "+1,00",
        "R$",
        "",
        None,
    ],
)
def test_ler_valor_monetario_rejeita_formatos_invalidos(texto):
    with pytest.raises(ValueError):
        sheets_service.ler_valor_monetario(texto)


def test_consulta_monetaria_exata_com_milhares_centavos_e_sem_escrita():
    planilha = SimpleNamespace(
        get_all_values=Mock(
            return_value=[
                ["Data", "Tipo", "Valor", "Descrição"],
                ["01/08/2026", "gasto", "R$ 1.234,56", "A"],
                ["02/08/2026", "gasto", "116.50", "B"],
                ["03/08/2026", "gasto", "0,01", "C"],
            ]
        ),
        append_rows=Mock(),
        update=Mock(),
    )

    resposta = consultar_gastos_mes(planilha, "08", "2026")

    assert "Total de gastos registrados: R$ 1351.07" in resposta
    planilha.append_rows.assert_not_called()
    planilha.update.assert_not_called()


def test_consulta_avisa_apenas_invalidos_que_passam_pelos_filtros():
    planilha = SimpleNamespace(
        get_all_values=Mock(
            return_value=[
                [
                    "Data",
                    "Tipo",
                    "Valor",
                    "Descrição",
                    "Parcelas",
                    "Categoria",
                    "Forma",
                ],
                ["01/08/2026", "gasto", "1e3", "Ignorado", "1", "Outros", "Pix"],
                ["02/08/2026", "receita", "0,001", "Outro tipo", "1", "Feira", "Pix"],
                [
                    "03/08/2026",
                    "gasto",
                    "1,234",
                    "Outra categoria",
                    "1",
                    "Feira",
                    "Pix",
                ],
                ["04/08/2026", "gasto", "0,01", "Sem forma", "1", "Outros"],
            ]
        ),
        append_rows=Mock(),
    )

    resposta = consultar_gastos_mes(
        planilha, "08", "2026", categoria="Outros", forma_pagamento="Pix"
    )

    assert "o total pode estar incompleto" in resposta
    assert "Filtros: categoria: Outros; forma de pagamento: Pix" in resposta
    assert "Ignorado" not in resposta
    planilha.append_rows.assert_not_called()


def test_consulta_nao_avisa_sobre_invalidos_excluidos_pelo_filtro():
    planilha = SimpleNamespace(
        get_all_values=Mock(
            return_value=[
                [
                    "Data",
                    "Tipo",
                    "Valor",
                    "Descrição",
                    "Parcelas",
                    "Categoria",
                    "Forma",
                ],
                ["01/08/2026", "gasto", "1e3", "Outro filtro", "1", "Outros", "Pix"],
                ["02/08/2026", "gasto", "0,01", "Sem forma", "1", "Feira"],
            ]
        ),
        append_rows=Mock(),
    )

    resposta = consultar_gastos_mes(
        planilha, "08", "2026", categoria="Feira", forma_pagamento="Pix"
    )

    assert "o total pode estar incompleto" not in resposta
    assert "Filtros: categoria: Feira; forma de pagamento: Pix" in resposta
    planilha.append_rows.assert_not_called()


@pytest.mark.parametrize(
    "kwargs",
    [
        {"mes_alvo": "13"},
        {"mes_alvo": "０８"},
        {"ano_alvo": "20x6"},
        {"ano_alvo": "２０２６"},
        {"tipo": "pendente"},
        {"categoria": "Inexistente"},
        {"forma_pagamento": "Boleto"},
        {"tipo": ["gasto"]},
    ],
)
def test_consultar_gastos_mes_rejeita_filtros_e_periodos_invalidos(kwargs):
    parametros = {"mes_alvo": "08", "ano_alvo": "2026", **kwargs}
    planilha = SimpleNamespace(get_all_values=Mock())
    with pytest.raises(sheets_service.EntradaInvalidaError):
        consultar_gastos_mes(planilha, **parametros)
    planilha.get_all_values.assert_not_called()


@pytest.mark.parametrize(
    ("filtros", "total", "presentes", "ausentes"),
    [
        (
            {"conta_cartao": "Nubank"},
            "10.01",
            ["Nubank", "Compra"],
            ["Legado", "Salario"],
        ),
        (
            {"tipo": "receita", "conta_cartao": "Banco do Brasil"},
            "100.00",
            ["Salario"],
            ["Compra", "Legado"],
        ),
        (
            {
                "tipo": "gasto",
                "categoria": "Feira",
                "forma_pagamento": "Crédito",
                "conta_cartao": "Nubank",
            },
            "10.01",
            [
                "Compra",
                "tipo: gasto; categoria: Feira; forma de pagamento: Crédito; conta/cartão: Nubank",
            ],
            ["Legado", "Salario"],
        ),
    ],
)
def test_consulta_filtra_conta_cartao_sem_incluir_historico_incompleto(
    filtros, total, presentes, ausentes
):
    planilha = SimpleNamespace(
        get_all_values=Mock(
            return_value=[
                [
                    "Data",
                    "Tipo",
                    "Valor",
                    "Descrição",
                    "Parcelas",
                    "Categoria",
                    "Forma",
                    "Conta/Cartão",
                ],
                [
                    "01/08/2026",
                    "gasto",
                    "10,01",
                    "Compra",
                    "1",
                    "Feira",
                    "Crédito",
                    "Nubank",
                ],
                ["02/08/2026", "gasto", "20,00", "Legado", "1", "Feira", "Crédito"],
                [
                    "03/08/2026",
                    "receita",
                    "100,00",
                    "Salario",
                    "1",
                    "Outros",
                    "Pix",
                    "Banco do Brasil",
                ],
            ]
        ),
        append_rows=Mock(),
    )

    resposta = consultar_gastos_mes(planilha, "08", "2026", **filtros)

    assert f"R$ {total}" in resposta
    for texto in presentes:
        assert texto in resposta
    for texto in ausentes:
        assert texto not in resposta
    assert "o total pode estar incompleto" not in resposta
    planilha.append_rows.assert_not_called()


def test_consulta_geral_preserva_registro_historico_sem_conta():
    planilha = SimpleNamespace(
        get_all_values=Mock(
            return_value=[
                ["Data", "Tipo", "Valor", "Descrição"],
                ["02/08/2026", "gasto", "20,00", "Legado"],
            ]
        )
    )
    assert "Legado: R$ 20.00" in consultar_gastos_mes(planilha, "08", "2026")


@pytest.mark.parametrize(
    ("inicio", "fim", "total", "incluidos", "excluidos"),
    [
        (
            date(2026, 12, 31),
            date(2027, 1, 1),
            "0.30",
            ["Fim", "Inicio"],
            ["Antes", "Depois", "Bissexto"],
        ),
        (date(2028, 2, 28), date(2028, 3, 1), "1.00", ["Bissexto"], ["Fim", "Inicio"]),
    ],
)
def test_consulta_intervalo_inclusivo_atravessa_ano_e_bissexto(
    inicio, fim, total, incluidos, excluidos
):
    planilha = SimpleNamespace(
        get_all_values=Mock(
            return_value=[
                ["Data", "Tipo", "Valor", "Descrição"],
                ["30/12/2026", "gasto", "0,01", "Antes"],
                ["31/12/2026", "gasto", "0,10", "Fim"],
                ["01/01/2027", "gasto", "0,20", "Inicio"],
                ["02/01/2027", "gasto", "0,01", "Depois"],
                ["29/02/2028", "gasto", "1,00", "Bissexto"],
            ]
        ),
        append_rows=Mock(),
    )

    resposta = consultar_gastos_mes(planilha, None, None, inicio=inicio, fim=fim)

    assert f"Total de gastos registrados: R$ {total}" in resposta
    assert f"{inicio:%d/%m/%Y} a {fim:%d/%m/%Y}" in resposta
    for texto in incluidos:
        assert texto in resposta
    for texto in excluidos:
        assert texto not in resposta
    planilha.append_rows.assert_not_called()


@pytest.mark.parametrize(
    "kwargs",
    [
        {"inicio": date(2026, 2, 2), "fim": date(2026, 2, 1)},
        {"inicio": datetime(2026, 2, 1), "fim": date(2026, 2, 2)},
        {"inicio": date(2026, 2, 1)},
        {"inicio": date(2026, 2, 1), "fim": date(2026, 2, 2), "mes_alvo": "02"},
        {"conta_cartao": "Banco desconhecido"},
        {"conta_cartao": ["Nubank"]},
    ],
)
def test_consulta_rejeita_intervalo_ou_conta_invalida_antes_de_ler(kwargs):
    planilha = SimpleNamespace(get_all_values=Mock())
    parametros = {"mes_alvo": None, "ano_alvo": None, **kwargs}
    if "conta_cartao" in kwargs:
        parametros.update(mes_alvo="08", ano_alvo="2026")
    with pytest.raises(sheets_service.EntradaInvalidaError):
        consultar_gastos_mes(planilha, **parametros)
    planilha.get_all_values.assert_not_called()


def test_consulta_sem_resultados_indica_intervalo_e_filtro_de_conta():
    planilha = SimpleNamespace(get_all_values=Mock(return_value=[["Data", "Tipo"]]))
    resposta = consultar_gastos_mes(
        planilha,
        None,
        None,
        inicio=date(2026, 1, 1),
        fim=date(2026, 1, 31),
        conta_cartao="Nubank",
    )
    assert "01/01/2026 a 31/01/2026" in resposta
    assert "conta/cartão: Nubank" in resposta


def test_consulta_curta_preserva_detalhes_e_formato():
    planilha = SimpleNamespace(
        get_all_values=Mock(
            return_value=[
                ["Data", "Tipo", "Valor", "Descrição"],
                ["01/08/2026", "gasto", "10,00", "Mercado"],
            ]
        )
    )

    resposta = consultar_gastos_mes(planilha, "08", "2026")

    assert resposta == (
        "📊 *Resumo de gastos (08/2026)*\n\n"
        "• [Outros] Mercado: R$ 10.00\n\n"
        "💰 *Total de gastos registrados: R$ 10.00*"
    )
    assert "listagem reduzida" not in resposta


def test_consulta_extensa_reduz_detalhes_sem_reduzir_total_ou_avisos():
    linhas = [
        [
            "Data",
            "Tipo",
            "Valor",
            "Descrição",
            "Parcelas",
            "Categoria",
            "Forma",
            "Conta",
        ]
    ]
    linhas.extend(
        [
            "01/08/2026",
            "gasto",
            "0,01",
            f"Movimentação {indice} 😀" * 4,
            "1",
            "Feira",
            "Pix",
            "Nubank",
        ]
        for indice in range(300)
    )
    linhas.append(
        [
            "01/08/2026",
            "gasto",
            "inválido",
            "Linha inválida",
            "1",
            "Feira",
            "Pix",
            "Nubank",
        ]
    )
    planilha = SimpleNamespace(
        get_all_values=Mock(return_value=linhas), append_rows=Mock()
    )

    resposta = consultar_gastos_mes(
        planilha,
        None,
        None,
        inicio=date(2026, 8, 1),
        fim=date(2026, 8, 31),
        categoria="Feira",
        forma_pagamento="Pix",
        conta_cartao="Nubank",
    )

    assert sheets_service.tamanho_telegram(resposta) <= 4096
    assert (
        "Exibindo " in resposta
        and " de 300 movimentações válidas; listagem reduzida." in resposta
    )
    assert "Total de gastos registrados: R$ 3.00" in resposta
    assert "o total pode estar incompleto" in resposta
    assert "01/08/2026 a 31/08/2026" in resposta
    assert "conta/cartão: Nubank" in resposta
    planilha.append_rows.assert_not_called()


def test_consulta_com_descricao_muito_longa_e_unicode_mantem_resumo():
    descricao = "😀" * 5000
    planilha = SimpleNamespace(
        get_all_values=Mock(
            return_value=[
                ["Data", "Tipo", "Valor", "Descrição"],
                ["01/08/2026", "gasto", "116,50", descricao],
            ]
        )
    )

    resposta = consultar_gastos_mes(planilha, "08", "2026")

    assert sheets_service.tamanho_telegram(resposta) <= 4096
    assert "Exibindo 0 de 1 movimentações válidas; listagem reduzida." in resposta
    assert "Total de gastos registrados: R$ 116.50" in resposta


def test_consulta_escapa_caracteres_markdown_na_descricao():
    planilha = SimpleNamespace(
        get_all_values=Mock(
            return_value=[
                ["Data", "Tipo", "Valor", "Descrição"],
                ["01/08/2026", "gasto", "1,00", "Compra *especial* _nova_ [teste]"],
            ]
        )
    )

    resposta = consultar_gastos_mes(planilha, "08", "2026")

    assert r"Compra \*especial\* \_nova\_ \[teste]" in resposta
    assert "listagem reduzida" not in resposta


def test_consulta_escapa_markdown_em_categoria_filtros_e_barras_invertidas(
    monkeypatch,
):
    categoria = "Feira [Norte]"
    conta = "Cartão *A*"
    monkeypatch.setattr(sheets_service, "CATEGORIAS_PERMITIDAS", [categoria])
    monkeypatch.setattr(sheets_service, "CONTAS_CARTOES_PERMITIDOS", [conta])
    planilha = SimpleNamespace(
        get_all_values=Mock(
            return_value=[
                [
                    "Data",
                    "Tipo",
                    "Valor",
                    "Descrição",
                    "Parcelas",
                    "Categoria",
                    "Forma",
                    "Conta",
                ],
                [
                    "01/08/2026",
                    "gasto",
                    "1,00",
                    r"Pasta\arquivo [novo] *ok* _sim_ `tag`",
                    "1",
                    categoria,
                    "Pix",
                    conta,
                ],
            ]
        )
    )

    resposta = consultar_gastos_mes(
        planilha, "08", "2026", categoria=categoria, conta_cartao=conta
    )

    assert r"categoria: Feira \[Norte]" in resposta
    assert r"conta/cartão: Cartão \*A\*" in resposta
    assert r"[Feira \[Norte]] Pasta\\arquivo \[novo] \*ok\* \_sim\_ \`tag\`" in resposta
    assert "Total de gastos registrados: R$ 1.00" in resposta
    assert sheets_service.tamanho_telegram(resposta) <= 4096
