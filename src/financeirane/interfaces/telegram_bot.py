import logging
import re
import unicodedata
from dataclasses import replace
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from financeirane.domain.exceptions import (
    EntradaInvalidaError,
    IAErroInesperado,
    IAIndisponivelError,
    IAQuotaExcedidaError,
    InterpretacaoIAError,
)
from financeirane.domain.periodos_consulta import resolver_intervalo_consulta
from financeirane.logging_config import duracao_ms, iniciar_medicao, mascarar_id
from financeirane.services.consulta_compromissos import (
    consultar_compromissos,
    validar_consulta_compromissos,
)

logger = logging.getLogger("main")

MENSAGEM_PERIODO_CONFLITANTE = "Especifique um único período por consulta (por exemplo, um mês ou um intervalo de datas)."
MENSAGEM_CONSULTA_AMBIGUA = (
    "Você quer consultar movimentações registradas ou compromissos financeiros?"
)
MENSAGEM_STATUS_CONFLITANTE = "Especifique um único estado dos compromissos: pendentes, pagos, atrasados ou todos."
MENSAGEM_DATA_PAGAMENTO = (
    "Os compromissos registram vencimento e estado, mas não a data em que foram pagos. "
    "Você pode consultar quais vencem em um período e estão pagos."
)
PADRAO_INTENCAO_MOVIMENTACAO = re.compile(
    r"\b(?:gastei|recebi|gastos?|receitas?|movimentac(?:ao|oes))\b"
)
PADRAO_INTENCAO_COMPROMISSO = re.compile(
    r"\b(?:compromissos?|contas?\s+a\s+pagar|contas?\s+atrasad[ao]s?|"
    r"contas?\s+pendentes?|contas?\s+pag[ao]s?|contas?\s+paguei|contas?\s+venc(?:em|e|idas?)|"
    r"preciso\s+pagar|a\s+pagar|vencem|vence|vencimento|vencer|atrasad[ao]s?|pendentes?)\b"
)
PADRAO_MES_ATUAL = re.compile(
    r"\b(?:esse|este|desse|neste|deste|nesse) mes\b|\bmes atual\b"
)
PADRAO_MES_ANTERIOR = re.compile(r"\b(?:mes anterior|mes passado)\b")
PADRAO_ANO_ATUAL = re.compile(r"\b(?:este|esse|neste|desse) ano\b|\bano atual\b")
PADRAO_ULTIMOS_DIAS = re.compile(r"\bultimos\s+([0-9]+)\s+dias\b")
PADRAO_PROXIMOS_DIAS = re.compile(r"\bproximos\s+([0-9]+)\s+dias\b")
PADRAO_VENCIMENTO_HOJE = re.compile(r"\bhoje\b")
PADRAO_VENCIMENTO_DATA = re.compile(r"\b(?:dia|em)\s+([0-9]{2}/[0-9]{2}/[0-9]{4})\b")
PADRAO_INTERVALO = re.compile(
    r"(?<![0-9])(?P<inicio>[0-9]{2}/[0-9]{2}/[0-9]{4})"
    r"\s+(?:a|ate|e)\s+"
    r"(?P<fim>[0-9]{2}/[0-9]{2}/[0-9]{4})(?![0-9])"
)
PADRAO_MES_EXPLICITO = re.compile(
    r"\b(?:janeiro|fevereiro|marco|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)\s+de\s+[0-9]{4}\b"
)
PADRAO_MESES_ANO_COMPARTILHADO = re.compile(
    r"\b(?:janeiro|fevereiro|marco|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)"
    r"\s+(?:e|ou|versus|vs)\s+"
    r"(?:janeiro|fevereiro|marco|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)"
    r"\s+de\s+[0-9]{4}\b"
)
PADRAO_ANO_EXPLICITO = re.compile(r"\b(?:em|no|de)\s+[0-9]{4}\b")
PADRAO_DATA_NUMERICA_CONSULTA = re.compile(
    r"(?<![0-9])[0-9]{2}/[0-9]{2}(?:/[0-9]{4})?(?![0-9])"
)


