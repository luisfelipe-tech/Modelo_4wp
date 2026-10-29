"""
baixar_voz.py - Baixa a voz do Jarvis (Piper, offline) e regenera os áudios pré-gravados.

Uso (com o venv ativo):
    python baixar_voz.py                      # voz padrão: pt_BR-faber-medium
    python baixar_voz.py --voz pt_BR-cadu-medium
    python baixar_voz.py --so-testar          # só fala uma frase de teste

Depois de trocar de voz, ajuste `piper_modelo` em config/voz.yaml.
"""
from __future__ import annotations

import argparse
import sys
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))

URL_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main"


def _urls(nome_voz: str) -> list[tuple[str, str]]:
    """pt_BR-faber-medium -> .../pt/pt_BR/faber/medium/pt_BR-faber-medium.onnx(.json)"""
    try:
        lingua, locutor, qualidade = nome_voz.split("-")
    except ValueError:
        raise SystemExit(f"Nome de voz inválido: {nome_voz!r}. Exemplo: pt_BR-faber-medium")
    pasta = f"{URL_BASE}/{lingua.split('_')[0]}/{lingua}/{locutor}/{qualidade}"
    return [(f"{pasta}/{nome_voz}.onnx", f"{nome_voz}.onnx"),
            (f"{pasta}/{nome_voz}.onnx.json", f"{nome_voz}.onnx.json")]


def _baixar(url: str, destino: Path) -> None:
    if destino.exists() and destino.stat().st_size > 0:
        print(f"  já existe: {destino.name}")
        return
    print(f"  baixando {destino.name} ...")
    parcial = destino.with_suffix(destino.suffix + ".part")

    def progresso(blocos, tam_bloco, total):
        if total > 0:
            pct = min(100, blocos * tam_bloco * 100 // total)
            print(f"\r    {pct}%", end="", flush=True)

    urllib.request.urlretrieve(url, parcial, progresso)
    parcial.rename(destino)
    print()


def main() -> int:
    ap = argparse.ArgumentParser(description="Baixa a voz do Jarvis (Piper)")
    ap.add_argument("--voz", default="pt_BR-faber-medium")
    ap.add_argument("--so-testar", action="store_true")
    args = ap.parse_args()

    from voz.tts import MODELOS_DIR, GeradorAudioPredefinido, MotorPiper, SintetizadorVoz

    if not args.so_testar:
        MODELOS_DIR.mkdir(parents=True, exist_ok=True)
        try:
            for url, nome in _urls(args.voz):
                _baixar(url, MODELOS_DIR / nome)
        except Exception as e:
            print(f"\nNão consegui baixar a voz: {e}")
            print("Confira sua internet e tente de novo. O Jarvis segue falando com o espeak-ng.")
            return 1

    # Regenera os áudios pré-gravados (os antigos eram só bipes)
    motor = MotorPiper()
    if not motor.disponivel():
        print(f"Modelo não encontrado em {motor.caminho_modelo}. Confira `piper_modelo` em config/voz.yaml.")
        return 1
    print("Gerando saudações e 'Sim, senhor' com a nova voz...")
    GeradorAudioPredefinido(motor=motor).gerar_todos(forcar=True)

    print("Teste de voz:")
    SintetizadorVoz().falar_dinamico("Olá, senhor. Todos os sistemas estão operacionais.")
    print("Pronto.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
