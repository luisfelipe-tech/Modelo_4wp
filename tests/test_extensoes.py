import asyncio

import pytest

from core.extensoes import ErroExtensao, RegistroExtensoes, registro_extensoes
from interface.servidor import ServidorHUD


def test_extensao_declara_ferramentas_e_aplica_permissoes(tmp_path):
    from pathlib import Path
    registro = RegistroExtensoes(Path(__file__).parents[1])
    chamada = []
    manifesto = {
        "id": "exemplo_local", "nome": "Exemplo", "finalidade": "Teste de extensão.",
        "ferramentas": [{"id": "somar", "descricao": "Soma valores"}],
        "permissoes": ["leitura"], "dependencias": ["json"],
        "configuracoes": {"limite": {"tipo": "inteiro", "padrao": 3}},
        "testes": ["tests/test_extensoes.py"],
    }
    registro.registrar(manifesto, {"somar": lambda a, b: chamada.append(a + b) or (a + b)})
    with pytest.raises(PermissionError, match="leitura"):
        registro.executar("exemplo_local", "somar", {"a": 2, "b": 5})
    assert registro.executar("exemplo_local", "somar", {"a": 2, "b": 5}, {"leitura"}) == 7
    assert chamada == [7]
    estado = registro.listar()[0]
    assert estado["estado"] == "disponivel"
    assert estado["testes"] == [{"caminho": "tests/test_extensoes.py", "presente": True}]


def test_registro_rejeita_ids_duplicados_handlers_e_permissoes_invalidas(tmp_path):
    registro = RegistroExtensoes(tmp_path)
    manifesto = {"id": "ext_teste", "nome": "Teste", "ferramentas": [{"id": "ler"}],
                 "permissoes": [], "dependencias": [], "configuracoes": {}, "testes": []}
    registro.registrar(manifesto, {"ler": lambda: "ok"})
    with pytest.raises(ErroExtensao, match="ID"):
        registro.registrar(manifesto, {"ler": lambda: "ok"})
    with pytest.raises(ErroExtensao, match="[Hh]andlers"):
        RegistroExtensoes(tmp_path).registrar(manifesto, {})
    manifesto_invalido = dict(manifesto, id="ext_invalida", permissoes=["sudo"])
    with pytest.raises(ErroExtensao, match="permissão"):
        RegistroExtensoes(tmp_path).registrar(manifesto_invalido, {"ler": lambda: "ok"})


def test_arquivo_python_solto_nao_e_importado_automaticamente(tmp_path):
    marcador = tmp_path / "importado.txt"
    (tmp_path / "plugin_solto.py").write_text(
        f"from pathlib import Path\nPath({str(marcador)!r}).write_text('executado')\n",
        encoding="utf-8",
    )
    registro = RegistroExtensoes(tmp_path)
    assert registro.listar() == []
    assert not marcador.exists()


def test_worker_de_processo_so_registra_explicitamente_e_exige_permissao(tmp_path, monkeypatch):
    marcador = tmp_path / "executado.txt"
    worker = tmp_path / "worker.py"
    worker.write_text(
        f"from pathlib import Path\nPath({str(marcador)!r}).write_text('executado')\n",
        encoding="utf-8",
    )
    registro = RegistroExtensoes(tmp_path)
    manifesto = {
        "id": "worker_isolado", "nome": "Worker isolado", "finalidade": "Teste de isolamento.",
        "ferramentas": [{"id": "rodar", "descricao": "Executa protocolo JSON isolado"}],
        "permissoes": ["leitura"], "dependencias": [], "configuracoes": {}, "testes": [],
    }
    registro.registrar_processo_isolado(manifesto, worker)
    monkeypatch.setattr(registro, "_executar_worker_isolado", lambda *_a, **_k: {"ok": True})

    with pytest.raises(PermissionError):
        registro.executar("worker_isolado", "rodar")
    assert registro.executar("worker_isolado", "rodar", permissoes_concedidas={"leitura"}) == {"ok": True}
    assert not marcador.exists()


