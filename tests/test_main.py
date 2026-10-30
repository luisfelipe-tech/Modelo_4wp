"""Testes do ciclo de inicialização da aplicação."""
import asyncio
import sys
import threading
from types import SimpleNamespace

import main as modulo_main
import uvicorn


def test_janela_nativa_roda_na_thread_principal_e_servidor_em_background(monkeypatch, capsys):
    servidor_criado = {}
    janela_aberta_na_thread_principal = []

    class ConfigFake:
        pass

    class ServidorHudFake:
        def __init__(self, **_kwargs):
            self.app = object()
            servidor_criado["hud"] = self

        def iniciar_transmissao_eventos(self, loop):
            servidor_criado["loop"] = loop

        def parar(self):
            pass

    class ServidorUvicornFake:
        def __init__(self, _config):
            self.started = False
            self.should_exit = False
            servidor_criado["uvicorn"] = self

        async def serve(self):
            self.started = True
            while not self.should_exit:
                await asyncio.sleep(0.005)

    class JanelaFake:
        def __init__(self, **_kwargs):
            pass

        def abrir(self):
            janela_aberta_na_thread_principal.append(threading.current_thread() is threading.main_thread())
            return True

    monkeypatch.setattr(sys, "argv", ["main.py", "--porta", "18767", "--sem-voz"])
    monkeypatch.setattr(modulo_main, "_estado_hud_existente", lambda _porta: "livre")
    monkeypatch.setattr(modulo_main, "ConfigManager", ConfigFake)
    monkeypatch.setattr(modulo_main, "JarvisCerebro", lambda **_kwargs: object())
    monkeypatch.setattr(modulo_main.secrets, "token_urlsafe", lambda _tamanho: "token-de-teste")
    monkeypatch.setattr(
        uvicorn,
        "Config",
        lambda **_kwargs: object(),
    )
    monkeypatch.setattr(uvicorn, "Server", ServidorUvicornFake)
    monkeypatch.setattr("interface.janela.GerenciadorJanela", JanelaFake)
    monkeypatch.setattr("interface.servidor.ServidorHUD", ServidorHudFake)

    modulo_main.main()

    assert janela_aberta_na_thread_principal == [True]
    assert servidor_criado["uvicorn"].should_exit is True
    assert not servidor_criado["loop"].is_running()
    assert "token-de-teste" not in capsys.readouterr().out
