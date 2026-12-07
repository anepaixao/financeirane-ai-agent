import calendar
import logging
import re
import time
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

import gspread
from gspread.exceptions import APIError

from financeirane.config import (
    APP_ENV,
    CATEGORIAS_PERMITIDAS,
    FORMAS_PAGAMENTO_PERMITIDAS,
    GOOGLE_CREDENTIALS_FILE,
    MAX_PARCELAS,
    SPREADSHEET_ID,
    SPREADSHEET_NAME,
    TIPOS_PERMITIDOS,
)
from financeirane.domain.exceptions import EntradaInvalidaError
from financeirane.domain.validators import validar_periodo_consulta
from financeirane.logging_config import duracao_ms, iniciar_medicao

MAX_TENTATIVAS_ESCRITA = 3
TEMPO_ESPERA_INICIAL = 2
STATUS_TRANSIENTES = {408, 429, 500, 502, 503, 504}
logger = logging.getLogger("sheets_service")
CENTAVOS_POR_REAL = Decimal("100")
VALOR_BRASILEIRO = re.compile(
    r"(?:[0-9]+(?:,[0-9]{1,2})?|[1-9][0-9]{0,2}(?:\.[0-9]{3})+,[0-9]{1,2})"
)
VALOR_PONTO_DECIMAL = re.compile(r"[0-9]+\.[0-9]{1,2}")


class PlanilhaEscritaError(Exception):
    pass


def conectar_planilha():
    inicio = iniciar_medicao()
    logger.info("Conectando ao Google Planilhas. operacao=conectar_planilha")
    gc = gspread.service_account(filename=GOOGLE_CREDENTIALS_FILE)
    if SPREADSHEET_ID:
        planilha = gc.open_by_key(SPREADSHEET_ID).sheet1
    else:
        planilha = gc.open(SPREADSHEET_NAME).sheet1
    logger.info(
        "Conectado à planilha configurada. operacao=conectar_planilha ambiente=%s duracao_ms=%s",
        APP_ENV,
        duracao_ms(inicio),
    )
    return planilha


def calcular_data_parcela(data_original, meses_a_adicionar):
    data_base = datetime.strptime(data_original, "%d/%m/%Y")
    mes = data_base.month + meses_a_adicionar
    ano = data_base.year + (mes - 1) // 12
    mes = (mes - 1) % 12 + 1
    ultimo_dia = calendar.monthrange(ano, mes)[1]
    dia = min(data_base.day, ultimo_dia)
    return datetime(ano, mes, dia).strftime("%d/%m/%Y")


def texto_seguro_planilha(valor):
    texto = str(valor or "").replace("\n", " ").strip()
    if texto.startswith(("=", "+", "-", "@")):
        return f"'{texto}"
    return texto


def valor_em_centavos(valor):
    return int(
        (Decimal(str(valor)) * CENTAVOS_POR_REAL).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )


def formatar_centavos(valor_centavos):
    reais, centavos = divmod(valor_centavos, 100)
    return f"{reais},{centavos:02d}"


def ler_valor_monetario(valor):
    if not isinstance(valor, str):
        raise ValueError("Formato monetário inválido.")
    texto = valor.strip()
    if texto.startswith("R$"):
        texto = texto[2:].strip()
    if VALOR_BRASILEIRO.fullmatch(texto):
        normalizado = texto.replace(".", "").replace(",", ".")
    elif VALOR_PONTO_DECIMAL.fullmatch(texto):
        normalizado = texto
    else:
        raise ValueError("Formato monetário inválido.")
    quantia = Decimal(normalizado)
    if not quantia.is_finite() or quantia <= 0:
        raise ValueError("Valor monetário inválido.")
    return quantia


def normalizar_categoria(categoria):
    return categoria if categoria in CATEGORIAS_PERMITIDAS else "Outros"


def normalizar_tipo(tipo):
    tipo_normalizado = str(tipo or "gasto").lower().strip()
    return tipo_normalizado if tipo_normalizado in TIPOS_PERMITIDOS else "gasto"


def obter_status_code_google(erro):
    resposta = getattr(erro, "response", None)
    if resposta is None:
        return None
    return getattr(resposta, "status_code", None)


