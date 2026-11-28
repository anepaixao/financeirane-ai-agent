import json
from hashlib import sha256
from unittest.mock import Mock
from uuid import UUID

import pytest
from requests.exceptions import Timeout

import scripts.teste_integracao_sheets_sprint4 as modulo
from financeirane.repositories.compromissos import RepositorioCompromissosEmMemoria
from financeirane.repositories.compromissos_sheets import (
    CriacaoIndeterminadaError,
    DadosCompromissosInvalidosError,
)
from financeirane.repositories.receitas_previstas import (
    RepositorioReceitasPrevistasEmMemoria,
)
from financeirane.repositories.receitas_previstas_sheets import (
    CriacaoReceitaIndeterminadaError,
)

ID_DEV_FICTICIO = "planilha-desenvolvimento-ficticia"


@pytest.mark.parametrize("ambiente", [None, "", "production", "DEVELOPMENT"])
def test_bloqueia_ambiente_nao_explicitamente_development(ambiente):
    with pytest.raises(ValueError, match="APP_ENV=development"):
        modulo.validar_destino(ambiente, ID_DEV_FICTICIO)


def test_bloqueia_id_ausente_ou_desconhecido():
    with pytest.raises(ValueError, match="obrigatório"):
        modulo.validar_destino("development", "")
    with pytest.raises(ValueError, match="Somente"):
        modulo.validar_destino("development", "id-desconhecido")


def test_bloqueio_especifico_de_producao_sem_guardar_id_real(monkeypatch):
    identificador_ficticio = "id-de-producao-ficticio"
    monkeypatch.setattr(
        modulo,
        "PRODUCTION_ID_SHA256",
        sha256(identificador_ficticio.encode()).hexdigest(),
    )

    with pytest.raises(ValueError, match="produção proibido"):
        modulo.validar_destino("development", identificador_ficticio)


def test_ambiente_e_id_de_desenvolvimento_sao_aceitos(monkeypatch):
    monkeypatch.setattr(
        modulo, "DEV_ID_SHA256", sha256(ID_DEV_FICTICIO.encode()).hexdigest()
    )
    modulo.validar_destino("development", ID_DEV_FICTICIO)


def preparar_main(monkeypatch, tmp_path, compromissos=None, receitas=None):
    if compromissos is None:
        compromissos = Mock()
        compromissos.listar.return_value = []
    if receitas is None:
        receitas = Mock()
        receitas.listar.return_value = []
    cliente = Mock()
    servico = Mock(return_value=cliente)
    monkeypatch.setattr(modulo, "load_dotenv", lambda: None)
    monkeypatch.setattr(
        modulo, "PENDENCIA_ARQUIVO", tmp_path / "pendencia-integracao.json"
    )
    monkeypatch.setattr(
        modulo, "DEV_ID_SHA256", sha256(ID_DEV_FICTICIO.encode()).hexdigest()
    )
    monkeypatch.setattr(modulo.gspread, "service_account", servico)
    monkeypatch.setattr(
        modulo, "RepositorioCompromissosSheets", Mock(return_value=compromissos)
    )
    monkeypatch.setattr(
        modulo, "RepositorioReceitasPrevistasSheets", Mock(return_value=receitas)
    )
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SPREADSHEET_ID", ID_DEV_FICTICIO)
    return servico, cliente, compromissos, receitas


def test_main_rejeita_destino_antes_de_conectar(monkeypatch, tmp_path):
    servico, _, _, _ = preparar_main(monkeypatch, tmp_path)
    monkeypatch.setenv("APP_ENV", "production")

    assert modulo.main() == 1
    servico.assert_not_called()


def test_sem_confirmacao_nao_escreve(monkeypatch, tmp_path):
    _, cliente, compromissos, receitas = preparar_main(monkeypatch, tmp_path)
    monkeypatch.setattr("builtins.input", lambda _prompt: "nao")

    assert modulo.main() == 1
    cliente.open_by_key.assert_called_once_with(ID_DEV_FICTICIO)
    compromissos.listar.assert_called_once()
    receitas.listar.assert_called_once()
    compromissos.salvar.assert_not_called()
    receitas.salvar.assert_not_called()
    compromissos.atualizar.assert_not_called()
    receitas.atualizar.assert_not_called()
    assert not modulo.PENDENCIA_ARQUIVO.exists()


def test_rele_abas_apos_confirmacao_e_bloqueia_mudanca(monkeypatch, tmp_path):
    _, _, compromissos, receitas = preparar_main(monkeypatch, tmp_path)
    monkeypatch.setattr("builtins.input", lambda _prompt: modulo.CONFIRMACAO)
    (compromisso, _), _ = modulo.dados_ficticios()
    divergente = compromisso.atualizar(descricao=f"{modulo.MARCADOR} alterado")
    compromissos.listar.side_effect = [
        [],
        [Mock(identificador=UUID(int=1), compromisso=divergente)],
    ]

    assert modulo.main() == 1
    assert compromissos.listar.call_count == 2
    compromissos.salvar.assert_not_called()
    receitas.salvar.assert_not_called()


