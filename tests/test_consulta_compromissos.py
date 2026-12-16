from datetime import date, datetime
from decimal import Decimal
from unittest.mock import Mock
from uuid import UUID

import pytest

from financeirane.domain.compromissos import CompromissoFinanceiro
from financeirane.domain.exceptions import EntradaInvalidaError
from financeirane.repositories.compromissos import CompromissoIdentificado
from financeirane.services.consulta_compromissos import consultar_compromissos

REFERENCIA = date(2026, 12, 15)


def item(numero, vencimento, valor, status="pendente", descricao="Conta"):
    return CompromissoIdentificado(
        UUID(int=numero),
        CompromissoFinanceiro(descricao, Decimal(valor), vencimento, "conta", status),
    )


@pytest.fixture
def repositorio():
    return Mock(
        listar=Mock(
            return_value=[
                item(3, date(2026, 12, 16), "116.50", descricao="Luz"),
                item(2, date(2026, 12, 14), "0.01", descricao="[Aluguel]"),
                item(1, date(2026, 12, 14), "1234.56", status="pago"),
                item(4, date(2027, 1, 1), "10000.00"),
            ]
        )
    )


@pytest.mark.parametrize(
    ("status", "quantidade", "total"),
    [
        ("todos", 4, "11351.07"),
        ("pendente", 3, "10116.51"),
        ("pago", 1, "1234.56"),
        ("atrasados", 1, "0.01"),
    ],
)
def test_filtros_status_e_total_exato(repositorio, status, quantidade, total):
    resposta = consultar_compromissos(
        repositorio, status=status, especificacao=None, data_referencia=REFERENCIA
    )
    assert f"Quantidade: {quantidade}" in resposta
    assert f"R$ {total}" in resposta
    assert "Período: todos os vencimentos" in resposta
    assert f"Status: {status}" in resposta
    if status == "todos":
        assert (
            resposta.find("R$ 1234.56")
            < resposta.find("R$ 0.01")
            < resposta.find("Luz")
        )
    if status in {"todos", "pendente", "atrasados"}:
        assert "\\[Aluguel]" in resposta
    repositorio.salvar.assert_not_called()
    repositorio.atualizar.assert_not_called()


@pytest.mark.parametrize(
    ("periodo", "quantidade"),
    [
        ({"periodo": {"tipo": "hoje"}}, 0),
        ({"periodo": {"tipo": "proximos_dias", "dias": 2}}, 1),
        ({"periodo": {"tipo": "mes_atual"}}, 2),
        ({"mes": "12", "ano": "2026"}, 2),
        ({"periodo": {"tipo": "data", "data": "01/01/2027"}}, 1),
        (
            {
                "periodo": {
                    "tipo": "intervalo",
                    "inicio": "14/12/2026",
                    "fim": "01/01/2027",
                }
            },
            3,
        ),
    ],
)
def test_periodos_inclusivos(repositorio, periodo, quantidade):
    resposta = consultar_compromissos(
        repositorio,
        status="pendente",
        especificacao=periodo,
        data_referencia=REFERENCIA,
    )
    assert f"Quantidade: {quantidade}" in resposta


@pytest.mark.parametrize(
    ("status", "periodo", "referencia"),
    [
        ("desconhecido", None, REFERENCIA),
        ("todos", {"periodo": {"tipo": "proximos_dias", "dias": 0}}, REFERENCIA),
        ("todos", {"mes": "13", "ano": "2026"}, REFERENCIA),
        ("todos", None, datetime(2026, 12, 15)),
    ],
)
def test_entrada_invalida_nao_acessa_repositorio(
    repositorio, status, periodo, referencia
):
    with pytest.raises(EntradaInvalidaError):
        consultar_compromissos(
            repositorio,
            status=status,
            especificacao=periodo,
            data_referencia=referencia,
        )
    repositorio.listar.assert_not_called()


def test_resposta_extensa_preserva_total_e_contagem():
    repositorio = Mock(
        listar=Mock(
            return_value=[
                item(numero, date(2026, 12, 16), "0.01", descricao="Conta [x]" * 50)
                for numero in range(1, 80)
            ]
        )
    )
    resposta = consultar_compromissos(
        repositorio, status="todos", especificacao=None, data_referencia=REFERENCIA
    )
    assert "Quantidade: 79" in resposta
    assert "R$ 0.79" in resposta
    assert "listagem reduzida" in resposta
    assert len(resposta.encode("utf-16-le")) // 2 <= 4096


def test_falha_de_leitura_e_propagada_sem_escrita():
    repositorio = Mock(listar=Mock(side_effect=RuntimeError("falha externa")))
    with pytest.raises(RuntimeError, match="falha externa"):
        consultar_compromissos(
            repositorio, status="todos", especificacao=None, data_referencia=REFERENCIA
        )
    repositorio.salvar.assert_not_called()
    repositorio.atualizar.assert_not_called()


def test_vencimento_hoje_separa_pendentes_pagos_e_atrasados():
    repositorio = Mock(
        listar=Mock(
            return_value=[
                item(1, REFERENCIA, "0.01", status="pendente"),
                item(2, REFERENCIA, "116.50", status="pago"),
                item(3, date(2026, 12, 14), "1234.56", status="pago"),
            ]
        )
    )
    periodo = {"periodo": {"tipo": "hoje"}}
    pendentes = consultar_compromissos(
        repositorio,
        status="pendente",
        especificacao=periodo,
        data_referencia=REFERENCIA,
    )
    pagos = consultar_compromissos(
        repositorio, status="pago", especificacao=periodo, data_referencia=REFERENCIA
    )
    atrasados = consultar_compromissos(
        repositorio, status="atrasados", especificacao=None, data_referencia=REFERENCIA
    )
    assert "Quantidade: 1" in pendentes and "R$ 0.01" in pendentes
    assert "(atrasado)" not in pendentes
    assert "Quantidade: 1" in pagos and "R$ 116.50" in pagos
    assert "Quantidade: 0" in atrasados
    repositorio.salvar.assert_not_called()
    repositorio.atualizar.assert_not_called()
