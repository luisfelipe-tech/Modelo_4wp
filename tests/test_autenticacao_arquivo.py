"""Cadastro da voz a partir de um arquivo de áudio + refinamento ao vivo (embedder simulado)."""
import json
import shutil
import wave
from pathlib import Path

import numpy as np
import pytest

from autenticacao_voz import (
    SR, AutenticadorVoz, ConfigAuth, carregar_audio_arquivo, extrair_fala,
)

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg não instalado")


def tom(freq: float, amp: float = 0.3, seg: float = 2.5) -> np.ndarray:
    t = np.arange(int(SR * seg)) / SR
    rng = np.random.default_rng(1)
    return (amp * np.sin(2 * np.pi * freq * t) + 0.001 * rng.standard_normal(t.size)).astype(np.float32)


def embedder_falso(audio: np.ndarray) -> np.ndarray:
    esp = np.abs(np.fft.rfft(audio))
    v = np.array([f.sum() for f in np.array_split(esp, 8)]) + 1e-9
    return v / np.linalg.norm(v)


def gravar_wav(caminho: Path, audio: np.ndarray, sr: int = 48000) -> Path:
    """Grava um wav (em 48 kHz, como um áudio de celular) para o ffmpeg reamostrar para 16 kHz."""
    n = int(len(audio) * sr / SR)
    reamostrado = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio)
    with wave.open(str(caminho), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(reamostrado, -1, 1) * 32767).astype(np.int16).tobytes())
    return caminho


def montar(tmp_path: Path, audios=()) -> tuple[AutenticadorVoz, list]:
    falas, fila = [], list(audios)
    auth = AutenticadorVoz(falas.append, lambda seg: fila.pop(0), lambda a: "",
                           embedder_falso, ConfigAuth(pasta=tmp_path / "auth"))
    return auth, falas


def audio_com_silencios(freq: float) -> np.ndarray:
    """Fala curta, silêncio longo, fala de novo (como um áudio de WhatsApp com pausas)."""
    sil = np.zeros(int(2.0 * SR), dtype=np.float32)
    return np.concatenate([tom(freq, seg=2.0), sil, tom(freq, seg=2.0), sil, tom(freq, seg=1.5)])


def test_carrega_e_reamostra_para_16k(tmp_path):
    arq = gravar_wav(tmp_path / "voz.wav", tom(180, seg=2.0))
    a = carregar_audio_arquivo(arq)
    assert abs(len(a) / SR - 2.0) < 0.1 and a.dtype == np.float32


def test_arquivo_inexistente_da_erro_claro(tmp_path):
    with pytest.raises(FileNotFoundError):
        carregar_audio_arquivo(tmp_path / "nao_existe.ogg")


def test_extrair_fala_remove_silencio_longo():
    fala = extrair_fala(audio_com_silencios(180))
    assert 4.5 < len(fala) / SR < 6.5  # ~5,5 s de fala dos 9,5 s totais


def test_cadastro_por_arquivo_reconhece_a_voz_e_barra_outra(tmp_path):
    arq = gravar_wav(tmp_path / "minha_voz.wav", audio_com_silencios(200))
    auth, _ = montar(tmp_path)
    r = auth.cadastrar_de_arquivo(arq, "Luis Felipe", "2512")
    assert r["usuario"] == "luis" and r["amostras"] >= 2 and r["fala_s"] > 4

    perfil = json.loads((tmp_path / "auth" / "perfil.json").read_text())
    assert perfil["baseline_db"] is None and perfil["origem"] == "arquivo"
    assert "2512" not in json.dumps(perfil)           # senha nunca em texto
    assert not list((tmp_path / "auth").glob("*.wav"))  # nenhum áudio guardado

    # mesma voz, volume bem diferente (microfone do PC): reconhecida e SEM cair em "longe"
    assert auth.avaliar_voz(tom(205, amp=0.02, seg=3.0)).situacao == "reconhecida"
    # outra pessoa (timbre diferente): não é reconhecida
    assert auth.avaliar_voz(tom(1800, seg=3.0)).situacao != "reconhecida"


def test_cadastro_exige_fala_suficiente_e_senha_valida(tmp_path):
    curto = gravar_wav(tmp_path / "curto.wav", tom(200, seg=1.0))
    auth, _ = montar(tmp_path)
    with pytest.raises(ValueError, match="fala útil"):
        auth.cadastrar_de_arquivo(curto, "felipe", "2512")
    ok = gravar_wav(tmp_path / "ok.wav", audio_com_silencios(200))
    with pytest.raises(ValueError, match="dígitos"):
        auth.cadastrar_de_arquivo(ok, "felipe", "abcd")
    with pytest.raises(ValueError, match="dígitos"):
        auth.cadastrar_de_arquivo(ok, "felipe", "12")
    assert not auth.existe_perfil()


def test_senha_cadastrada_por_arquivo_funciona_na_fala(tmp_path):
    arq = gravar_wav(tmp_path / "v.wav", audio_com_silencios(200))
    auth, falas = montar(tmp_path, audios=[tom(1800, seg=3.0)])
    auth.cadastrar_de_arquivo(arq, "felipe", "2512")
    auth.transcrever = lambda a: "dois cinco um dois"
    auth.ouvir = lambda seg: tom(1800, seg=1.0)
    res = auth.autenticar(tom(1800, seg=3.0))  # voz diferente -> pede a senha falada
    assert res.autenticado and res.metodo == "senha"


def test_refinar_soma_amostras_do_microfone_e_calibra(tmp_path):
    arq = gravar_wav(tmp_path / "v.wav", audio_com_silencios(200))
    mic = [tom(210 + i * 4, amp=0.05, seg=4.5) for i in range(5)]
    auth, falas = montar(tmp_path, audios=mic)
    auth.cadastrar_de_arquivo(arq, "felipe", "2512")
    antes = np.load(tmp_path / "auth" / "voz.npy").shape[0]

    r = auth.refinar()
    assert r["adicionadas"] == 5
    assert np.load(tmp_path / "auth" / "voz.npy").shape[0] == antes + 5
    perfil = json.loads((tmp_path / "auth" / "perfil.json").read_text())
    assert perfil["baseline_db"] is not None and 0.40 <= perfil["limiar_alto"] <= 0.70
    assert perfil["origem"] == "arquivo+microfone"
    # agora a checagem de "longe" volta a valer: voz bem mais baixa que a de referência
    assert auth.avaliar_voz(tom(205, amp=0.006, seg=3.0)).situacao == "longe"


def test_refinar_com_amostras_ruins_nao_estraga_o_cadastro(tmp_path):
    arq = gravar_wav(tmp_path / "v.wav", audio_com_silencios(200))
    silencio = [np.zeros(int(4.5 * SR), dtype=np.float32)] * 10
    auth, _ = montar(tmp_path, audios=silencio)
    auth.cadastrar_de_arquivo(arq, "felipe", "2512")
    antes = (tmp_path / "auth" / "perfil.json").read_text()
    assert auth.refinar()["adicionadas"] == 0
    assert (tmp_path / "auth" / "perfil.json").read_text() == antes
