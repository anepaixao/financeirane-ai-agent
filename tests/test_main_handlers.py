import importlib
import logging
import runpy
import sys
from dataclasses import dataclass
from datetime import date
from datetime import datetime as DateTime
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

import pytest

import financeirane.main as package_main
import main
from financeirane.domain.exceptions import (
    EntradaInvalidaError,
    IAErroInesperado,
    IAIndisponivelError,
    IAQuotaExcedidaError,
    InterpretacaoIAError,
)
from financeirane.interfaces import telegram_bot

AUTHORIZED_USER_ID = 123456789
CHAT_ID = 987654321
MAX_MESSAGE_LENGTH = 100


class FakeBot:
    def __init__(self):
        self.handler = None
        self.send_message = Mock()

    def message_handler(self, **_kwargs):
        def decorator(func):
            self.handler = func
            return func

        return decorator


@dataclass
class RegistroFinanceiroFake:
    data: str = "15/09/2026"
    tipo: str = "gasto"
    valor_total: float = 20.0
    descricao: str = "Mercado"
    parcelas: int = 1
    categoria: str = "Outros"
    forma_pagamento: str = "Pix"
    conta_cartao: str = "Banco do Brasil"


def criar_modulo(nome, **atributos):
    modulo = ModuleType(nome)
    for chave, valor in atributos.items():
        setattr(modulo, chave, valor)
    return modulo


def criar_mensagem(texto, user_id=AUTHORIZED_USER_ID):
    mensagem = SimpleNamespace(text=texto, chat=SimpleNamespace(id=CHAT_ID))
    if user_id is not None:
        mensagem.from_user = SimpleNamespace(id=user_id)
    return mensagem


def preparar_handler(repositorio_compromissos=None):
    planilha = object()
    dependencias = {
        "interpretar_mensagem": Mock(name="interpretar_mensagem"),
        "registrar_movimentacao": Mock(name="registrar_movimentacao"),
        "consultar_gastos_mes": Mock(name="consultar_gastos_mes"),
        "planilha": planilha,
    }

    modulos = {
        "financeirane.ai_service": criar_modulo(
            "financeirane.ai_service",
            interpretar_mensagem=dependencias["interpretar_mensagem"],
        ),
        "financeirane.config": criar_modulo(
            "financeirane.config",
            APP_ENV="development",
            AUTHORIZED_CHAT_IDS={AUTHORIZED_USER_ID},
            MAX_MESSAGE_LENGTH=MAX_MESSAGE_LENGTH,
        ),
        "financeirane.domain.models": criar_modulo(
            "financeirane.domain.models", RegistroFinanceiro=RegistroFinanceiroFake
        ),
        "financeirane.sheets_service": criar_modulo(
            "financeirane.sheets_service",
            consultar_gastos_mes=dependencias["consultar_gastos_mes"],
            registrar_movimentacao=dependencias["registrar_movimentacao"],
        ),
    }

    bot = FakeBot()

    with patch.dict(sys.modules, modulos):
        telegram_bot.registrar_handlers(bot, planilha, repositorio_compromissos)

    return bot, dependencias


def test_consulta_compromissos_encaminha_status_periodo_e_repositorio(monkeypatch):
    repositorio = Mock()
    bot, dependencias = preparar_handler(repositorio)
    consulta = Mock(return_value="Resumo de compromissos")
    monkeypatch.setattr(telegram_bot, "consultar_compromissos", consulta)
    monkeypatch.setattr(telegram_bot, "data_atual_bahia", lambda: date(2026, 12, 15))
    dependencias["interpretar_mensagem"].return_value = {
        "intencao": "consultar_compromissos",
        "status": "pendente",
        "periodo": {"tipo": "proximos_dias", "dias": 7},
    }

    bot.handler(
        criar_mensagem("Quais compromissos pendentes vencem nos próximos 7 dias?")
    )

    consulta.assert_called_once_with(
        repositorio,
        status="pendente",
        especificacao={"periodo": {"tipo": "proximos_dias", "dias": 7}},
        data_referencia=date(2026, 12, 15),
    )
    assert bot.send_message.call_args.args == (CHAT_ID, "Resumo de compromissos")
    assert bot.send_message.call_args.kwargs == {"parse_mode": "Markdown"}
    dependencias["registrar_movimentacao"].assert_not_called()
    dependencias["consultar_gastos_mes"].assert_not_called()


def test_consulta_compromissos_ambigua_nao_acessa_planilha(monkeypatch):
    repositorio = Mock()
    bot, dependencias = preparar_handler(repositorio)
    consulta = Mock()
    monkeypatch.setattr(telegram_bot, "consultar_compromissos", consulta)
    dependencias["interpretar_mensagem"].return_value = {
        "intencao": "consultar_compromissos",
        "status": "todos",
    }

    bot.handler(criar_mensagem("Quanto gastei e quais compromissos tenho?"))

    assert bot.send_message.call_args.args == (
        CHAT_ID,
        telegram_bot.MENSAGEM_CONSULTA_AMBIGUA,
    )
    consulta.assert_not_called()
    repositorio.listar.assert_not_called()
    dependencias["consultar_gastos_mes"].assert_not_called()


def test_consulta_compromissos_periodo_invalido_nao_abre_repositorio(monkeypatch):
    bot, dependencias = preparar_handler()
    abertura = Mock()
    monkeypatch.setattr(telegram_bot, "obter_repositorio_compromissos", abertura)
    dependencias["interpretar_mensagem"].return_value = {
        "intencao": "consultar_compromissos",
        "status": "todos",
        "periodo": {"tipo": "proximos_dias", "dias": 0},
    }
    bot.handler(criar_mensagem("Quais compromissos vencem em breve?"))
    abertura.assert_not_called()
    dependencias["consultar_gastos_mes"].assert_not_called()


