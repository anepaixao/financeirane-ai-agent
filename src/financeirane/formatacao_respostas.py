import re

from financeirane.domain.exceptions import EntradaInvalidaError

MAX_CARACTERES_TELEGRAM = 4096


def escapar_markdown(texto):
    return re.sub(r"[\\_*`\[]", lambda match: "\\" + match.group(), texto)


def tamanho_telegram(texto):
    return len(texto.encode("utf-16-le")) // 2


def montar_resposta_consulta(
    cabecalho, filtros, detalhes, rodape, aviso, *, nome_itens="movimentações válidas"
):
    partes = [cabecalho]
    if filtros:
        partes.append(filtros)
    partes.extend(("\n".join(detalhes), rodape))
    if aviso:
        partes.append(aviso)
    resposta = "\n\n".join(partes)
    if tamanho_telegram(resposta) <= MAX_CARACTERES_TELEGRAM:
        return resposta

    selecionados = []
    for detalhe in detalhes:
        quantidade = len(selecionados) + 1
        nota = (
            f"Exibindo {quantidade} de {len(detalhes)} {nome_itens}; listagem reduzida."
        )
        partes_reduzidas = [cabecalho]
        if filtros:
            partes_reduzidas.append(filtros)
        partes_reduzidas.append(nota)
        partes_reduzidas.append("\n".join((*selecionados, detalhe)))
        partes_reduzidas.append(rodape)
        if aviso:
            partes_reduzidas.append(aviso)
        if tamanho_telegram("\n\n".join(partes_reduzidas)) > MAX_CARACTERES_TELEGRAM:
            break
        selecionados.append(detalhe)

    nota = (
        f"Exibindo {len(selecionados)} de {len(detalhes)} {nome_itens}; "
        "listagem reduzida."
    )
    partes_reduzidas = [cabecalho]
    if filtros:
        partes_reduzidas.append(filtros)
    partes_reduzidas.append(nota)
    if selecionados:
        partes_reduzidas.append("\n".join(selecionados))
    partes_reduzidas.append(rodape)
    if aviso:
        partes_reduzidas.append(aviso)
    resposta = "\n\n".join(partes_reduzidas)
    if tamanho_telegram(resposta) > MAX_CARACTERES_TELEGRAM:
        raise EntradaInvalidaError("Resumo da consulta excede o limite do Telegram.")
    return resposta