def erro_transiente_google(erro):
    if isinstance(erro, APIError):
        status_code = obter_status_code_google(erro)
        return status_code in STATUS_TRANSIENTES

    nome_erro = erro.__class__.__name__.lower()
    return "timeout" in nome_erro or "connection" in nome_erro


def inserir_linhas_com_retry(planilha, linhas):
    ultima_excecao = None
    inicio = iniciar_medicao()

    for tentativa in range(1, MAX_TENTATIVAS_ESCRITA + 1):
        try:
            planilha.append_rows(linhas)
            logger.info(
                "Lote escrito no Google Sheets. operacao=inserir_linhas tentativa=%s total_linhas=%s duracao_ms=%s",
                tentativa,
                len(linhas),
                duracao_ms(inicio),
            )
            return
        except Exception as exc:
            ultima_excecao = exc

            if not erro_transiente_google(exc) or tentativa == MAX_TENTATIVAS_ESCRITA:
                logger.exception(
                    "Falha definitiva ao escrever lote no Google Sheets. operacao=inserir_linhas tentativa=%s total_linhas=%s erro=%s duracao_ms=%s",
                    tentativa,
                    len(linhas),
                    exc.__class__.__name__,
                    duracao_ms(inicio),
                )
                raise PlanilhaEscritaError(
                    f"Falha ao escrever lote na planilha após {tentativa} tentativa(s)."
                ) from exc

            tempo_espera = TEMPO_ESPERA_INICIAL * (2 ** (tentativa - 1))
            logger.warning(
                "Falha temporária ao escrever lote no Google Sheets. "
                "tentativa=%s/%s nova_tentativa_em=%ss erro=%s",
                tentativa,
                MAX_TENTATIVAS_ESCRITA,
                tempo_espera,
                exc.__class__.__name__,
            )
            time.sleep(tempo_espera)

    raise PlanilhaEscritaError(
        "Falha inesperada ao escrever lote na planilha."
    ) from ultima_excecao


def registrar_movimentacao(planilha, dados):
    data_original = dados.data

    tipo = dados.tipo

    raw_valor = dados.valor_total
    logger.debug(
        "Valor recebido da IA para registro. operacao=preparar_registro tipo_python=%s",
        type(raw_valor).__name__,
    )
    valor_total = float(raw_valor)
    if valor_total <= 0:
        raise ValueError("valor_total deve ser maior que zero")

    descricao_original = texto_seguro_planilha(dados.descricao)
    total_parcelas = int(dados.parcelas)
    if total_parcelas < 1 or total_parcelas > MAX_PARCELAS:
        raise ValueError(f"parcelas deve estar entre 1 e {MAX_PARCELAS}")
    categoria = dados.categoria
    forma_pagamento = texto_seguro_planilha(dados.forma_pagamento)
    conta_cartao = texto_seguro_planilha(dados.conta_cartao)

    valor_total_centavos = valor_em_centavos(raw_valor)
    valor_base_centavos, centavos_restantes = divmod(
        valor_total_centavos, total_parcelas
    )

    logger.info(
        "Preparando escrita na planilha. operacao=registrar_movimentacao parcelas=%s tipo=%s",
        total_parcelas,
        tipo,
    )
    novas_linhas = []

    for i in range(total_parcelas):
        valor_parcela_centavos = valor_base_centavos + (
            1 if i < centavos_restantes else 0
        )
        valor_formatado = formatar_centavos(valor_parcela_centavos)
        data_parcela = calcular_data_parcela(data_original, i)
        descricao_final = (
            f"{descricao_original} (Parcela {i + 1}/{total_parcelas})"
            if total_parcelas > 1
            else descricao_original
        )
        novas_linhas.append(
            [
                data_parcela,
                tipo,
                valor_formatado,
                descricao_final,
                total_parcelas,
                categoria,
                forma_pagamento,
                conta_cartao,
            ]
        )

    inserir_linhas_com_retry(planilha, novas_linhas)
    logger.info(
        "Movimentação salva na planilha. operacao=registrar_movimentacao total_linhas=%s",
        len(novas_linhas),
    )

    if total_parcelas > 1:
        return f"✅ Registado!\nCompra de R$ {valor_total:.2f} ({categoria}) dividida em {total_parcelas}x lançada na planilha."
    return f"✅ Registado!\nAdicionado: {descricao_original} ({categoria}) - R$ {valor_total:.2f}."