@pytest.mark.parametrize(
    ("texto", "periodo"),
    [
        ("Quais compromissos vencem hoje?", {"tipo": "hoje"}),
        (
            "Quais compromissos vencem nos próximos 3 dias?",
            {"tipo": "proximos_dias", "dias": 3},
        ),
        (
            "Quais compromissos vencem dia 16/12/2026?",
            {"tipo": "data", "data": "16/12/2026"},
        ),
        (
            "Quais compromissos vencem em 16/12/2026 a 20/12/2026?",
            {"tipo": "intervalo", "inicio": "16/12/2026", "fim": "20/12/2026"},
        ),
    ],
)
def test_consulta_compromissos_periodo_textual_prevalece_sobre_ia(
    monkeypatch, texto, periodo
):
    repositorio = Mock()
    bot, dependencias = preparar_handler(repositorio)
    consulta = Mock(return_value="Resumo")
    monkeypatch.setattr(telegram_bot, "consultar_compromissos", consulta)
    monkeypatch.setattr(telegram_bot, "data_atual_bahia", lambda: date(2026, 12, 15))
    dependencias["interpretar_mensagem"].return_value = {
        "intencao": "consultar_compromissos",
        "status": "todos",
        "periodo": {"tipo": "mes_anterior"},
    }
    bot.handler(criar_mensagem(texto))
    assert consulta.call_args.kwargs["especificacao"] == {"periodo": periodo}


def test_consulta_compromissos_conflito_temporal_nao_acessa_repositorio(monkeypatch):
    repositorio = Mock()
    bot, dependencias = preparar_handler(repositorio)
    consulta = Mock()
    monkeypatch.setattr(telegram_bot, "consultar_compromissos", consulta)
    dependencias["interpretar_mensagem"].return_value = {
        "intencao": "consultar_compromissos",
        "status": "todos",
    }
    bot.handler(criar_mensagem("Quais compromissos vencem hoje e nos próximos 7 dias?"))
    consulta.assert_not_called()
    repositorio.listar.assert_not_called()


def test_consulta_compromissos_falha_repositorio_envia_fallback_seguro(monkeypatch):
    repositorio = Mock(listar=Mock(side_effect=RuntimeError("falha técnica")))
    bot, dependencias = preparar_handler(repositorio)
    monkeypatch.setattr(telegram_bot, "data_atual_bahia", lambda: date(2026, 12, 15))
    dependencias["interpretar_mensagem"].return_value = {
        "intencao": "consultar_compromissos",
        "status": "todos",
    }
    bot.handler(criar_mensagem("Quais compromissos tenho?"))
    repositorio.listar.assert_called_once()
    assert "falha técnica" not in str(bot.send_message.call_args)


def test_repositorio_de_compromissos_usa_planilha_pai_sem_rede(monkeypatch):
    from financeirane.repositories import compromissos_sheets

    construtor = Mock(return_value=object())
    monkeypatch.setattr(
        compromissos_sheets, "RepositorioCompromissosSheets", construtor
    )
    planilha_pai = object()
    planilha = SimpleNamespace(spreadsheet=planilha_pai)

    assert (
        telegram_bot.obter_repositorio_compromissos(planilha) is construtor.return_value
    )
    construtor.assert_called_once_with(planilha_pai)


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("Contas não pagas", "pendente"),
        ("Todas as contas pendentes", "pendente"),
        ("Todas as contas pagas", "pago"),
        ("Todas as contas atrasadas", "atrasados"),
        ("Todas as contas", "todos"),
        ("Todas as contas, inclusive as pagas", "todos"),
        ("Contas pagas", "pago"),
        ("Contas atrasadas", "atrasados"),
    ],
)
def test_status_compromisso_inequivoco(texto, esperado):
    assert telegram_bot.status_compromisso_texto(texto) == esperado


@pytest.mark.parametrize(
    "texto",
    [
        "Contas pagas e pendentes",
        "Contas atrasadas e pagas",
        "Contas não pendentes",
        "Contas pendentes, mas não atrasadas",
    ],
)
def test_status_compromisso_conflitante_nao_le_repositorio(texto):
    repositorio = Mock()
    bot, dependencias = preparar_handler(repositorio)
    dependencias["interpretar_mensagem"].return_value = {
        "intencao": "consultar_compromissos",
        "status": "todos",
    }

    bot.handler(criar_mensagem(texto))

    assert bot.send_message.call_args.args == (
        CHAT_ID,
        telegram_bot.MENSAGEM_STATUS_CONFLITANTE,
    )
    repositorio.listar.assert_not_called()
    dependencias["consultar_gastos_mes"].assert_not_called()


@pytest.mark.parametrize(
    ("texto", "status"),
    [
        ("Quais compromissos vencem hoje?", "pendente"),
        ("Quais compromissos vencem nos próximos 3 dias?", "pendente"),
        ("Quais compromissos pagos vencem hoje?", "pago"),
        ("Todos os compromissos que vencem hoje", "todos"),
        ("Quais contas não pagas vencem hoje?", "pendente"),
    ],
)
def test_vencimentos_proximos_respeitam_status_explicito(monkeypatch, texto, status):
    repositorio = Mock()
    bot, dependencias = preparar_handler(repositorio)
    consulta = Mock(return_value="Resumo")
    monkeypatch.setattr(telegram_bot, "consultar_compromissos", consulta)
    monkeypatch.setattr(telegram_bot, "data_atual_bahia", lambda: date(2026, 12, 15))
    dependencias["interpretar_mensagem"].return_value = {
        "intencao": "consultar_compromissos",
        "status": "todos",
        "periodo": {"tipo": "hoje"},
    }

    bot.handler(criar_mensagem(texto))

    assert consulta.call_args.kwargs["status"] == status


