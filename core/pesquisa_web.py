"""
core/pesquisa_web.py - Módulo de Pesquisa Web e Recuperação de Imagens Reais.
Busca dados em tempo real e recupera imagens reais com metadados (título, fonte e link original).
Não inventa URLs fictícias e trata falhas de rede com elegância.
"""
from __future__ import annotations

import html
import json
import re
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

from core.config_loader import ConfigManager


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

            blocos = re.findall(
                r'<div class="result__body">.*?<a class="result__url" href="(?P<link>[^"]+)".*?<h2 class="result__title">.*?<a class="result__snippet[^>]*>(?P<snippet>.*?)</a>',
                conteudo,
                re.DOTALL,
            )

            # Fallback mais flexível se o layout variar
            if not blocos:
                snippets = re.findall(r'<a class="result__snippet[^>]*>(.*?)</a>', conteudo, re.DOTALL)
                titulos = re.findall(r'<a class="result__url"[^>]*href="([^"]+)"', conteudo)
                for i, sn in enumerate(snippets[:max_resultados]):
                    txt = html.unescape(re.sub(r"<[^>]+>", "", sn)).strip()
                    lnk = titulos[i] if i < len(titulos) else ""
                    if txt:
                        resultados.append({
                            "titulo": f"Resultado {i+1}",
                            "snippet": txt,
                            "url": lnk,
                        })
            else:
                for match in blocos[:max_resultados]:
                    lnk = match[0].strip()
                    snip = html.unescape(re.sub(r"<[^>]+>", "", match[1])).strip()
                    resultados.append({
                        "titulo": lnk.split("//")[-1].split("/")[0],
                        "snippet": snip,
                        "url": lnk,
                    })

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
