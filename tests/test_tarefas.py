import sqlite3
import subprocess
import uuid

import pytest

from core.tarefas import GerenciadorTarefas


def _projeto_git(tmp_path):
    raiz = tmp_path / "projeto"
    testes = raiz / "tests"
    testes.mkdir(parents=True)
    arquivo = testes / "test_demo.py"
    arquivo.write_text("def test_demo():\n    assert 2 + 2 == 4\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=raiz, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=raiz, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=raiz, check=True)
    subprocess.run(["git", "add", "tests/test_demo.py"], cwd=raiz, check=True)
    subprocess.run(["git", "commit", "-qm", "fixture"], cwd=raiz, check=True)
    return raiz, arquivo


def _gerenciador(tmp_path):
    raiz, arquivo = _projeto_git(tmp_path)
    db = tmp_path.parent / f"tarefas-{uuid.uuid4().hex}.db"
    return GerenciadorTarefas(db, raiz), arquivo


def test_tarefa_pytest_persiste_etapas_e_verifica_diff(tmp_path):
    gestor, arquivo = _gerenciador(tmp_path)
    criada = gestor.criar_tarefa_testes(arquivo.name, "Felipe")

    resultado = gestor.confirmar(criada["id"])

    assert resultado["estado"] == "concluida"
    assert [etapa["estado"] for etapa in resultado["etapas"]] == ["concluida", "concluida"]
    assert resultado["resultado"] == {"aprovados": 1, "falhos": 0, "sem_execucao": 0, "diff_limpo": True}
    with sqlite3.connect(gestor.caminho) as conn:
        colunas = {linha[1] for linha in conn.execute("PRAGMA table_info(tarefas)")}
        assert "solicitacao" not in colunas and "conteudo" not in colunas


def test_tarefa_reiniciada_nao_reexecuta_ate_retoma_explicita(tmp_path):
    gestor, arquivo = _gerenciador(tmp_path)
    criada = gestor.criar_tarefa_testes(arquivo.name)
    with sqlite3.connect(gestor.caminho) as conn:
        conn.execute("UPDATE tarefas SET estado='em_execucao',etapa_atual=0 WHERE id=?", (criada["id"],))
        conn.execute("UPDATE etapas_tarefa SET estado='em_execucao' WHERE tarefa_id=? AND numero=0", (criada["id"],))

    recuperado = GerenciadorTarefas(gestor.caminho, gestor.raiz)
    interrompida = recuperado.obter(criada["id"])
    assert interrompida["estado"] == "interrompida"
    assert interrompida["etapas"][0]["estado"] == "interrompida"
    final = recuperado.confirmar(criada["id"], retomar=True)
    assert final["estado"] == "concluida"


def test_pausa_ocorre_entre_etapas_e_retoma_do_checkpoint(tmp_path, monkeypatch):
    gestor, arquivo = _gerenciador(tmp_path)
    criada = gestor.criar_tarefa_testes(arquivo.name)
    chamadas = []

    def rodar(comando, identificador, cancelamento, timeout):
        chamadas.append(comando)
        if "pytest" in comando:
            gestor.pausar(identificador)
            return {"codigo": 0, "texto": "1 passed in 0.01s"}
        return {"codigo": 0, "texto": ""}

    monkeypatch.setattr(gestor, "_rodar", rodar)
    pausada = gestor.confirmar(criada["id"])
    assert pausada["estado"] == "pausada"
    assert [e["estado"] for e in pausada["etapas"]] == ["concluida", "pendente"]

    concluida = gestor.confirmar(criada["id"], retomar=True)
    assert concluida["estado"] == "concluida"
    assert len(chamadas) == 2
    assert "pytest" not in chamadas[1]


def test_cancelamento_de_tarefa_pendente_e_persistente(tmp_path):
    gestor, arquivo = _gerenciador(tmp_path)
    criada = gestor.criar_tarefa_testes(arquivo.name)
    cancelada = gestor.cancelar(criada["id"])
    assert cancelada["estado"] == "cancelada"
    with pytest.raises(ValueError, match="confirmação"):
        gestor.confirmar(criada["id"])


def test_cancelamento_durante_etapa_fecha_estado_e_audita(tmp_path, monkeypatch):
    gestor, arquivo = _gerenciador(tmp_path)
    criada = gestor.criar_tarefa_testes(arquivo.name)

    def rodar(_comando, identificador, _cancelamento, *, timeout):
        gestor.cancelar(identificador)
        return {"codigo": -15, "texto": "saída não persistida"}

    monkeypatch.setattr(gestor, "_rodar", rodar)
    resultado = gestor.confirmar(criada["id"])
    assert resultado["estado"] == "cancelada"
    assert resultado["etapas"][0]["estado"] == "cancelada"
    assert "saída não persistida" not in repr(resultado)


def test_alteracao_do_arquivo_invalida_tarefa_pendente(tmp_path):
    gestor, arquivo = _gerenciador(tmp_path)
    criada = gestor.criar_tarefa_testes(arquivo.name)
    arquivo.write_text("def test_changed():\n    assert True\n", encoding="utf-8")
    with pytest.raises(ValueError, match="mudou"):
        gestor.confirmar(criada["id"])
    assert gestor.obter(criada["id"])["estado"] == "falhou"


def test_caminho_nao_allowlisted_e_recusado(tmp_path):
    gestor, _arquivo = _gerenciador(tmp_path)
    with pytest.raises(ValueError, match="somente"):
        gestor.criar_tarefa_testes("../secret.txt")