@pytest.mark.parametrize(
    "texto",
    [
        "Quais contas paguei hoje?",
        "Quais contas paguei hoje, independentemente do vencimento?",
        "Quanto paguei neste mês em compromissos?",
    ],
)
def test_data_de_pagamento_nao_e_confundida_com_vencimento(texto):
    repositorio = Mock()
    bot, dependencias = preparar_handler(repositorio)
    dependencias["interpretar_mensagem"].return_value = {
        "intencao": "consultar_compromissos",
        "status": "pago",
        "periodo": {"tipo": "mes_atual"},
    }

    bot.handler(criar_mensagem(texto))

    assert bot.send_message.call_args.args == (
        CHAT_ID,
        telegram_bot.MENSAGEM_DATA_PAGAMENTO,
    )
    repositorio.listar.assert_not_called()


def test_contas_com_vencimento_no_mes_e_pagas_sao_consultaveis(monkeypatch):
    repositorio = Mock()
    bot, dependencias = preparar_handler(repositorio)
    consulta = Mock(return_value="Resumo")
    monkeypatch.setattr(telegram_bot, "consultar_compromissos", consulta)
    dependencias["interpretar_mensagem"].return_value = {
        "intencao": "consultar_compromissos",
        "status": "pago",
        "periodo": {"tipo": "mes_atual"},
    }
    bot.handler(criar_mensagem("Quais contas com vencimento neste mês estão pagas?"))
    assert consulta.call_args.kwargs["status"] == "pago"


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("Quanto gastei com pagamentos no Pix?", "movimentacao"),
        ("Quais compromissos tenho?", "compromisso"),
        ("Gastos e compromissos deste mês", "conflito"),
        ("Quanto paguei neste mês?", "desconhecida"),
    ],
)
def test_classificacao_de_intencao_quatro_resultados(texto, esperado):
    assert telegram_bot.tipo_consulta_texto(texto) == esperado


def test_consulta_de_gastos_com_filtro_de_pagamento_mantem_fluxo_atual():
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = {
        "intencao": "consultar",
        "mes": "12",
        "ano": "2026",
        "forma_pagamento": "Pix",
    }
    bot.handler(criar_mensagem("Quanto gastei com pagamentos no Pix em dezembro?"))
    dependencias["consultar_gastos_mes"].assert_called_once_with(
        dependencias["planilha"], "12", "2026", forma_pagamento="Pix"
    )
    dependencias["registrar_movimentacao"].assert_not_called()


def assert_servicos_nao_foram_chamados(dependencias):
    dependencias["interpretar_mensagem"].assert_not_called()
    dependencias["registrar_movimentacao"].assert_not_called()
    dependencias["consultar_gastos_mes"].assert_not_called()


def test_usuario_nao_autorizado_e_ignorado():
    bot, dependencias = preparar_handler()

    bot.handler(criar_mensagem("gastei 10", user_id=999))

    bot.send_message.assert_not_called()
    assert_servicos_nao_foram_chamados(dependencias)


def test_usuario_nao_autorizado_nao_expoe_id_completo_no_log(caplog):
    bot, dependencias = preparar_handler()
    user_id = 1234567890

    with caplog.at_level(logging.WARNING, logger="main"):
        bot.handler(criar_mensagem("gastei 10", user_id=user_id))

    assert str(user_id) not in caplog.text
    assert "7890" in caplog.text
    bot.send_message.assert_not_called()
    assert_servicos_nao_foram_chamados(dependencias)


def test_mensagem_sem_from_user_e_ignorada():
    bot, dependencias = preparar_handler()

    bot.handler(criar_mensagem("gastei 10", user_id=None))

    bot.send_message.assert_not_called()
    assert_servicos_nao_foram_chamados(dependencias)


def test_mensagem_vazia_de_usuario_autorizado_envia_aviso():
    bot, dependencias = preparar_handler()

    bot.handler(criar_mensagem(""))

    bot.send_message.assert_called_once_with(
        CHAT_ID, "Envie uma mensagem de texto para eu processar."
    )
    assert_servicos_nao_foram_chamados(dependencias)


@pytest.mark.parametrize("comando", ["/id", "/meu_id"])
def test_comando_de_id_responde_ids_do_usuario_e_chat(comando):
    bot, dependencias = preparar_handler()

    bot.handler(criar_mensagem(comando))

    bot.send_message.assert_called_once_with(
        CHAT_ID,
        f"O seu user ID é: `{AUTHORIZED_USER_ID}`\nO ID deste chat é: `{CHAT_ID}`",
        parse_mode="Markdown",
    )
    assert_servicos_nao_foram_chamados(dependencias)


def test_mensagem_acima_do_limite_envia_aviso():
    bot, dependencias = preparar_handler()

    bot.handler(criar_mensagem("x" * (MAX_MESSAGE_LENGTH + 1)))

    bot.send_message.assert_called_once_with(
        CHAT_ID, "Mensagem muito longa. Envie um pedido mais curto."
    )
    assert_servicos_nao_foram_chamados(dependencias)


def test_logs_do_handler_nao_contem_mensagem_financeira_nem_valor(caplog):
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = RegistroFinanceiroFake()
    dependencias["registrar_movimentacao"].return_value = "Registrado"
    texto_mensagem = "gastei 987654321 no mercado secreto"

    with caplog.at_level(logging.INFO):
        bot.handler(criar_mensagem(texto_mensagem))

    assert texto_mensagem not in caplog.text
    assert "987654321" not in caplog.text
    dependencias["registrar_movimentacao"].assert_called_once()
    dependencias["consultar_gastos_mes"].assert_not_called()


