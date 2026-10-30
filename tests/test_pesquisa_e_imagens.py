"""
tests/test_pesquisa_e_imagens.py - Testes de busca web e recuperação de imagens reais.
"""
from unittest.mock import MagicMock, patch
import pytest
from core.pesquisa_web import PesquisadorWeb, _ParserDuckDuckGo


def test_parser_duckduckgo_extrai_titulo_trecho_e_link_real():
    html = '''<div class="result results_links">
      <h2><a class="result__a" href="https://duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fdoc">Documentação</a></h2>
      <a class="result__snippet">Trecho útil da documentação.</a>
    </div>'''
    parser = _ParserDuckDuckGo(2)
    parser.feed(html)
    assert parser.resultados == [{
        "titulo": "Documentação", "snippet": "Trecho útil da documentação.", "url": "https://example.org/doc"
    }]


def test_pesquisador_web_estrutura_imagens():
    pesquisador = PesquisadorWeb()
    
    # Mock da chamada à API para testar parsing e robustez
    resposta_simulada = {
        "query": {
            "pages": {
                "123": {
                    "title": "File:Linux Mint Logo.png",
                    "imageinfo": [{
                        "url": "https://upload.wikimedia.org/wikipedia/commons/3/3f/Linux_Mint_logo_without_wordmark.svg",
                        "thumburl": "https://upload.wikimedia.org/wikipedia/commons/thumb/3/3f/Linux_Mint_logo_without_wordmark.svg/200px-Linux_Mint_logo_without_wordmark.svg.png",
                        "descriptionurl": "https://commons.wikimedia.org/wiki/File:Linux_Mint_logo_without_wordmark.svg",
                    }],
                }
            }
        }
    }

    with patch("urllib.request.urlopen") as mock_url:
        mock_resp = MagicMock()
        mock_resp.read.return_value = str(resposta_simulada).replace("'", '"').encode("utf-8")
        mock_url.return_value.__enter__.return_value = mock_resp

        imgs = pesquisador.buscar_imagens("Linux Mint", max_imagens=2)
        assert len(imgs) >= 1
        primeira = imgs[0]
        assert "url" in primeira
        assert "thumbnail" in primeira
        assert "titulo" in primeira
        assert "fonte" in primeira
        assert "link_original" in primeira
        assert primeira["url"].startswith("http")


def test_formatar_resumo_com_imagens():
    pesquisador = PesquisadorWeb()
    with patch.object(pesquisador, "buscar_texto", return_value=[{"titulo": "Info", "snippet": "Linux Mint é um SO."}]):
        with patch.object(pesquisador, "buscar_imagens", return_value=[{"url": "http://img.jpg", "titulo": "Foto"}]):
            res = pesquisador.formatar_resumo_com_imagens("Linux Mint")
            assert res["consulta"] == "Linux Mint"
            assert len(res["textos"]) == 1
            assert len(res["imagens"]) == 1
            assert res["total_imagens"] == 1