class PeriodoConflitanteError(EntradaInvalidaError):
    pass


def normalizar_texto_consulta(texto):
    texto_normalizado = unicodedata.normalize("NFKD", texto or "")
    texto_sem_acentos = "".join(
        caractere
        for caractere in texto_normalizado
        if not unicodedata.combining(caractere)
    )
    return texto_sem_acentos.lower()


def consulta_mes_atual(texto):
    return PADRAO_MES_ATUAL.search(normalizar_texto_consulta(texto)) is not None


def resolver_periodo_consulta(texto, dados):
    if consulta_mes_atual(texto):
        hoje = datetime.now(ZoneInfo("America/Bahia"))
        return f"{hoje.month:02d}", str(hoje.year)

    return dados.get("mes"), dados.get("ano")


def especificacao_periodo_relativo(texto):
    normalizado = normalizar_texto_consulta(texto)
    if PADRAO_MESES_ANO_COMPARTILHADO.search(normalizado):
        raise PeriodoConflitanteError(MENSAGEM_PERIODO_CONFLITANTE)
    meses_explicitos = list(PADRAO_MES_EXPLICITO.finditer(normalizado))
    anos_explicitos = [
        match
        for match in PADRAO_ANO_EXPLICITO.finditer(normalizado)
        if not any(mes.start() <= match.start() < mes.end() for mes in meses_explicitos)
    ]
    if len(meses_explicitos) + len(anos_explicitos) > 1:
        raise PeriodoConflitanteError(MENSAGEM_PERIODO_CONFLITANTE)
    referencias = []
    for padrao, tipo in (
        (PADRAO_MES_ATUAL, "mes_atual"),
        (PADRAO_MES_ANTERIOR, "mes_anterior"),
        (PADRAO_ANO_ATUAL, "ano_atual"),
    ):
        referencias.extend(
            (match, (tipo, None)) for match in padrao.finditer(normalizado)
        )
    referencias.extend(
        (match, ("ultimos_dias", int(match.group(1))))
        for match in PADRAO_ULTIMOS_DIAS.finditer(normalizado)
    )
    periodos_distintos = {referencia for _, referencia in referencias}
    if len(periodos_distintos) > 1:
        raise PeriodoConflitanteError(MENSAGEM_PERIODO_CONFLITANTE)

    intervalos = list(PADRAO_INTERVALO.finditer(normalizado))
    if len(intervalos) > 1:
        raise PeriodoConflitanteError(MENSAGEM_PERIODO_CONFLITANTE)
    if intervalos:
        if meses_explicitos or anos_explicitos:
            raise PeriodoConflitanteError(MENSAGEM_PERIODO_CONFLITANTE)
        intervalo = intervalos[0]
        if any(
            not (intervalo.start() <= data.start() and data.end() <= intervalo.end())
            for data in PADRAO_DATA_NUMERICA_CONSULTA.finditer(normalizado)
        ):
            raise PeriodoConflitanteError(MENSAGEM_PERIODO_CONFLITANTE)
        for referencia, _ in referencias:
            entre = (
                normalizado[referencia.end() : intervalo.start()]
                if referencia.end() <= intervalo.start()
                else normalizado[intervalo.end() : referencia.start()]
            )
            if re.search(r"\b(?:e|ou|versus|vs|comparad\w*|compar\w*)\b", entre):
                raise PeriodoConflitanteError(MENSAGEM_PERIODO_CONFLITANTE)
        return {
            "periodo": {
                "tipo": "intervalo",
                "inicio": intervalo.group("inicio"),
                "fim": intervalo.group("fim"),
            }
        }

    if referencias:
        if meses_explicitos or anos_explicitos:
            raise PeriodoConflitanteError(MENSAGEM_PERIODO_CONFLITANTE)
        tipo, dias = next(iter(periodos_distintos))
        periodo = {"tipo": tipo}
        if dias is not None:
            periodo["dias"] = dias
        return {"periodo": periodo}
    return None