def test_usuario_autorizado_com_registro_chama_ia_e_planilha():
    bot, dependencias = preparar_handler()
    registro = RegistroFinanceiroFake()
    dependencias["interpretar_mensagem"].return_value = registro
    dependencias["registrar_movimentacao"].return_value = "Registrado com sucesso"

    bot.handler(criar_mensagem("gastei 20 no mercado em 15/09/2026"))

    dependencias["interpretar_mensagem"].assert_called_once_with(
        "gastei 20 no mercado em 15/09/2026"
    )
    dependencias["registrar_movimentacao"].assert_called_once_with(
        dependencias["planilha"], registro
    )
    dependencias["consultar_gastos_mes"].assert_not_called()
    assert bot.send_message.call_args_list[-1].args == (
        CHAT_ID,
        "Registrado com sucesso",
    )


class DataRegistroFixa:
    @staticmethod
    def now(_timezone):
        return DateTime(2026, 10, 2)


class DataRegistroViradaMes:
    @staticmethod
    def now(_timezone):
        return DateTime(2026, 10, 1)


class DataRegistroViradaAno:
    @staticmethod
    def now(_timezone):
        return DateTime(2027, 1, 1)


class DataRegistroAnoBissexto:
    @staticmethod
    def now(timezone):
        assert timezone.key == "America/Bahia"
        return DateTime(2028, 11, 23)


@pytest.mark.parametrize(
    ("texto", "data_esperada"),
    [
        ("Comprei um açaí de 15 reais", "02/10/2026"),
        ("Comprei um café hoje por 8 reais", "02/10/2026"),
        ("Gastei 30 reais ontem no mercado", "01/10/2026"),
        ("Comprei um lanche anteontem por 20 reais", "30/09/2026"),
    ],
)
def test_registro_resolve_datas_relativas_e_ausentes(monkeypatch, texto, data_esperada):
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = RegistroFinanceiroFake(
        data="01/01/1999"
    )
    dependencias["registrar_movimentacao"].return_value = "Registrado"
    monkeypatch.setattr(telegram_bot, "datetime", DataRegistroFixa)

    bot.handler(criar_mensagem(texto))

    registro = dependencias["registrar_movimentacao"].call_args.args[1]
    assert registro.data == data_esperada
    assert registro.tipo == "gasto"
    assert registro.valor_total == 20.0
    assert registro.descricao == "Mercado"
    assert registro.parcelas == 1
    assert registro.categoria == "Outros"


def test_registro_ontem_considera_virada_de_mes(monkeypatch):
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = RegistroFinanceiroFake(
        data="01/01/1999"
    )
    dependencias["registrar_movimentacao"].return_value = "Registrado"
    monkeypatch.setattr(telegram_bot, "datetime", DataRegistroViradaMes)

    bot.handler(criar_mensagem("Gastei 30 reais ontem no mercado"))

    registro = dependencias["registrar_movimentacao"].call_args.args[1]
    assert registro.data == "30/09/2026"


def test_registro_ontem_considera_virada_de_ano(monkeypatch):
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = RegistroFinanceiroFake(
        data="01/01/1999"
    )
    dependencias["registrar_movimentacao"].return_value = "Registrado"
    monkeypatch.setattr(telegram_bot, "datetime", DataRegistroViradaAno)

    bot.handler(criar_mensagem("Gastei 30 reais ontem no mercado"))

    registro = dependencias["registrar_movimentacao"].call_args.args[1]
    assert registro.data == "31/12/2026"


@pytest.mark.parametrize(
    "texto",
    [
        "Comprei um tênis em 15/09/2026 por 200 reais",
        "Comprei um tênis dia 15 de setembro por 200 reais",
        "Comprei um tênis 15 de setembro de 2026 por 200 reais",
    ],
)
def test_registro_preserva_data_explicita_interpretada_pela_ia(monkeypatch, texto):
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = RegistroFinanceiroFake(
        data="15/09/2026"
    )
    dependencias["registrar_movimentacao"].return_value = "Registrado"
    monkeypatch.setattr(telegram_bot, "datetime", DataRegistroFixa)

    bot.handler(criar_mensagem(texto))

    registro = dependencias["registrar_movimentacao"].call_args.args[1]
    assert registro.data == "15/09/2026"


@pytest.mark.parametrize(
    ("texto", "data_esperada"),
    [
        ("gastei 20 reais dia 18/11", "18/11/2026"),
        ("gastei 20 reais no dia 18/11", "18/11/2026"),
        ("gastei 20 reais 18/11", "18/11/2026"),
        ("gastei 20 reais em 01/01", "01/01/2026"),
        ("gastei 20 reais dia 18/11/2025", "18/11/2025"),
        ("gastei 20 reais 18/11/2025", "18/11/2025"),
        ("gastei 20 reais dia 18/11/2026", "18/11/2026"),
    ],
)
def test_registro_data_numerica_prevalece_sobre_gemini(
    monkeypatch, texto, data_esperada
):
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = RegistroFinanceiroFake(
        data="01/01/1999"
    )
    monkeypatch.setattr(telegram_bot, "datetime", DataRegistroFixa)

    bot.handler(criar_mensagem(texto))

    registro = dependencias["registrar_movimentacao"].call_args.args[1]
    assert registro.data == data_esperada