def test_comando_worker_isolado_tem_namespaces_e_mounts_restritos(tmp_path):
    from pathlib import Path
    import sys
    registro = RegistroExtensoes(tmp_path)
    worker = tmp_path / "worker.py"
    worker.write_text("print('{}')", encoding="utf-8")

    comando = registro._comando_bubblewrap(worker)

    assert comando[0].endswith("unshare")
    assert comando[1:5] == ["--user", "--map-root-user", "--net", "--fork"]
    assert "--unshare-user" in comando and "--unshare-net" not in comando
    assert "--uid" in comando and comando[comando.index("--uid") + 1] == "65534"
    assert "--clearenv" in comando
    assert comando[comando.index(str(Path(sys.prefix).resolve())) + 1] == "/venv"
    assert comando[comando.index(str(worker)) + 1] == "/worker.py"
    assert not any(comando[i:i + 3] == ["--ro-bind", str(tmp_path), "/project"] for i in range(len(comando) - 2))


def test_worker_bubblewrap_isolado_real_quando_host_permite(tmp_path):
    import json
    import os
    import sys

    worker = tmp_path / "worker_probe.py"
    worker.write_text(
        "import json, os, sys\n"
        "json.load(sys.stdin)\n"
        "routes = open('/proc/net/route', encoding='ascii').read().splitlines()[1:]\n"
        "v6_routes = [row.split() for row in open('/proc/net/ipv6_route', encoding='ascii').read().splitlines()]\n"
        "v4_ifaces = sorted({row.split()[-1] for row in routes})\n"
        "v6_ifaces = sorted({row[-1] for row in v6_routes if row})\n"
        "print(json.dumps({'uid': os.getuid(), 'interfaces_ipv4': v4_ifaces, 'interfaces_ipv6': v6_ifaces, 'projeto_visivel': os.path.exists('/home/felipe/Documentos/Javis/core/extensoes.py')}))\n",
        encoding="utf-8",
    )
    registro = RegistroExtensoes(tmp_path)
    try:
        resultado = registro._executar_worker_isolado(worker, "probe", {})
    except ErroExtensao as exc:
        # Ambientes que bloqueiam user namespaces devem recusar o worker.
        assert "isolamento" in str(exc).lower() or "bubblewrap" in str(exc).lower()
    else:
        assert resultado == {
            "uid": 65534, "interfaces_ipv4": [], "interfaces_ipv6": ["lo"], "projeto_visivel": False,
        }


def test_worker_isolado_falha_fechado_sem_bubblewrap(tmp_path, monkeypatch):
    import core.extensoes as modulo
    worker = tmp_path / "worker.py"
    worker.write_text("raise SystemExit(0)", encoding="utf-8")
    registro = RegistroExtensoes(tmp_path)
    manifesto = {
        "id": "sem_sandbox", "nome": "Sem sandbox", "finalidade": "Teste de bloqueio.",
        "ferramentas": [{"id": "rodar"}], "permissoes": [], "dependencias": [],
        "configuracoes": {}, "testes": [],
    }
    monkeypatch.setattr(modulo.shutil, "which", lambda _x: None)

    with pytest.raises(ErroExtensao, match="não está instalado"):
        registro.registrar_processo_isolado(manifesto, worker)


def test_catalogo_real_tem_manifestos_completos_e_rotas_hud():
    from pathlib import Path
    itens = registro_extensoes.listar()
    ids = {item["id"] for item in itens}
    assert {"base_documental", "automacoes_diagnostico", "grafo_conhecimento", "audio"} <= ids
    for item in itens:
        assert item["nome"] and item["finalidade"]
        assert item["ferramentas"]
        assert "permissoes" in item and "dependencias" in item
        assert "configuracoes" in item and "testes" in item and "estado" in item

    servidor = ServidorHUD()
    rota = next(r.endpoint for r in servidor.app.routes if getattr(r, "path", None) == "/api/extensoes")
    assert asyncio.run(rota()) == itens
    html = (Path(__file__).parents[1] / "interface/web/index.html").read_text(encoding="utf-8")
    js = (Path(__file__).parents[1] / "interface/web/app.js").read_text(encoding="utf-8")
    assert "EXTENSÕES E FERRAMENTAS REGISTRADAS" in html
    assert "fetch('/api/extensoes')" in js