def tipo_consulta_texto(texto):
    normalizado = normalizar_texto_consulta(texto)
    movimentacao = PADRAO_INTENCAO_MOVIMENTACAO.search(normalizado) is not None
    compromisso = PADRAO_INTENCAO_COMPROMISSO.search(normalizado) is not None
    if movimentacao and compromisso:
        return "conflito"
    if movimentacao:
        return "movimentacao"
    if compromisso:
        return "compromisso"
    return "desconhecida"


class StatusConflitanteError(EntradaInvalidaError):
    pass


def status_compromisso_texto(texto):
    normalizado = normalizar_texto_consulta(texto)
    negacao_pagas = re.search(r"\bnao\s+pag[ao]s?\b", normalizado)
    negacao_atrasadas = re.search(r"\bnao\s+atrasad[ao]s?\b", normalizado)
    negacao_pendentes = re.search(r"\bnao\s+pendentes?\b", normalizado)
    sem_negacoes = re.sub(
        r"\bnao\s+(?:pag[ao]s?|atrasad[ao]s?|pendentes?)\b", "", normalizado
    )
    todos = re.search(r"\b(?:tod[ao]s?|qualquer\s+estado)\b", sem_negacoes)
    todos_estados = re.search(
        r"\bqualquer\s+estado\b|\btod[ao]s?\b.*\binclusive\b", sem_negacoes
    )
    pendente = bool(negacao_pagas) or bool(
        re.search(r"\b(?:pendentes?|preciso\s+pagar|a\s+pagar)\b", sem_negacoes)
    )
    pago = re.search(r"\bpag[ao]s?\b", sem_negacoes) is not None
    atrasado = re.search(r"\batrasad[ao]s?\b", sem_negacoes) is not None
    if negacao_atrasadas or negacao_pendentes:
        raise StatusConflitanteError(MENSAGEM_STATUS_CONFLITANTE)
    if todos_estados and not (pendente or atrasado):
        return "todos"
    if sum((pendente, pago, atrasado)) > 1 or (
        todos_estados and (pendente or atrasado)
    ):
        raise StatusConflitanteError(MENSAGEM_STATUS_CONFLITANTE)
    if atrasado:
        return "atrasados"
    if pendente:
        return "pendente"
    if pago:
        return "pago"
    if todos:
        return "todos"
    return None


def pergunta_data_pagamento_compromisso(texto):
    normalizado = normalizar_texto_consulta(texto)
    return bool(
        re.search(r"\b(?:paguei|pag[ao]s?\s+hoje|pagamentos?)\b", normalizado)
        and re.search(r"\b(?:hoje|mes|ano|dia|ontem)\b", normalizado)
    )


def especificacao_vencimento_compromisso(texto):
    periodo_existente = especificacao_periodo_relativo(texto)
    normalizado = normalizar_texto_consulta(texto)
    adicionais = []
    if PADRAO_VENCIMENTO_HOJE.search(normalizado):
        adicionais.append({"periodo": {"tipo": "hoje"}})
    for correspondencia in PADRAO_PROXIMOS_DIAS.finditer(normalizado):
        adicionais.append(
            {
                "periodo": {
                    "tipo": "proximos_dias",
                    "dias": int(correspondencia.group(1)),
                }
            }
        )
    if not (periodo_existente and periodo_existente["periodo"]["tipo"] == "intervalo"):
        for correspondencia in PADRAO_VENCIMENTO_DATA.finditer(normalizado):
            adicionais.append(
                {"periodo": {"tipo": "data", "data": correspondencia.group(1)}}
            )
    if len(adicionais) + (periodo_existente is not None) > 1:
        raise PeriodoConflitanteError(MENSAGEM_PERIODO_CONFLITANTE)
    return adicionais[0] if adicionais else periodo_existente


def obter_repositorio_compromissos(planilha):
    from financeirane.repositories.compromissos_sheets import (
        RepositorioCompromissosSheets,
    )

    return RepositorioCompromissosSheets(planilha.spreadsheet)