def test_registro_aceita_29_fevereiro_em_ano_bissexto(monkeypatch):
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = RegistroFinanceiroFake(
        data="01/01/1999"
    )
    monkeypatch.setattr(telegram_bot, "datetime", DataRegistroAnoBissexto)

    bot.handler(criar_mensagem("gastei 20 reais dia 29/02"))

    registro = dependencias["registrar_movimentacao"].call_args.args[1]
    assert registro.data == "29/02/2028"


@pytest.mark.parametrize(
    "texto",
    [
        "gastei 20 reais dia 31/02",
        "gastei 20 reais dia 32/11",
        "gastei 20 reais em 32/11",
        "gastei 20 reais dia 00/10",
        "gastei 20 reais dia 15/13",
        "gastei 20 reais dia 31/02/2026",
        "gastei 20 reais dia 18/11/26",
    ],
)
def test_data_numerica_invalida_nao_vira_hoje_nem_e_gravada(monkeypatch, caplog, texto):
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = RegistroFinanceiroFake(
        data="02/10/2026"
    )
    monkeypatch.setattr(telegram_bot, "datetime", DataRegistroFixa)

    with caplog.at_level(logging.WARNING, logger="main"):
        bot.handler(criar_mensagem(texto))

    dependencias["registrar_movimentacao"].assert_not_called()
    bot.send_message.assert_any_call(CHAT_ID, "Data inválida. Use DD/MM ou DD/MM/AAAA.")
    assert "categoria=invalid_date" in caplog.text
    assert texto not in caplog.text


def test_data_numerica_invalida_e_informada_mesmo_se_ia_rejeitar_antes(monkeypatch):
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].side_effect = EntradaInvalidaError(
        "Data inválida. Use o formato DD/MM/AAAA."
    )
    monkeypatch.setattr(telegram_bot, "datetime", DataRegistroFixa)

    bot.handler(criar_mensagem("gastei 20 reais dia 31/02"))

    dependencias["registrar_movimentacao"].assert_not_called()
    bot.send_message.assert_any_call(CHAT_ID, "Data inválida. Use DD/MM ou DD/MM/AAAA.")


def test_par_numerico_ambiguo_nao_gera_erro_de_data(monkeypatch, caplog):
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = RegistroFinanceiroFake(
        data="01/01/1999"
    )
    dependencias["registrar_movimentacao"].return_value = "Registrado"
    monkeypatch.setattr(telegram_bot, "datetime", DataRegistroFixa)

    with caplog.at_level(logging.WARNING, logger="main"):
        bot.handler(criar_mensagem("paguei 20/20"))

    registro = dependencias["registrar_movimentacao"].call_args.args[1]
    assert registro.data == "02/10/2026"
    assert "categoria=invalid_date" not in caplog.text
    assert not any(
        chamada.args[1].startswith("Data inválida")
        for chamada in bot.send_message.call_args_list
    )


def test_erro_de_entrada_sem_data_numerica_mantem_resposta_generica():
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].side_effect = EntradaInvalidaError(
        "Valor inválido."
    )

    bot.handler(criar_mensagem("gastei zero reais no mercado"))

    dependencias["registrar_movimentacao"].assert_not_called()
    bot.send_message.assert_any_call(
        CHAT_ID, "Ops, ocorreu um erro ao processar o seu pedido."
    )


@pytest.mark.parametrize(
    "texto",
    ["paguei 3/12 parcelas", "paguei parcela 3/12", "paguei 1/2 do valor"],
)
def test_notacao_de_parcela_nao_e_interpretada_como_data(monkeypatch, texto):
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = RegistroFinanceiroFake(
        data="01/01/1999", parcelas=12
    )
    monkeypatch.setattr(telegram_bot, "datetime", DataRegistroFixa)

    bot.handler(criar_mensagem(texto))

    registro = dependencias["registrar_movimentacao"].call_args.args[1]
    assert registro.data == "02/10/2026"
    assert registro.parcelas == 12


def test_consulta_com_numeros_na_mensagem_nao_passa_pelo_resolvedor_de_data():
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = {
        "intencao": "consultar",
        "mes": "02",
        "ano": "2026",
    }

    bot.handler(criar_mensagem("quanto gastei em 31/02?"))

    dependencias["consultar_gastos_mes"].assert_called_once_with(
        dependencias["planilha"], "02", "2026"
    )
    dependencias["registrar_movimentacao"].assert_not_called()


def test_usuario_autorizado_com_consulta_chama_consultar_gastos_mes():
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = {
        "intencao": "consultar",
        "mes": "09",
        "ano": "2026",
    }
    dependencias["consultar_gastos_mes"].return_value = "Resumo do mês"

    bot.handler(criar_mensagem("quanto gastei em setembro de 2026?"))

    dependencias["interpretar_mensagem"].assert_called_once_with(
        "quanto gastei em setembro de 2026?"
    )
    dependencias["consultar_gastos_mes"].assert_called_once_with(
        dependencias["planilha"], "09", "2026"
    )
    dependencias["registrar_movimentacao"].assert_not_called()
    bot.send_message.assert_any_call(CHAT_ID, "Resumo do mês", parse_mode="Markdown")


def test_consulta_com_filtros_encaminha_parametros_sem_registrar():
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = {
        "intencao": "consultar",
        "mes": "08",
        "ano": "2026",
        "tipo": "receita",
        "categoria": "Outros",
        "forma_pagamento": "Pix",
    }
    dependencias["consultar_gastos_mes"].return_value = "Resumo de receitas"

    bot.handler(criar_mensagem("receitas por Pix em agosto de 2026"))

    dependencias["consultar_gastos_mes"].assert_called_once_with(
        dependencias["planilha"],
        "08",
        "2026",
        tipo="receita",
        categoria="Outros",
        forma_pagamento="Pix",
    )
    dependencias["registrar_movimentacao"].assert_not_called()
    bot.send_message.assert_any_call(
        CHAT_ID, "Resumo de receitas", parse_mode="Markdown"
    )


