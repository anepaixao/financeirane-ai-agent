"""Verificação manual da Sprint 4, restrita à planilha de desenvolvimento.

Se restar uma pendência local, confira a aba indicada por tipo e procure o
marcador de teste/UUID. Remova o arquivo somente após reconciliação manual.
"""

import json
import os
import tempfile
from datetime import date
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from uuid import UUID

import gspread
from dotenv import load_dotenv

from financeirane.domain.compromissos import (
    CompromissoFinanceiro,
    StatusCompromisso,
    TipoCompromisso,
)
from financeirane.domain.receitas_previstas import ReceitaPrevista, StatusReceita
from financeirane.repositories.compromissos_sheets import (
    CriacaoIndeterminadaError,
    RepositorioCompromissosSheets,
)
from financeirane.repositories.receitas_previstas_sheets import (
    CriacaoReceitaIndeterminadaError,
    RepositorioReceitasPrevistasSheets,
)

DEV_ID_SHA256 = "8f1defd466493f17d7735b3a9c23148f7cd0f26901dd5500c17016bc46a7abaf"
PRODUCTION_ID_SHA256 = (
    "e61af502f5898b81d1282588dee1771b0c5aed2e8ea6faba027ecfa46697c0d1"
)
CONFIRMACAO = "CONFIRMO TESTE NA PLANILHA DE DESENVOLVIMENTO"
MARCADOR = "[FINANCEIRANE-S4-INTEGRACAO]"
PENDENCIA_ARQUIVO = (
    Path(__file__).resolve().parent.parent / ".financeirane-s4-integration-pending.json"
)