MESES_NOMEADOS = (
    "janeiro",
    "fevereiro",
    "marco",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
)
DATA_NUMERICA = re.compile(
    r"(?<![\d/])(?P<dia>\d{1,2})/(?P<mes>\d{1,2})"
    r"(?:/(?P<ano>\d+))?(?![\d/])"
)


def data_atual_bahia():
    return datetime.now(ZoneInfo("America/Bahia")).date()


def formatar_data(data):
    return data.strftime("%d/%m/%Y")


def resolver_data_numerica(texto_normalizado):
    for correspondencia in DATA_NUMERICA.finditer(texto_normalizado):
        antes = texto_normalizado[: correspondencia.start()]
        depois = texto_normalizado[correspondencia.end() :]
        if re.search(r"(?:parcela(?:s)?|r\$)\s*$", antes) or re.match(
            r"\s+(?:parcelas?\b|(?:do|da)\s+(?:valor|total|preco)\b)", depois
        ):
            continue

        ano_textual = correspondencia.group("ano")
        dia = int(correspondencia.group("dia"))
        mes = int(correspondencia.group("mes"))
        contexto_data = re.search(r"\b(?:no\s+dia|dia|em)\s*$", antes)
        if (
            not contexto_data
            and ano_textual is None
            and not (1 <= dia <= 31 and 1 <= mes <= 12)
        ):
            continue

        if ano_textual is not None and len(ano_textual) != 4:
            raise EntradaInvalidaError("Data inválida. Use DD/MM ou DD/MM/AAAA.")
        ano = int(ano_textual) if ano_textual else data_atual_bahia().year
        try:
            data_resolvida = date(ano, mes, dia)
        except ValueError as exc:
            raise EntradaInvalidaError(
                "Data inválida. Use DD/MM ou DD/MM/AAAA."
            ) from exc
        return formatar_data(data_resolvida)

    return None


def contem_data_textual_explicita(texto):
    texto_normalizado = normalizar_texto_consulta(texto)

    meses = "|".join(MESES_NOMEADOS)
    padrao_data_textual = (
        rf"\b(?:dia\s+)?\d{{1,2}}\s+de\s+(?:{meses})(?:\s+de\s+\d{{4}})?\b"
    )
    return re.search(padrao_data_textual, texto_normalizado) is not None


def resolver_data_registro(texto):
    texto_normalizado = normalizar_texto_consulta(texto)
    data_numerica = resolver_data_numerica(texto_normalizado)
    if data_numerica is not None:
        return data_numerica

    if contem_data_textual_explicita(texto):
        return None

    hoje = data_atual_bahia()

    if re.search(r"\banteontem\b", texto_normalizado):
        return formatar_data(hoje - timedelta(days=2))

    if re.search(r"\bontem\b", texto_normalizado):
        return formatar_data(hoje - timedelta(days=1))

    return formatar_data(hoje)


def aplicar_data_deterministica_registro(texto, registro):
    data_resolvida = resolver_data_registro(texto)
    if data_resolvida is None:
        return registro

    return replace(registro, data=data_resolvida)


def informar_data_numerica_invalida(bot, chat_id, texto):
    try:
        resolver_data_numerica(normalizar_texto_consulta(texto))
    except EntradaInvalidaError:
        bot.send_message(chat_id, "Data inválida. Use DD/MM ou DD/MM/AAAA.")
        logger.warning(
            "Data numérica inválida em registro. operacao=resolver_data_registro categoria=invalid_date"
        )
        return True
    return False


