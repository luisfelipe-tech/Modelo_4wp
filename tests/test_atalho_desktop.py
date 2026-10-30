import os
import subprocess
from pathlib import Path


def test_instalador_registra_atalho_usuario_sem_mudar_sistema(tmp_path):
    projeto = Path(__file__).parents[1]
    destino = tmp_path / "dados_usuario"
    ambiente = dict(os.environ, XDG_DATA_HOME=str(destino))

    sintaxe = subprocess.run(
        ["bash", "-n", str(projeto / "instalar_atalho_desktop.sh")],
        capture_output=True, text=True, check=False,
    )
    assert sintaxe.returncode == 0, sintaxe.stderr

    execucao = subprocess.run(
        [str(projeto / "instalar_atalho_desktop.sh")],
        cwd=projeto, env=ambiente, capture_output=True, text=True, check=False,
    )
    assert execucao.returncode == 0, execucao.stderr
    entrada = (destino / "applications/jarvis.desktop").read_text(encoding="utf-8")
    icone = destino / "icons/hicolor/scalable/apps/jarvis.svg"
    assert f"{projeto}/main.py" in entrada
    assert f"{projeto}/.venv/bin/python" in entrada
    assert "Icon=jarvis" in entrada
    assert icone.read_bytes() == (projeto / "assets/jarvis.svg").read_bytes()
