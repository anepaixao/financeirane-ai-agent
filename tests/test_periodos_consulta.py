from datetime import date, datetime

import pytest

from financeirane.domain.exceptions import EntradaInvalidaError
from financeirane.domain.periodos_consulta import (
    resolver_intervalo_consulta,
    validar_especificacao_periodo,
)


@pytest.mark.parametrize(
    ("especificacao", "referencia", "esperado"),
    [
        (
            {"mes": "02", "ano": "2028"},
            date(2026, 1, 1),
            (date(2028, 2, 1), date(2028, 2, 29)),
        ),
        (
            {"periodo": {"tipo": "mes_atual"}},
            date(2026, 3, 15),
            (date(2026, 3, 1), date(2026, 3, 31)),
        ),
        (
            {"periodo": {"tipo": "mes_anterior"}},
            date(2027, 1, 1),
            (date(2026, 12, 1), date(2026, 12, 31)),
        ),
        (
            {"periodo": {"tipo": "ano_atual"}},
            date(2028, 2, 29),
            (date(2028, 1, 1), date(2028, 12, 31)),
        ),
        (
            {"periodo": {"tipo": "ano", "ano": "2024"}},
            date(2026, 1, 1),
            (date(2024, 1, 1), date(2024, 12, 31)),
        ),
        (
            {
                "periodo": {
                    "tipo": "intervalo",
                    "inicio": "28/02/2024",
                    "fim": "01/03/2024",
                }
            },
            date(2026, 1, 1),
            (date(2024, 2, 28), date(2024, 3, 1)),
        ),
        (
            {"periodo": {"tipo": "ultimos_dias", "dias": 3}},
            date(2027, 1, 1),
            (date(2026, 12, 30), date(2027, 1, 1)),
        ),
        (
            {"periodo": {"tipo": "hoje"}},
            date(2026, 12, 15),
            (date(2026, 12, 15), date(2026, 12, 15)),
        ),
        (
            {"periodo": {"tipo": "proximos_dias", "dias": 3}},
            date(2026, 12, 31),
            (date(2026, 12, 31), date(2027, 1, 2)),
        ),
        (
            {"periodo": {"tipo": "data", "data": "29/02/2028"}},
            date(2026, 12, 15),
            (date(2028, 2, 29), date(2028, 2, 29)),
        ),
    ],
)
def test_resolver_intervalo_consulta_limites_inclusivos(
    especificacao, referencia, esperado
):
    assert resolver_intervalo_consulta(especificacao, referencia) == esperado


@pytest.mark.parametrize(
    "especificacao",
    [
        {"mes": "13", "ano": "2026"},
        {"periodo": {"tipo": "intervalo", "inicio": "31/02/2026", "fim": "01/03/2026"}},
        {"periodo": {"tipo": "intervalo", "inicio": "02/03/2026", "fim": "01/03/2026"}},
        {"periodo": {"tipo": "intervalo", "inicio": "1/03/2026", "fim": "02/03/2026"}},
        {"periodo": {"tipo": "intervalo", "inicio": "01/03", "fim": "02/03"}},
        {"periodo": {"tipo": "ano", "ano": "２０２６"}},
        {"periodo": {"tipo": "ultimos_dias", "dias": 0}},
        {"periodo": {"tipo": "ultimos_dias", "dias": True}},
        {"periodo": {"tipo": "ultimos_dias", "dias": 3661}},
        {"periodo": {"tipo": "proximos_dias", "dias": 0}},
        {"periodo": {"tipo": "proximos_dias", "dias": True}},
        {"periodo": {"tipo": "data", "data": "31/02/2026"}},
        {"periodo": {"tipo": "mes_atual", "ano": "2026"}},
        {"periodo": {"tipo": "inesperado"}},
        {"mes": "03", "ano": "2026", "periodo": {"tipo": "mes_atual"}},
    ],
)
def test_validar_especificacao_periodo_rejeita_ambiguos_e_invalidos(especificacao):
    with pytest.raises(EntradaInvalidaError):
        validar_especificacao_periodo(especificacao)


@pytest.mark.parametrize("referencia", [None, "2026-01-01", datetime(2026, 1, 1)])
def test_resolver_intervalo_rejeita_referencia_nao_date(referencia):
    with pytest.raises(EntradaInvalidaError, match="referência"):
        resolver_intervalo_consulta({"periodo": {"tipo": "mes_atual"}}, referencia)
