import calendar
import re
from datetime import date, datetime, timedelta

from financeirane.domain.exceptions import EntradaInvalidaError
from financeirane.domain.validators import validar_periodo_consulta

DATA_CONSULTA = re.compile(r"[0-9]{2}/[0-9]{2}/[1-9][0-9]{3}")
ANO_CONSULTA = re.compile(r"[1-9][0-9]{3}")
TIPOS_PERIODO = {
    "mes_atual": set(),
    "mes_anterior": set(),
    "ano_atual": set(),
    "ano": {"ano"},
    "intervalo": {"inicio", "fim"},
    "ultimos_dias": {"dias"},
    "hoje": set(),
    "data": {"data"},
    "proximos_dias": {"dias"},
}


def data_consulta(texto):
    if not isinstance(texto, str) or DATA_CONSULTA.fullmatch(texto) is None:
        raise EntradaInvalidaError("Data de consulta inválida. Use DD/MM/AAAA.")
    try:
        return datetime.strptime(texto, "%d/%m/%Y").date()
    except ValueError as exc:
        raise EntradaInvalidaError("Data de consulta inválida.") from exc


def intervalo_mes(mes, ano):
    validar_periodo_consulta(mes, ano)
    ano_num, mes_num = int(ano), int(mes)
    return date(ano_num, mes_num, 1), date(
        ano_num, mes_num, calendar.monthrange(ano_num, mes_num)[1]
    )


def validar_especificacao_periodo(dados):
    if "periodo" not in dados:
        if set(dados) != {"mes", "ano"}:
            raise EntradaInvalidaError("Período de consulta inválido.")
        validar_periodo_consulta(dados["mes"], dados["ano"])
        return

    if set(dados) != {"periodo"} or not isinstance(dados["periodo"], dict):
        raise EntradaInvalidaError("Período de consulta inválido.")
    periodo = dados["periodo"]
    tipo = periodo.get("tipo")
    if not isinstance(tipo, str) or tipo not in TIPOS_PERIODO:
        raise EntradaInvalidaError("Tipo de período inválido.")
    if set(periodo) != {"tipo"} | TIPOS_PERIODO[tipo]:
        raise EntradaInvalidaError("Campos do período inválidos.")
    if tipo == "ano" and (
        not isinstance(periodo["ano"], str)
        or ANO_CONSULTA.fullmatch(periodo["ano"]) is None
    ):
        raise EntradaInvalidaError("Ano de consulta inválido.")
    if tipo == "intervalo":
        inicio = data_consulta(periodo["inicio"])
        fim = data_consulta(periodo["fim"])
        if inicio > fim:
            raise EntradaInvalidaError("Intervalo de consulta inválido.")
    if tipo == "data":
        data_consulta(periodo["data"])
    if tipo in {"ultimos_dias", "proximos_dias"} and (
        type(periodo["dias"]) is not int or not 1 <= periodo["dias"] <= 3660
    ):
        raise EntradaInvalidaError("Quantidade de dias inválida.")


def resolver_intervalo_consulta(dados, data_referencia):
    validar_especificacao_periodo(dados)
    if type(data_referencia) is not date:
        raise EntradaInvalidaError("Data de referência inválida.")

    if "periodo" not in dados:
        return intervalo_mes(dados["mes"], dados["ano"])

    periodo = dados["periodo"]
    tipo = periodo["tipo"]
    if tipo == "intervalo":
        return data_consulta(periodo["inicio"]), data_consulta(periodo["fim"])
    if tipo == "data":
        data_alvo = data_consulta(periodo["data"])
        return data_alvo, data_alvo
    if tipo == "hoje":
        return data_referencia, data_referencia
    if tipo == "ultimos_dias":
        try:
            return data_referencia - timedelta(
                days=periodo["dias"] - 1
            ), data_referencia
        except OverflowError as exc:
            raise EntradaInvalidaError("Período fora do intervalo de datas.") from exc
    if tipo == "proximos_dias":
        try:
            return data_referencia, data_referencia + timedelta(
                days=periodo["dias"] - 1
            )
        except OverflowError as exc:
            raise EntradaInvalidaError("Período fora do intervalo de datas.") from exc

    if tipo == "ano":
        ano = int(periodo["ano"])
    elif tipo == "ano_atual":
        ano = data_referencia.year
    else:
        ano = data_referencia.year
        mes = data_referencia.month
        if tipo == "mes_anterior":
            mes -= 1
            if mes == 0:
                mes, ano = 12, ano - 1
        return intervalo_mes(f"{mes:02d}", str(ano))
    return date(ano, 1, 1), date(ano, 12, 31)
