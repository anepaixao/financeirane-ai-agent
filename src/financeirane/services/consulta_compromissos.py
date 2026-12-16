from datetime import date
from decimal import Decimal

from financeirane.domain.exceptions import EntradaInvalidaError
from financeirane.domain.periodos_consulta import resolver_intervalo_consulta
from financeirane.formatacao_respostas import escapar_markdown, montar_resposta_consulta
from financeirane.repositories.compromissos import RepositorioCompromissos

STATUS_CONSULTA = {"todos", "pendente", "pago", "atrasados"}


def validar_consulta_compromissos(status, especificacao, data_referencia):
    if not isinstance(status, str) or status not in STATUS_CONSULTA:
        raise EntradaInvalidaError("Filtro de status do compromisso inválido.")
    if type(data_referencia) is not date:
        raise EntradaInvalidaError("Data de referência inválida.")
    if especificacao is not None:
        return resolver_intervalo_consulta(especificacao, data_referencia)
    return None, None


def consultar_compromissos(
    repositorio: RepositorioCompromissos,
    *,
    status: str,
    especificacao: dict | None,
    data_referencia: date,
) -> str:
    inicio, fim = validar_consulta_compromissos(status, especificacao, data_referencia)
    periodo_rotulo = (
        f"{inicio:%d/%m/%Y} a {fim:%d/%m/%Y}"
        if inicio is not None
        else "todos os vencimentos"
    )

    encontrados = []
    for identificado in repositorio.listar():
        compromisso = identificado.compromisso
        if inicio is not None and not inicio <= compromisso.vencimento <= fim:
            continue
        if status == "atrasados":
            if not compromisso.esta_atrasado(data_referencia):
                continue
        elif status != "todos" and compromisso.status.value != status:
            continue
        encontrados.append(identificado)

    encontrados.sort(
        key=lambda item: (item.compromisso.vencimento, str(item.identificador))
    )
    total = sum((item.compromisso.valor for item in encontrados), Decimal("0.00"))
    detalhes = []
    for item in encontrados:
        compromisso = item.compromisso
        atraso = " (atrasado)" if compromisso.esta_atrasado(data_referencia) else ""
        detalhes.append(
            f"• {escapar_markdown(compromisso.descricao)}: R$ {compromisso.valor:.2f} "
            f"| Vencimento: {compromisso.vencimento:%d/%m/%Y} "
            f"| Tipo: {compromisso.tipo.value} "
            f"| Status: {compromisso.status.value}{atraso}"
        )

    cabecalho = "📋 *Compromissos financeiros*"
    filtros = f"Período: {periodo_rotulo}\nStatus: {status}"
    rodape = (
        f"Quantidade: {len(encontrados)}\n💰 *Total de compromissos: R$ {total:.2f}*"
    )
    if not detalhes:
        return f"{cabecalho}\n\n{filtros}\n\nNenhum compromisso encontrado.\n\n{rodape}"
    return montar_resposta_consulta(
        cabecalho, filtros, detalhes, rodape, "", nome_itens="compromissos"
    )