def registrar_handlers(bot, planilha, repositorio_compromissos=None):
    from financeirane.ai_service import interpretar_mensagem
    from financeirane.config import AUTHORIZED_CHAT_IDS, MAX_MESSAGE_LENGTH
    from financeirane.domain.models import RegistroFinanceiro
    from financeirane.sheets_service import consultar_gastos_mes, registrar_movimentacao

    @bot.message_handler(func=lambda message: True)
    def responder_mensagem(message):
        texto = message.text
        chat_id = message.chat.id
        user_id = getattr(getattr(message, "from_user", None), "id", None)

        if user_id not in AUTHORIZED_CHAT_IDS:
            logger.warning(
                "Mensagem ignorada de usuário não autorizado. operacao=autorizar_usuario user_ref=%s",
                mascarar_id(user_id),
            )
            return

        if not texto:
            bot.send_message(chat_id, "Envie uma mensagem de texto para eu processar.")
            return

        if texto in ("/id", "/meu_id"):
            bot.send_message(
                chat_id,
                f"O seu user ID é: `{user_id}`\nO ID deste chat é: `{chat_id}`",
                parse_mode="Markdown",
            )
            return

        if len(texto) > MAX_MESSAGE_LENGTH:
            bot.send_message(
                chat_id, "Mensagem muito longa. Envie um pedido mais curto."
            )
            return

        bot.send_message(chat_id, "⏳ A processar...")

        inicio = iniciar_medicao()

        try:
            logger.info(
                "Mensagem autorizada recebida. operacao=processar_mensagem tamanho=%s user_ref=%s",
                len(texto),
                mascarar_id(user_id),
            )

            dados = interpretar_mensagem(texto)

            intencao = (
                "registrar"
                if isinstance(dados, RegistroFinanceiro)
                else dados.get("intencao")
            )
            logger.info(
                "Intenção detectada pela IA. operacao=interpretar_mensagem intencao=%s",
                intencao,
            )

            if intencao in {"consultar", "consultar_compromissos"}:
                tipo_texto = tipo_consulta_texto(texto)
                tipo_ia = (
                    "compromisso"
                    if intencao == "consultar_compromissos"
                    else "movimentacao"
                )
                if tipo_texto == "conflito" or tipo_texto not in {
                    "desconhecida",
                    tipo_ia,
                }:
                    bot.send_message(chat_id, MENSAGEM_CONSULTA_AMBIGUA)
                    return

            if intencao == "registrar":
                dados = aplicar_data_deterministica_registro(texto, dados)
                resposta = registrar_movimentacao(planilha, dados)
                bot.send_message(chat_id, resposta)
                logger.info(
                    "Fluxo de registro concluído com sucesso. operacao=registrar_movimentacao duracao_ms=%s",
                    duracao_ms(inicio),
                )
                return

            if intencao == "consultar":
                filtros = {
                    chave: dados[chave]
                    for chave in (
                        "tipo",
                        "categoria",
                        "forma_pagamento",
                        "conta_cartao",
                    )
                    if chave in dados
                }
                periodo_texto = especificacao_periodo_relativo(texto)
                if "periodo" in dados or (
                    periodo_texto
                    and (
                        periodo_texto["periodo"]["tipo"] == "intervalo"
                        or not consulta_mes_atual(texto)
                    )
                ):
                    especificacao = periodo_texto or {"periodo": dados["periodo"]}
                    inicio_periodo, fim_periodo = resolver_intervalo_consulta(
                        especificacao, data_atual_bahia()
                    )
                    resposta = consultar_gastos_mes(
                        planilha,
                        None,
                        None,
                        inicio=inicio_periodo,
                        fim=fim_periodo,
                        **filtros,
                    )
                else:
                    mes_consulta, ano_consulta = resolver_periodo_consulta(texto, dados)
                    resposta = consultar_gastos_mes(
                        planilha, mes_consulta, ano_consulta, **filtros
                    )
                bot.send_message(chat_id, resposta, parse_mode="Markdown")
                logger.info(
                    "Fluxo de consulta concluído com sucesso. operacao=consultar_movimentacoes duracao_ms=%s",
                    duracao_ms(inicio),
                )
                return

            if intencao == "consultar_compromissos":
                if pergunta_data_pagamento_compromisso(texto):
                    bot.send_message(chat_id, MENSAGEM_DATA_PAGAMENTO)
                    return
                periodo_texto = especificacao_vencimento_compromisso(texto)
                especificacao = periodo_texto or {
                    chave: dados[chave]
                    for chave in ("periodo", "mes", "ano")
                    if chave in dados
                }
                status_texto = status_compromisso_texto(texto)
                status = status_texto or dados["status"]
                if status_texto is None and especificacao.get("periodo", {}).get(
                    "tipo"
                ) in {"hoje", "proximos_dias"}:
                    status = "pendente"
                if status_texto is None and re.search(
                    r"\b(?:proxim[ao]s?\s+(?:contas?|compromissos?|vencimentos?)|"
                    r"contas?\s+a\s+pagar)\b",
                    normalizar_texto_consulta(texto),
                ):
                    status = "pendente"
                data_referencia = data_atual_bahia()
                validar_consulta_compromissos(
                    status, especificacao or None, data_referencia
                )
                repositorio = (
                    repositorio_compromissos
                    if repositorio_compromissos is not None
                    else obter_repositorio_compromissos(planilha)
                )
                resposta = consultar_compromissos(
                    repositorio,
                    status=status,
                    especificacao=especificacao or None,
                    data_referencia=data_referencia,
                )
                bot.send_message(chat_id, resposta, parse_mode="Markdown")
                logger.info(
                    "Consulta de compromissos concluída. operacao=consultar_compromissos duracao_ms=%s",
                    duracao_ms(inicio),
                )
                return

            bot.send_message(
                chat_id,
                "Não consegui entender se você quer registrar ou consultar uma informação.",
            )

        except IAQuotaExcedidaError:
            bot.send_message(
                chat_id,
                "A FinanceirAne atingiu temporariamente o limite de uso da IA. Tente novamente mais tarde.",
            )
        except IAIndisponivelError:
            bot.send_message(
                chat_id,
                "A IA está temporariamente indisponível. Tente novamente em alguns instantes.",
            )
        except IAErroInesperado:
            bot.send_message(chat_id, "Ops, ocorreu um erro ao processar o seu pedido.")
        except PeriodoConflitanteError:
            bot.send_message(chat_id, MENSAGEM_PERIODO_CONFLITANTE)
            logger.warning(
                "Períodos conflitantes na consulta. operacao=resolver_periodo_consulta"
            )
        except StatusConflitanteError:
            bot.send_message(chat_id, MENSAGEM_STATUS_CONFLITANTE)
            logger.warning(
                "Estados conflitantes na consulta. operacao=consultar_compromissos"
            )
        except EntradaInvalidaError as exc:
            if informar_data_numerica_invalida(bot, chat_id, texto):
                return
            bot.send_message(chat_id, "Ops, ocorreu um erro ao processar o seu pedido.")
            logger.error(
                "Entrada inválida. operacao=processar_mensagem erro=%s duracao_ms=%s",
                exc.__class__.__name__,
                duracao_ms(inicio),
            )
        except InterpretacaoIAError as exc:
            bot.send_message(chat_id, "Ops, ocorreu um erro ao processar o seu pedido.")
            logger.error(
                "Resposta da IA inválida. operacao=processar_mensagem categoria=unexpected_error erro=%s duracao_ms=%s",
                exc.__class__.__name__,
                duracao_ms(inicio),
            )
        except Exception as exc:
            bot.send_message(chat_id, "Ops, ocorreu um erro ao processar o seu pedido.")
            logger.exception(
                "Erro ao processar mensagem autorizada. operacao=processar_mensagem erro=%s duracao_ms=%s",
                exc.__class__.__name__,
                duracao_ms(inicio),
            )


def criar_bot():
    import telebot

    from financeirane.config import APP_ENV, TELEGRAM_TOKEN
    from financeirane.sheets_service import conectar_planilha

    planilha = conectar_planilha()
    bot = telebot.TeleBot(TELEGRAM_TOKEN)
    registrar_handlers(bot, planilha)
    logger.info(
        "A FinanceirAne está online. operacao=inicializar_bot ambiente=%s",
        APP_ENV,
    )
    return bot
