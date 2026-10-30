from pathlib import Path
import re


def test_lock_python_linux_esta_totalmente_fixado_e_integrado_ao_instalador():
    raiz = Path(__file__).resolve().parent.parent
    lock = raiz / "requirements-linux-py312.lock"
    linhas = [linha.strip() for linha in lock.read_text(encoding="utf-8").splitlines()
              if linha.strip() and not linha.lstrip().startswith("#")]
    assert linhas
    assert all(re.fullmatch(r"[A-Za-z0-9_.-]+==[A-Za-z0-9+_.!~-]+", linha) for linha in linhas)
    nomes = [linha.split("==", 1)[0].lower().replace("_", "-") for linha in linhas]
    assert len(nomes) == len(set(nomes))
    assert {"fastapi", "uvicorn", "websockets", "numpy", "pyyaml", "pytest", "torch", "torchaudio"} <= set(nomes)

    instalador = (raiz / "instalar.sh").read_text(encoding="utf-8")
    assert "pip install -r requirements-linux-py312.lock" in instalador
    assert "--extra-index-url https://download.pytorch.org/whl/cpu" in instalador
