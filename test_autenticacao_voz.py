"""Testes da lógica de autenticação (sem microfone nem modelo), com embedder simulado."""
from pathlib import Path

import numpy as np
import pytest

from autenticacao_voz import SR, AutenticadorVoz, ConfigAuth, senha_para_digitos


def tom(freq: float, amp: float = 0.3, seg: float = 2.5) -> np.ndarray:
    t = np.arange(int(SR * seg)) / SR
    rng = np.random.default_rng(0)
    return (amp * np.sin(2 * np.pi * freq * t) + 0.001 * rng.standard_normal(t.size)).astype(np.float32)


def embedder_falso(audio: np.ndarray) -> np.ndarray:
    """Vetor = energia em 8 faixas de frequência, normalizado (invariante ao volume)."""
    esp = np.abs(np.fft.rfft(audio))
    faixas = np.array_split(esp, 8)
    v = np.array([f.sum() for f in faixas]) + 1e-9
    return v / np.linalg.norm(v)


class Cena:
    """Dublê de falar/ouvir/transcrever, com filas de respostas roteirizadas."""

    def __init__(self, audios=(), textos=()):
        self.falas: list[str] = []
        self.audios = list(audios)
        self.textos = list(textos)

    def falar(self, t):
        self.falas.append(t)

    def ouvir(self, seg):
        return self.audios.pop(0)

    def transcrever(self, a):
        return self.textos.pop(0)


@pytest.mark.parametrize("fala,esperado", [
    ("2512", "2512"),
    ("2 5 1 2", "2512"),
    ("2.512", "2512"),
    ("dois cinco um dois", "2512"),
    ("Dois, cinco, um, dois.", "2512"),
    ("vinte e cinco doze", "2512"),
    ("dois mil quinhentos e doze", "2512"),
    ("a senha é 2512", "2512"),
    ("zero um dois três", "0123"),
    ("", ""),
])
def test_senha_para_digitos(fala, esperado):
    assert senha_para_digitos(fala) == esperado


def montar(tmp_path: Path, cena: Cena, **cfg) -> AutenticadorVoz:
    conf = ConfigAuth(pasta=tmp_path / "auth", **cfg)
    return AutenticadorVoz(cena.falar, cena.ouvir, cena.transcrever, embedder_falso, conf)


def cadastrar(tmp_path: Path, **cfg) -> AutenticadorVoz:
    voz = [tom(200 + i * 5) for i in range(5)]
    cena = Cena(
        audios=[tom(150)] * 3 + voz,  # usuário, senha, confirmação, 5 frases
        textos=["Felipe", "2512", "dois cinco um dois"],
    )
    auth = montar(tmp_path, cena, **cfg)
    assert auth.cadastrar() is True
    return auth


def trocar_cena(auth: AutenticadorVoz, cena: Cena) -> None:
    auth.falar, auth.ouvir, auth.transcrever = cena.falar, cena.ouvir, cena.transcrever


def test_cadastro_nao_guarda_senha_em_texto(tmp_path):
    auth = cadastrar(tmp_path)
    conteudo = (auth.cfg.pasta / "perfil.json").read_text()
    assert "2512" not in conteudo
    assert oct((auth.cfg.pasta / "perfil.json").stat().st_mode & 0o777) == "0o600"


def test_voz_reconhecida_perto_nao_pede_senha(tmp_path):
    auth = cadastrar(tmp_path)
    cena = Cena()
    trocar_cena(auth, cena)
    res = auth.autenticar(tom(210))
    assert res.autenticado and res.metodo == "voz"
    assert cena.falas == []


def test_voz_longe_pede_senha_e_aceita(tmp_path):
    auth = cadastrar(tmp_path)
    cena = Cena(audios=[tom(1000)], textos=["dois cinco um dois"])
    trocar_cena(auth, cena)
    res = auth.autenticar(tom(210, amp=0.02))  # mesma voz, bem mais baixa = longe
    assert res.autenticado and res.metodo == "senha"
    assert "distante" in cena.falas[0]


def test_voz_desconhecida_pede_senha(tmp_path):
    auth = cadastrar(tmp_path)
    cena = Cena(audios=[tom(1000)], textos=["2512"])
    trocar_cena(auth, cena)
    res = auth.autenticar(tom(3000))
    assert res.autenticado and res.metodo == "senha"
    assert "não reconheci" in cena.falas[0]


def test_senha_errada_bloqueia_e_persiste(tmp_path):
    relogio = {"t": 1000.0}
    auth = cadastrar(tmp_path)
    auth.relogio = lambda: relogio["t"]
    cena = Cena(audios=[tom(1000)] * 3, textos=["1111", "2222", "3333"])
    trocar_cena(auth, cena)
    res = auth.autenticar(tom(3000))
    assert not res.autenticado

    # mesmo "reiniciando" (novo objeto), o bloqueio continua valendo
    cena2 = Cena()
    auth2 = montar(tmp_path, cena2)
    auth2.relogio = lambda: relogio["t"] + 10
    res2 = auth2.autenticar(tom(210))  # até a voz certa fica barrada durante o bloqueio
    assert not res2.autenticado and res2.motivo == "bloqueado"

    # depois do tempo, volta ao normal
    auth2.relogio = lambda: relogio["t"] + 10_000
    assert auth2.autenticar(tom(210)).metodo == "voz"


def test_acao_critica_exige_senha_se_configurado(tmp_path):
    auth = cadastrar(tmp_path, senha_em_acoes_criticas=True)
    cena = Cena(audios=[tom(1000)], textos=["2512"])
    trocar_cena(auth, cena)
    res = auth.autenticar(tom(210), acao_critica=True)
    assert res.metodo == "senha"
    assert "sensível" in cena.falas[0]


def test_senha_curta_no_cadastro_e_recusada(tmp_path):
    cena = Cena(audios=[tom(150)] * 7, textos=["Felipe", "12", "12", "12", "12", "12", "12"])
    auth = montar(tmp_path, cena)
    assert auth.cadastrar() is False
    assert not auth.existe_perfil()