def test_cabecalho_invalido_interrompe_antes_da_confirmacao(monkeypatch, tmp_path):
    _, _, compromissos, receitas = preparar_main(monkeypatch, tmp_path)
    compromissos.listar.side_effect = DadosCompromissosInvalidosError("Cabeçalho")
    entrada = Mock()
    monkeypatch.setattr("builtins.input", entrada)

    assert modulo.main() == 1
    entrada.assert_not_called()
    receitas.listar.assert_not_called()
    compromissos.salvar.assert_not_called()


def test_marcador_duplicado_ou_registro_divergente_bloqueia_repeticao():
    (compromisso, atualizado), _ = modulo.dados_ficticios()
    registros = [(UUID(int=1), compromisso), (UUID(int=2), compromisso)]

    with pytest.raises(ValueError, match="duplicado"):
        modulo.localizar_teste(
            registros, compromisso.descricao, compromisso, atualizado
        )

    divergente = compromisso.atualizar(descricao=f"{modulo.MARCADOR} alterado")
    with pytest.raises(ValueError, match="diverge"):
        modulo.localizar_teste(
            [(UUID(int=1), divergente)],
            compromisso.descricao,
            compromisso,
            atualizado,
        )


def test_execucao_confirmada_cria_busca_atualiza_e_repete_sem_duplicar(
    monkeypatch, tmp_path
):
    compromissos = Mock(wraps=RepositorioCompromissosEmMemoria())
    receitas = Mock(wraps=RepositorioReceitasPrevistasEmMemoria())
    preparar_main(monkeypatch, tmp_path, compromissos, receitas)
    monkeypatch.setattr("builtins.input", lambda _prompt: modulo.CONFIRMACAO)

    assert modulo.main() == 0
    assert modulo.main() == 0

    compromissos.salvar.assert_called_once()
    receitas.salvar.assert_called_once()
    compromissos.atualizar.assert_called_once()
    receitas.atualizar.assert_called_once()
    (_, compromisso_atualizado), (_, receita_atualizada) = modulo.dados_ficticios()
    assert compromissos.listar()[0].compromisso == compromisso_atualizado
    assert receitas.listar()[0].receita == receita_atualizada
    assert len(compromissos.listar()) == len(receitas.listar()) == 1
    assert not modulo.PENDENCIA_ARQUIVO.exists()


def test_criacao_indeterminada_informa_uuid_e_bloqueia_repeticao(
    monkeypatch, tmp_path, capsys
):
    servico, _, compromissos, receitas = preparar_main(monkeypatch, tmp_path)
    monkeypatch.setattr("builtins.input", lambda _prompt: modulo.CONFIRMACAO)
    identificador = UUID(int=1)
    compromissos.salvar.side_effect = CriacaoIndeterminadaError(
        identificador, Timeout("detalhe sensível")
    )

    assert modulo.main() == 1
    assert f"uuid={identificador}" in capsys.readouterr().out
    assert json.loads(modulo.PENDENCIA_ARQUIVO.read_text()) == {
        "tipo": "compromisso",
        "uuid": str(identificador),
    }
    compromissos.salvar.assert_called_once()
    receitas.salvar.assert_not_called()

    servico.reset_mock()
    assert modulo.main() == 1
    assert "BLOQUEADO" in capsys.readouterr().out
    servico.assert_not_called()
    compromissos.salvar.assert_called_once()
    assert modulo.PENDENCIA_ARQUIVO.exists()


def test_interrupcao_durante_criacao_mantem_bloqueio_sem_uuid(
    monkeypatch, tmp_path, capsys
):
    servico, _, compromissos, receitas = preparar_main(monkeypatch, tmp_path)
    monkeypatch.setattr("builtins.input", lambda _prompt: modulo.CONFIRMACAO)
    compromissos.salvar.side_effect = KeyboardInterrupt()

    assert modulo.main() == 1
    assert json.loads(modulo.PENDENCIA_ARQUIVO.read_text()) == {
        "tipo": "compromisso",
        "uuid": None,
    }

    servico.reset_mock()
    assert modulo.main() == 1
    assert "BLOQUEADO" in capsys.readouterr().out
    servico.assert_not_called()
    compromissos.salvar.assert_called_once()
    receitas.salvar.assert_not_called()


def test_timeout_da_receita_registra_tipo_e_uuid_sem_repetir(monkeypatch, tmp_path):
    compromissos = Mock(wraps=RepositorioCompromissosEmMemoria())
    receitas = Mock()
    receitas.listar.return_value = []
    preparar_main(monkeypatch, tmp_path, compromissos, receitas)
    monkeypatch.setattr("builtins.input", lambda _prompt: modulo.CONFIRMACAO)
    identificador = UUID(int=2)
    receitas.salvar.side_effect = CriacaoReceitaIndeterminadaError(
        identificador, Timeout("resposta perdida")
    )

    assert modulo.main() == 1
    assert json.loads(modulo.PENDENCIA_ARQUIVO.read_text()) == {
        "tipo": "receita_prevista",
        "uuid": str(identificador),
    }
    compromissos.salvar.assert_called_once()
    receitas.salvar.assert_called_once()
