"""
core/pesquisa_web.py - Módulo de Pesquisa Web e Recuperação de Imagens Reais.
Busca dados em tempo real e recupera imagens reais com metadados (título, fonte e link original).
Não inventa URLs fictícias e trata falhas de rede com elegância.
"""
from __future__ import annotations

import html
import json
import re
from html.parser import HTMLParser
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

from core.config_loader import ConfigManager


class _ParserDuckDuckGo(HTMLParser):
    """Extrai título, trecho e link sem depender da ordem dos elementos do HTML."""

    def __init__(self, limite: int):
        super().__init__(convert_charrefs=True)
        self.limite = limite
        self.profundidade = 0
        self.profundidade_resultado = 0
        self.resultado: Optional[Dict[str, str]] = None
        self.campo: Optional[str] = None
        self.resultados: List[Dict[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        atributos = dict(attrs)
        classes = set((atributos.get("class") or "").split())
        if tag == "div":
            self.profundidade += 1
            if self.resultado is None and any(c == "result" or c.startswith("result__") for c in classes):
                self.resultado = {"titulo": "", "snippet": "", "url": ""}
                self.profundidade_resultado = self.profundidade
            return
        if self.resultado is None or tag != "a":
            return
        if classes & {"result__a", "result__url", "result__title"}:
            self.campo = "titulo"
            self.resultado["url"] = atributos.get("href") or ""
        elif "result__snippet" in classes:
            self.campo = "snippet"

    def handle_data(self, data: str) -> None:
        if self.resultado is not None and self.campo:
            self.resultado[self.campo] += data

    def handle_endtag(self, tag: str) -> None:
        if tag == "a":
            self.campo = None
        elif tag == "div":
            if self.resultado is not None and self.profundidade == self.profundidade_resultado:
                titulo = re.sub(r"\s+", " ", self.resultado["titulo"]).strip()
                trecho = re.sub(r"\s+", " ", self.resultado["snippet"]).strip()
                url = _normalizar_link_busca(self.resultado["url"])
                if trecho and url and len(self.resultados) < self.limite:
                    self.resultados.append({"titulo": titulo or "Resultado da web", "snippet": trecho, "url": url})
                self.resultado = None
            self.profundidade = max(0, self.profundidade - 1)


def _normalizar_link_busca(link: str) -> str:
    if not link:
        return ""
    if link.startswith("//"):
        link = "https:" + link
    parsed = urllib.parse.urlparse(link)
    if parsed.hostname and parsed.hostname.endswith("duckduckgo.com") and parsed.path == "/l/":
        link = urllib.parse.parse_qs(parsed.query).get("uddg", [""])[0]
    return link if link.startswith(("https://", "http://")) else ""


class PesquisadorWeb:
    """Realiza buscas na internet e extrai imagens e textos informativos reais."""

    def __init__(self, config_mgr: Optional[ConfigManager] = None):
        self.config_mgr = config_mgr or ConfigManager()
        self.user_agent = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

    def buscar_texto(self, consulta: str, max_resultados: int = 4) -> List[Dict[str, str]]:
        """Busca resultados textuais da web via DuckDuckGo HTML."""
        termo = urllib.parse.quote_plus(consulta.strip())
        url = f"https://html.duckduckgo.com/html/?q={termo}"
        req = urllib.request.Request(url, headers={"User-Agent": self.user_agent})

        resultados = []
        try:
            with urllib.request.urlopen(req, timeout=7.0) as resp:
                conteudo = resp.read().decode("utf-8", errors="ignore")

            parser = _ParserDuckDuckGo(max_resultados)
            parser.feed(conteudo)
            resultados = parser.resultados

        except Exception as exc:
            print(f"[Jarvis][Pesquisa] Erro na busca web: {exc}")

        return resultados

    def buscar_imagens(self, consulta: str, max_imagens: int = 6) -> List[Dict[str, Any]]:
        """
        Recupera imagens reais utilizando a API pública da Wikimedia Commons e DuckDuckGo.
        Garante URLs válidas, metadados de atribuição e link original.
        """
        imagens: List[Dict[str, Any]] = []
        termo_limpo = consulta.strip()

        # 1. Busca na API pública do Wikimedia Commons / Wikipedia (altamente confiável e com imagens reais)
        try:
            url_wiki = (
                f"https://commons.wikimedia.org/w/api.php?action=query&generator=search"
                f"&gsrnamespace=6&gsrsearch={urllib.parse.quote(termo_limpo)}"
                f"&gsrlimit={max_imagens}&prop=imageinfo&iiprop=url|size|mime|extmetadata&format=json"
            )
            req = urllib.request.Request(url_wiki, headers={"User-Agent": self.user_agent})
            with urllib.request.urlopen(req, timeout=6.0) as resp:
                dados = json.loads(resp.read().decode("utf-8", errors="ignore"))

            pages = dados.get("query", {}).get("pages", {})
            for page_id, page in pages.items():
                imageinfo = page.get("imageinfo", [{}])[0]
                img_url = imageinfo.get("url")
                thumb_url = imageinfo.get("thumburl") or img_url
                desc_url = imageinfo.get("descriptionurl") or img_url

                titulo_raw = page.get("title", "").replace("File:", "").replace("Ficheiro:", "")
                titulo = re.sub(r"\.[a-zA-Z0-9]+$", "", titulo_raw).replace("_", " ")

                if img_url and any(img_url.lower().endswith(ext) for ext in [".jpg", ".jpeg", ".png", ".webp", ".svg"]):
                    imagens.append({
                        "titulo": titulo or "Imagem Wikimedia Commons",
                        "url": img_url,
                        "thumbnail": thumb_url,
                        "fonte": "Wikimedia Commons",
                        "link_original": desc_url,
                        "descricao": f"Imagem pública: {titulo}",
                    })
                if len(imagens) >= max_imagens:
                    break
        except Exception as e:
            print(f"[Jarvis][Imagens] Busca Wikimedia falhou: {e}")

        # 2. Se a Wikimedia não tiver imagens suficientes, busca via DuckDuckGo Images VQD
        if len(imagens) < max_imagens:
            try:
                # Primeiro obtém o token VQD
                url_vqd = f"https://duckduckgo.com/?q={urllib.parse.quote(termo_limpo)}&iax=images&ia=images"
                req_vqd = urllib.request.Request(url_vqd, headers={"User-Agent": self.user_agent})
                with urllib.request.urlopen(req_vqd, timeout=5.0) as resp_vqd:
                    vqd_html = resp_vqd.read().decode("utf-8", errors="ignore")

                m_vqd = re.search(r'vqd=([0-9-]+)', vqd_html)
                if m_vqd:
                    vqd_token = m_vqd.group(1)
                    url_api = f"https://duckduckgo.com/i.js?l=wt-wt&o=json&q={urllib.parse.quote(termo_limpo)}&vqd={vqd_token}&f=,,,&p=1"
                    req_api = urllib.request.Request(url_api, headers={"User-Agent": self.user_agent})
                    with urllib.request.urlopen(req_api, timeout=5.0) as resp_api:
                        dados_api = json.loads(resp_api.read().decode("utf-8", errors="ignore"))

                    for item in dados_api.get("results", []):
                        img_url = item.get("image")
                        orig_url = item.get("url")
                        title = item.get("title") or "Imagem Web"
                        source = item.get("source") or "Web"
                        thumb = item.get("thumbnail") or img_url

                        if img_url and img_url.startswith("http"):
                            imagens.append({
                                "titulo": html.unescape(title),
                                "url": img_url,
                                "thumbnail": thumb,
                                "fonte": source,
                                "link_original": orig_url or img_url,
                                "descricao": f"Fonte: {source}",
                            })
                        if len(imagens) >= max_imagens:
                            break
            except Exception as e:
                print(f"[Jarvis][Imagens] Busca DuckDuckGo Images falhou: {e}")

        return imagens[:max_imagens]

    def formatar_resumo_com_imagens(self, consulta: str) -> Dict[str, Any]:
        """Executa busca e retorna texto resumido e lista de imagens."""
        textos = self.buscar_texto(consulta, max_resultados=3)
        imagens = self.buscar_imagens(consulta, max_imagens=4)
        return {
            "consulta": consulta,
            "textos": textos,
            "imagens": imagens,
            "total_imagens": len(imagens),
        }


pesquisador_web = PesquisadorWeb()