def test_consulta_mensal_encaminha_conta_cartao_sem_mudar_contrato():
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = {
        "intencao": "consultar",
        "mes": "08",
        "ano": "2026",
        "conta_cartao": "Nubank",
    }

    bot.handler(criar_mensagem("gastos no Nubank em agosto de 2026"))

    dependencias["consultar_gastos_mes"].assert_called_once_with(
        dependencias["planilha"], "08", "2026", conta_cartao="Nubank"
    )
    dependencias["registrar_movimentacao"].assert_not_called()


@pytest.mark.parametrize(
    ("texto", "dados", "inicio", "fim"),
    [
        (
            "gastos no mês anterior",
            {"mes": "01", "ano": "1999"},
            date(2026, 12, 1),
            date(2026, 12, 31),
        ),
        (
            "receitas neste ano",
            {"mes": "01", "ano": "1999"},
            date(2027, 1, 1),
            date(2027, 12, 31),
        ),
        (
            "gastos nos últimos 3 dias",
            {"mes": "01", "ano": "1999"},
            date(2026, 12, 30),
            date(2027, 1, 1),
        ),
        (
            "gastos de 28/02/2024 a 01/03/2024",
            {
                "periodo": {
                    "tipo": "intervalo",
                    "inicio": "28/02/2024",
                    "fim": "01/03/2024",
                }
            },
            date(2024, 2, 28),
            date(2024, 3, 1),
        ),
    ],
)
def test_consulta_periodo_encaminha_limites_deterministicos(
    monkeypatch, texto, dados, inicio, fim
):
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = {
        "intencao": "consultar",
        **dados,
    }
    monkeypatch.setattr(telegram_bot, "data_atual_bahia", lambda: date(2027, 1, 1))

    bot.handler(criar_mensagem(texto))

    dependencias["consultar_gastos_mes"].assert_called_once_with(
        dependencias["planilha"], None, None, inicio=inicio, fim=fim
    )
    dependencias["registrar_movimentacao"].assert_not_called()


def test_consulta_periodo_invalido_nao_chama_planilha(monkeypatch):
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = {
        "intencao": "consultar",
        "periodo": {"tipo": "ultimos_dias", "dias": 0},
    }
    monkeypatch.setattr(telegram_bot, "data_atual_bahia", lambda: date(2027, 1, 1))

    bot.handler(criar_mensagem("gastos nos últimos 0 dias"))

    dependencias["consultar_gastos_mes"].assert_not_called()
    assert bot.send_message.call_args_list[-1].args == (
        CHAT_ID,
        "Ops, ocorreu um erro ao processar o seu pedido.",
    )


@pytest.mark.parametrize(
    "texto",
    [
        "gastos deste mês e do mês anterior",
        "gastos dos últimos 7 dias e últimos 30 dias",
        "gastos de janeiro de 2026 e deste mês",
        "gastos de janeiro de 2026 e fevereiro de 2026",
        "gastos em 2025 e em 2026",
        "gastos de 01/01/2026 a 31/01/2026 e deste mês",
        "gastos de 01/01/2026 a 31/01/2026 e de 01/02/2026 a 28/02/2026",
        "Gastos neste mês comparados ao intervalo de 01/01/2026 a 31/01/2026",
        "Gastos em janeiro e fevereiro de 2026",
        "Gastos de 01/01/2026 a 31/01/2026 e de 01/02/2026",
    ],
)
def test_consulta_com_periodos_conflitantes_solicita_um_periodo_sem_ler_planilha(texto):
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = {
        "intencao": "consultar",
        "mes": "01",
        "ano": "2026",
    }

    bot.handler(criar_mensagem(texto))

    dependencias["consultar_gastos_mes"].assert_not_called()
    dependencias["registrar_movimentacao"].assert_not_called()
    bot.send_message.assert_any_call(CHAT_ID, telegram_bot.MENSAGEM_PERIODO_CONFLITANTE)


@pytest.mark.parametrize(
    "texto",
    [
        "gastos de 01/01/2026 a 31/01/2026 deste mês",
        "gastos deste mês de 01/01/2026 a 31/01/2026",
    ],
)
def test_intervalo_explicito_prevalece_sobre_referencia_relativa_incidental(
    monkeypatch, texto
):
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = {
        "intencao": "consultar",
        "mes": "12",
        "ano": "2025",
    }
    monkeypatch.setattr(telegram_bot, "data_atual_bahia", lambda: date(2026, 1, 15))

    bot.handler(criar_mensagem(texto))

    dependencias["consultar_gastos_mes"].assert_called_once_with(
        dependencias["planilha"],
        None,
        None,
        inicio=date(2026, 1, 1),
        fim=date(2026, 1, 31),
    )


@pytest.mark.parametrize(
    ("texto", "inicio", "fim"),
    [
        ("gastos deste mês", date(2027, 1, 1), date(2027, 1, 31)),
        ("gastos no mês anterior", date(2026, 12, 1), date(2026, 12, 31)),
    ],
)
def test_periodo_relativo_textual_prevalece_sobre_intervalo_errado_do_gemini(
    monkeypatch, texto, inicio, fim
):
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = {
        "intencao": "consultar",
        "periodo": {
            "tipo": "intervalo",
            "inicio": "01/02/2025",
            "fim": "28/02/2025",
        },
    }
    monkeypatch.setattr(telegram_bot, "data_atual_bahia", lambda: date(2027, 1, 15))

    bot.handler(criar_mensagem(texto))

    dependencias["consultar_gastos_mes"].assert_called_once_with(
        dependencias["planilha"], None, None, inicio=inicio, fim=fim
    )
    dependencias["registrar_movimentacao"].assert_not_called()