def iniciar_pendencia(tipo: str) -> None:
    with os.fdopen(
        os.open(PENDENCIA_ARQUIVO, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
        "w",
        encoding="utf-8",
    ) as arquivo:
        json.dump({"tipo": tipo, "uuid": None}, arquivo)
        arquivo.flush()
        os.fsync(arquivo.fileno())


def registrar_uuid_pendente(tipo: str, identificador: UUID) -> None:
    descritor, nome_temporario = tempfile.mkstemp(
        prefix=".financeirane-s4-integration-",
        suffix=".tmp",
        dir=PENDENCIA_ARQUIVO.parent,
    )
    try:
        with os.fdopen(descritor, "w", encoding="utf-8") as arquivo:
            json.dump({"tipo": tipo, "uuid": str(identificador)}, arquivo)
            arquivo.flush()
            os.fsync(arquivo.fileno())
        os.replace(nome_temporario, PENDENCIA_ARQUIVO)
    finally:
        if os.path.exists(nome_temporario):
            os.unlink(nome_temporario)


def validar_destino(ambiente: str | None, identificador: str | None) -> None:
    if ambiente != "development":
        raise ValueError("O teste exige APP_ENV=development explicitamente.")
    if not identificador:
        raise ValueError("SPREADSHEET_ID de desenvolvimento é obrigatório.")
    digest = sha256(identificador.encode("utf-8")).hexdigest()
    if digest == PRODUCTION_ID_SHA256:
        raise ValueError("ID de produção proibido neste teste.")
    if digest != DEV_ID_SHA256:
        raise ValueError("Somente o ID da planilha de desenvolvimento é permitido.")


def dados_ficticios():
    compromisso = CompromissoFinanceiro(
        descricao=f"{MARCADOR} compromisso fictício",
        valor=Decimal("116.50"),
        vencimento=date(2030, 1, 15),
        tipo=TipoCompromisso.CONTA,
        status=StatusCompromisso.PENDENTE,
    )
    compromisso_atualizado = CompromissoFinanceiro(
        descricao=compromisso.descricao,
        valor=Decimal("116.51"),
        vencimento=date(2030, 1, 16),
        tipo=TipoCompromisso.CONTA,
        status=StatusCompromisso.PAGO,
    )
    receita = ReceitaPrevista(
        descricao=f"{MARCADOR} receita fictícia",
        valor=Decimal("1234.56"),
        data_prevista=date(2030, 2, 15),
        status=StatusReceita.PREVISTA,
    )
    receita_atualizada = ReceitaPrevista(
        descricao=receita.descricao,
        valor=Decimal("1234.57"),
        data_prevista=date(2030, 2, 16),
        status=StatusReceita.PREVISTA,
    )
    return (compromisso, compromisso_atualizado), (receita, receita_atualizada)


def localizar_teste(registros, descricao, inicial, atualizado):
    encontrados = [
        registro for registro in registros if registro[1].descricao.startswith(MARCADOR)
    ]
    if len(encontrados) > 1:
        raise ValueError("Marcador de teste duplicado; reconcilie manualmente.")
    if encontrados and (
        encontrados[0][1].descricao != descricao
        or encontrados[0][1] not in (inicial, atualizado)
    ):
        raise ValueError("Registro de teste existente diverge; reconcilie manualmente.")
    return encontrados[0][0] if encontrados else None


def preparar(repositorio_compromissos, repositorio_receitas):
    (compromisso, compromisso_atualizado), (receita, receita_atualizada) = (
        dados_ficticios()
    )
    compromissos = [
        (item.identificador, item.compromisso)
        for item in repositorio_compromissos.listar()
    ]
    receitas = [
        (item.identificador, item.receita) for item in repositorio_receitas.listar()
    ]
    id_compromisso = localizar_teste(
        compromissos, compromisso.descricao, compromisso, compromisso_atualizado
    )
    id_receita = localizar_teste(
        receitas, receita.descricao, receita, receita_atualizada
    )
    return (id_compromisso, id_receita)


def verificar_registro(repositorio, identificador: UUID, esperado, atributo: str):
    encontrado = repositorio.buscar(identificador)
    listado = [
        item for item in repositorio.listar() if item.identificador == identificador
    ]
    if (
        encontrado.identificador != identificador
        or getattr(encontrado, atributo) != esperado
        or len(listado) != 1
        or listado[0] != encontrado
    ):
        raise ValueError("Leitura do registro de teste diverge do esperado.")


def exercitar(repositorio, identificador, inicial, atualizado, atributo):
    if identificador is None:
        tipo = "compromisso" if atributo == "compromisso" else "receita_prevista"
        iniciar_pendencia(tipo)
        try:
            criado = repositorio.salvar(inicial)
        except (CriacaoIndeterminadaError, CriacaoReceitaIndeterminadaError) as exc:
            registrar_uuid_pendente(tipo, exc.identificador)
            raise
        identificador = criado.identificador
        registrar_uuid_pendente(tipo, identificador)
        print(f"Registro de teste criado. uuid={identificador}")
        verificar_registro(repositorio, identificador, inicial, atributo)
        PENDENCIA_ARQUIVO.unlink()
    else:
        print(f"Registro de teste reutilizado. uuid={identificador}")
        atual = getattr(repositorio.buscar(identificador), atributo)
        if atual not in (inicial, atualizado):
            raise ValueError("Registro de teste diverge; reconcilie manualmente.")
    encontrado = getattr(repositorio.buscar(identificador), atributo)
    if encontrado != atualizado:
        substituido = repositorio.atualizar(identificador, atualizado)
        if substituido.identificador != identificador:
            raise ValueError("Atualização alterou o UUID do registro de teste.")
    verificar_registro(repositorio, identificador, atualizado, atributo)
    return identificador


def executar(repositorio_compromissos, repositorio_receitas, ids):
    (compromisso, compromisso_atualizado), (receita, receita_atualizada) = (
        dados_ficticios()
    )
    id_compromisso = exercitar(
        repositorio_compromissos,
        ids[0],
        compromisso,
        compromisso_atualizado,
        "compromisso",
    )
    id_receita = exercitar(
        repositorio_receitas, ids[1], receita, receita_atualizada, "receita"
    )
    print(f"APROVADO: compromisso={id_compromisso} receita={id_receita}")


def main() -> int:
    try:
        load_dotenv()
        identificador = os.getenv("SPREADSHEET_ID", "").strip()
        validar_destino(os.getenv("APP_ENV"), identificador)
        if PENDENCIA_ARQUIVO.exists():
            print(
                "BLOQUEADO: pendência local de criação. Reconcilie manualmente "
                "antes de repetir; o arquivo não será removido automaticamente. "
                f"arquivo={PENDENCIA_ARQUIVO}"
            )
            return 1
        cliente = gspread.service_account(
            filename=os.getenv("GOOGLE_CREDENTIALS_FILE", "credenciais.json")
        )
        planilha = cliente.open_by_key(identificador)
        repositorio_compromissos = RepositorioCompromissosSheets(planilha)
        repositorio_receitas = RepositorioReceitasPrevistasSheets(planilha)
        ids = preparar(repositorio_compromissos, repositorio_receitas)
        print("Pré-verificação aprovada. Apenas abas de teste serão alteradas.")
        if input(f"Digite '{CONFIRMACAO}' para permitir a escrita: ") != CONFIRMACAO:
            print("CANCELADO: nenhuma escrita autorizada.")
            return 1
        ids = preparar(repositorio_compromissos, repositorio_receitas)
        executar(repositorio_compromissos, repositorio_receitas, ids)
    except (CriacaoIndeterminadaError, CriacaoReceitaIndeterminadaError) as exc:
        print(f"INDETERMINADO: reconcilie manualmente o uuid={exc.identificador}.")
        return 1
    except (Exception, KeyboardInterrupt) as exc:
        print(f"FALHOU: {type(exc).__name__}. Nenhuma repetição automática de escrita.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