def consultar_gastos_mes(
    planilha, mes_alvo, ano_alvo, *, tipo=None, categoria=None, forma_pagamento=None
):
    validar_periodo_consulta(mes_alvo, ano_alvo)
    if (
        (
            tipo is not None
            and (not isinstance(tipo, str) or tipo not in TIPOS_PERMITIDOS)
        )
        or (
            categoria is not None
            and (
                not isinstance(categoria, str) or categoria not in CATEGORIAS_PERMITIDAS
            )
        )
        or (
            forma_pagamento is not None
            and (
                not isinstance(forma_pagamento, str)
                or forma_pagamento not in FORMAS_PAGAMENTO_PERMITIDAS
            )
        )
    ):
        raise EntradaInvalidaError("Filtros de consulta inválidos.")

    tipo_efetivo = tipo if tipo is not None else "gasto"
    filtros = []
    if tipo is not None:
        filtros.append(f"tipo: {tipo}")
    if categoria is not None:
        filtros.append(f"categoria: {categoria}")
    if forma_pagamento is not None:
        filtros.append(f"forma de pagamento: {forma_pagamento}")
    linha_filtros = f"Filtros: {'; '.join(filtros)}" if filtros else ""

    inicio = iniciar_medicao()
    logger.info(
        "Buscando gastos para período. operacao=consultar_gastos_mes mes=%s ano=%s",
        mes_alvo,
        ano_alvo,
    )

    todas_as_linhas = planilha.get_all_values()[1:]
    logger.info(
        "Linhas lidas da planilha. operacao=consultar_gastos_mes total_linhas=%s duracao_ms=%s",
        len(todas_as_linhas),
        duracao_ms(inicio),
    )

    total = Decimal("0")
    detalhes = []
    total_incompleto = False

    for linha in todas_as_linhas:
        if len(linha) < 2:
            continue
        try:
            data_dt = datetime.strptime(linha[0], "%d/%m/%Y")
        except (TypeError, ValueError) as exc:
            logger.debug(
                "Linha ignorada durante consulta. operacao=consultar_gastos_mes erro=%s",
                exc.__class__.__name__,
            )
            continue

        if (
            f"{data_dt.month:02d}" != mes_alvo
            or f"{data_dt.year}" != ano_alvo
            or linha[1] != tipo_efetivo
        ):
            continue
        categoria_linha = linha[5] if len(linha) >= 6 and linha[5] else "Outros"
        if categoria is not None and categoria_linha != categoria:
            continue
        if forma_pagamento is not None and (
            len(linha) < 7 or linha[6] != forma_pagamento
        ):
            continue
        try:
            if len(linha) < 4 or not linha[3].strip():
                raise ValueError("Linha incompleta.")
            valor_num = ler_valor_monetario(linha[2])
        except (TypeError, ValueError) as exc:
            total_incompleto = True
            logger.debug(
                "Linha correspondente inválida. operacao=consultar_gastos_mes erro=%s",
                exc.__class__.__name__,
            )
            continue
        total += valor_num
        detalhes.append(f"• [{categoria_linha}] {linha[3]}: R$ {valor_num:.2f}")

    aviso = (
        "⚠️ Alguns registros correspondentes têm dados inválidos; o total pode estar incompleto."
        if total_incompleto
        else ""
    )
    if total > 0:
        titulo = (
            "Receitas registradas" if tipo_efetivo == "receita" else "Resumo de gastos"
        )
        total_rotulo = (
            "Total de receitas registradas"
            if tipo_efetivo == "receita"
            else "Total de gastos registrados"
        )
        partes = [f"📊 *{titulo} ({mes_alvo}/{ano_alvo})*"]
        if linha_filtros:
            partes.append(linha_filtros)
        partes.append("\n".join(detalhes))
        partes.append(f"💰 *{total_rotulo}: R$ {total:.2f}*")
        if aviso:
            partes.append(aviso)
        return "\n\n".join(partes)

    if tipo_efetivo == "receita":
        resposta = f"🔍 Não encontrei nenhuma receita registrada para o mês {mes_alvo}/{ano_alvo}."
    else:
        resposta = f"🔍 Não encontrei nenhum gasto registrado para o mês {mes_alvo}/{ano_alvo}."
    return "\n".join(parte for parte in (resposta, linha_filtros, aviso) if parte)
