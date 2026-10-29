"""tests/test_piper_tts.py - Voz Piper: caminho principal, fallbacks e limpeza de texto."""
import wave
from pathlib import Path
from unittest.mock import MagicMock

from voz.tts import GeradorAudioPredefinido, MotorPiper, SintetizadorVoz


def _wav(caminho: Path, segundos: float, sr: int = 22050) -> None:
    with wave.open(str(caminho), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b"\x00\x00" * int(sr * segundos))


def _motor_falso(disponivel: bool = True) -> MagicMock:
    motor = MagicMock(spec=MotorPiper)
    motor.disponivel.return_value = disponivel

    def sintetizar(texto, destino):
        _wav(destino, 1.5)
        return True

    motor.sintetizar.side_effect = sintetizar
    return motor


def test_motor_indisponivel_sem_modelo(tmp_path):
    motor = MotorPiper()
    motor.caminho_modelo = tmp_path / "nao_existe.onnx"
    assert motor.disponivel() is False
    assert motor.sintetizar("Olá", tmp_path / "x.wav") is False


def test_limpar_para_fala_remove_markdown_e_emojis():
    t = SintetizadorVoz.limpar_para_fala("📋 **Plano**:\n• Opção 1 (Recomendada).")
    assert "*" not in t and "📋" not in t and "•" not in t and "\n" not in t
    assert "Plano" in t and "Opção 1" in t


def test_bipes_sao_regenerados_quando_ha_motor(tmp_path):
    _wav(tmp_path / "sim_senhor_1.wav", 0.4)  # bipe antigo
    gerador = GeradorAudioPredefinido(audio_dir=tmp_path, motor=_motor_falso(True))
    gerador.gerar_todos()
    with wave.open(str(tmp_path / "sim_senhor_1.wav")) as w:
        assert w.getnframes() / w.getframerate() > 1.0


def test_bipes_ficam_sem_motor_real(tmp_path, monkeypatch):
    monkeypatch.setattr("voz.tts.shutil.which", lambda _: None)
    _wav(tmp_path / "sim_senhor_1.wav", 0.4)
    gerador = GeradorAudioPredefinido(audio_dir=tmp_path, motor=_motor_falso(False))
    assert gerador._precisa_gerar(tmp_path / "sim_senhor_1.wav", forcar=False) is False
    assert gerador._precisa_gerar(tmp_path / "sim_senhor_1.wav", forcar=True) is True


def test_falar_dinamico_usa_piper_e_toca_arquivo(tmp_path):
    sint = SintetizadorVoz()
    sint.motor = _motor_falso(True)
    sint.tocador = MagicMock()
    sint.falar_dinamico("**Feito**, senhor. Segunda frase. Terceira. Quarta.", bloqueante=True)

    texto_falado = sint.motor.sintetizar.call_args[0][0]
    assert "*" not in texto_falado
    assert "Quarta" not in texto_falado  # respeita fala_max_frases = 3
    sint.tocador.tocar_arquivo.assert_called_once()


def test_falar_dinamico_cai_no_espeak_se_piper_falhar(monkeypatch):
    sint = SintetizadorVoz()
    sint.motor = _motor_falso(False)
    sint.tocador = MagicMock()
    sint.tocador._interrupcao_protegida = False
    chamadas = []
    processo = MagicMock()
    monkeypatch.setattr("voz.tts.shutil.which", lambda n: "/usr/bin/espeak-ng" if n == "espeak-ng" else None)
    monkeypatch.setattr(
        "voz.tts.subprocess.Popen",
        lambda cmd, **kw: (chamadas.append(cmd) or processo),
    )
    sint.falar_dinamico("Olá, senhor.", bloqueante=True)
    assert chamadas and chamadas[0][0] == "espeak-ng"
    processo.wait.assert_called_once()