def test_intervalo_explicito_textual_prevalece_sobre_intervalo_errado_do_gemini(
    monkeypatch,
):
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = {
        "intencao": "consultar",
        "periodo": {
            "tipo": "intervalo",
            "inicio": "01/02/2025",
            "fim": "28/02/2025",
        },
    }
    monkeypatch.setattr(telegram_bot, "data_atual_bahia", lambda: date(2027, 1, 15))

    bot.handler(criar_mensagem("gastos de 01/01/2026 a 31/01/2026"))

    dependencias["consultar_gastos_mes"].assert_called_once_with(
        dependencias["planilha"],
        None,
        None,
        inicio=date(2026, 1, 1),
        fim=date(2026, 1, 31),
    )


def test_periodo_da_ia_e_usado_sem_especificacao_deterministica(monkeypatch):
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = {
        "intencao": "consultar",
        "periodo": {"tipo": "ano", "ano": "2025"},
    }
    monkeypatch.setattr(telegram_bot, "data_atual_bahia", lambda: date(2027, 1, 15))

    bot.handler(criar_mensagem("mostre meus gastos do ano solicitado"))

    dependencias["consultar_gastos_mes"].assert_called_once_with(
        dependencias["planilha"],
        None,
        None,
        inicio=date(2025, 1, 1),
        fim=date(2025, 12, 31),
    )


class DataFixa:
    @staticmethod
    def now(_timezone):
        return SimpleNamespace(month=9, year=2026)


@pytest.mark.parametrize(
    "texto",
    [
        "quanto gastei esse mês?",
        "quanto gastei este mês?",
        "meus gastos desse mês",
        "quanto gastei neste mês?",
        "meus gastos deste mês",
        "gastos do mês atual",
    ],
)
def test_consulta_relativa_mes_atual_usa_periodo_da_aplicacao(monkeypatch, texto):
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = {
        "intencao": "consultar",
        "mes": "01",
        "ano": "1999",
    }
    dependencias["consultar_gastos_mes"].return_value = "Resumo do mês"
    monkeypatch.setattr(telegram_bot, "datetime", DataFixa)

    bot.handler(criar_mensagem(texto))

    dependencias["interpretar_mensagem"].assert_called_once_with(texto)
    dependencias["consultar_gastos_mes"].assert_called_once_with(
        dependencias["planilha"], "09", "2026"
    )
    dependencias["registrar_movimentacao"].assert_not_called()


def test_consulta_explicita_preserva_periodo_inferido_pela_ia(monkeypatch):
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = {
        "intencao": "consultar",
        "mes": "06",
        "ano": "2026",
    }
    dependencias["consultar_gastos_mes"].return_value = "Resumo de junho"
    monkeypatch.setattr(telegram_bot, "datetime", DataFixa)

    bot.handler(criar_mensagem("quanto gastei em junho de 2026?"))

    dependencias["consultar_gastos_mes"].assert_called_once_with(
        dependencias["planilha"], "06", "2026"
    )
    dependencias["registrar_movimentacao"].assert_not_called()


def test_intencao_inesperada_envia_mensagem_segura():
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = {"intencao": "desconhecida"}

    bot.handler(criar_mensagem("mensagem ambigua"))

    dependencias["interpretar_mensagem"].assert_called_once_with("mensagem ambigua")
    dependencias["registrar_movimentacao"].assert_not_called()
    dependencias["consultar_gastos_mes"].assert_not_called()
    assert bot.send_message.call_args_list[-1].args == (
        CHAT_ID,
        "Não consegui entender se você quer registrar ou consultar uma informação.",
    )


def test_falha_da_ia_envia_fallback_e_nao_chama_planilha(caplog):
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].side_effect = RuntimeError("falha Gemini")
    texto_mensagem = "paguei 987654321 no mercado secreto"

    with caplog.at_level(logging.ERROR, logger="main"):
        bot.handler(criar_mensagem(texto_mensagem))

    dependencias["interpretar_mensagem"].assert_called_once_with(texto_mensagem)
    dependencias["registrar_movimentacao"].assert_not_called()
    dependencias["consultar_gastos_mes"].assert_not_called()
    assert bot.send_message.call_args_list[-1].args == (
        CHAT_ID,
        "Ops, ocorreu um erro ao processar o seu pedido.",
    )
    assert texto_mensagem not in caplog.text
    assert "987654321" not in caplog.text


@pytest.mark.parametrize(
    ("erro", "mensagem_esperada"),
    [
        (
            IAQuotaExcedidaError("limite atingido"),
            "A FinanceirAne atingiu temporariamente o limite de uso da IA. Tente novamente mais tarde.",
        ),
        (
            IAIndisponivelError("timeout"),
            "A IA está temporariamente indisponível. Tente novamente em alguns instantes.",
        ),
        (
            IAErroInesperado("falha inesperada"),
            "Ops, ocorreu um erro ao processar o seu pedido.",
        ),
        (
            InterpretacaoIAError("resposta bruta 987654321 segredo"),
            "Ops, ocorreu um erro ao processar o seu pedido.",
        ),
    ],
)
def test_falha_conhecida_da_ia_envia_resposta_segura_sem_chamar_planilha(
    erro, mensagem_esperada, caplog
):
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].side_effect = erro

    with caplog.at_level(logging.ERROR, logger="main"):
        bot.handler(criar_mensagem("paguei 987654321 no mercado secreto"))

    bot.send_message.assert_any_call(CHAT_ID, mensagem_esperada)
    dependencias["interpretar_mensagem"].assert_called_once()
    dependencias["registrar_movimentacao"].assert_not_called()
    dependencias["consultar_gastos_mes"].assert_not_called()
    assert "987654321" not in caplog.text
    assert "mercado secreto" not in caplog.text


