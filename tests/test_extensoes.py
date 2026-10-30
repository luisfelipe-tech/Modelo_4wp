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