def test_falha_ao_registrar_movimentacao_envia_fallback_seguro(caplog):
    bot, dependencias = preparar_handler()
    registro = RegistroFinanceiroFake()
    dependencias["interpretar_mensagem"].return_value = registro
    dependencias["registrar_movimentacao"].side_effect = RuntimeError("falha planilha")

    with caplog.at_level(logging.ERROR, logger="main"):
        bot.handler(criar_mensagem("gastei 30 no mercado em 15/09/2026"))

    dependencias["registrar_movimentacao"].assert_called_once_with(
        dependencias["planilha"], registro
    )
    dependencias["consultar_gastos_mes"].assert_not_called()
    assert bot.send_message.call_args_list[-1].args == (
        CHAT_ID,
        "Ops, ocorreu um erro ao processar o seu pedido.",
    )
    assert "gastei 30 no mercado em 15/09/2026" not in caplog.text
    assert "token-ficticio" not in caplog.text


def test_falha_ao_consultar_gastos_envia_fallback_seguro(caplog):
    bot, dependencias = preparar_handler()
    dependencias["interpretar_mensagem"].return_value = {
        "intencao": "consultar",
        "mes": "09",
        "ano": "2026",
    }
    dependencias["consultar_gastos_mes"].side_effect = RuntimeError("falha consulta")

    with caplog.at_level(logging.ERROR, logger="main"):
        bot.handler(criar_mensagem("quanto gastei em setembro?"))

    dependencias["consultar_gastos_mes"].assert_called_once_with(
        dependencias["planilha"], "09", "2026"
    )
    dependencias["registrar_movimentacao"].assert_not_called()
    assert bot.send_message.call_args_list[-1].args == (
        CHAT_ID,
        "Ops, ocorreu um erro ao processar o seu pedido.",
    )
    assert "quanto gastei em setembro?" not in caplog.text


def test_criar_bot_conecta_planilha_registra_handlers_e_nao_inicia_polling():
    bot = FakeBot()
    telebot_modulo = criar_modulo("telebot", TeleBot=Mock(return_value=bot))
    planilha = object()
    config_modulo = criar_modulo(
        "financeirane.config", APP_ENV="production", TELEGRAM_TOKEN="token-ficticio"
    )
    sheets_modulo = criar_modulo(
        "financeirane.sheets_service", conectar_planilha=Mock(return_value=planilha)
    )

    with (
        patch.dict(
            sys.modules,
            {
                "telebot": telebot_modulo,
                "financeirane.config": config_modulo,
                "financeirane.sheets_service": sheets_modulo,
            },
        ),
        patch.object(telegram_bot, "registrar_handlers") as registrar_handlers,
    ):
        resultado = telegram_bot.criar_bot()

    assert resultado is bot
    sheets_modulo.conectar_planilha.assert_called_once_with()
    telebot_modulo.TeleBot.assert_called_once_with("token-ficticio")
    registrar_handlers.assert_called_once_with(bot, planilha)
    assert not hasattr(bot, "infinity_polling") or not bot.infinity_polling.called


def test_criar_bot_loga_ambiente_ativo(caplog):
    bot = FakeBot()
    telebot_modulo = criar_modulo("telebot", TeleBot=Mock(return_value=bot))
    planilha = object()
    config_modulo = criar_modulo(
        "financeirane.config", APP_ENV="production", TELEGRAM_TOKEN="token-ficticio"
    )
    sheets_modulo = criar_modulo(
        "financeirane.sheets_service", conectar_planilha=Mock(return_value=planilha)
    )

    with (
        patch.dict(
            sys.modules,
            {
                "telebot": telebot_modulo,
                "financeirane.config": config_modulo,
                "financeirane.sheets_service": sheets_modulo,
            },
        ),
        patch.object(telegram_bot, "registrar_handlers"),
        caplog.at_level(logging.INFO, logger="main"),
    ):
        telegram_bot.criar_bot()

    assert "operacao=inicializar_bot ambiente=production" in caplog.text
    assert "token-ficticio" not in caplog.text


def test_importar_main_nao_inicia_polling(monkeypatch):
    iniciar = Mock()
    monkeypatch.setattr(package_main, "main", iniciar)

    importlib.reload(main)

    iniciar.assert_not_called()


def test_package_main_configura_logging_cria_bot_e_inicia_polling(monkeypatch):
    bot = SimpleNamespace(infinity_polling=Mock())
    configurar_logging = Mock()
    criar_bot = Mock(return_value=bot)
    monkeypatch.setattr(package_main, "configurar_logging", configurar_logging)
    monkeypatch.setattr(package_main, "criar_bot", criar_bot)

    package_main.main()

    configurar_logging.assert_called_once_with()
    criar_bot.assert_called_once_with()
    bot.infinity_polling.assert_called_once_with()


def test_root_main_delega_para_package_main(monkeypatch):
    iniciar = Mock()
    monkeypatch.setattr(main.package_main, "main", iniciar)

    main.main()

    iniciar.assert_called_once_with()


def test_python_m_financeirane_delega_para_package_main(monkeypatch):
    iniciar = Mock()
    monkeypatch.setattr(package_main, "main", iniciar)

    runpy.run_module("financeirane", run_name="__main__")

    iniciar.assert_called_once_with()
