"""
autenticacao_voz.py - Autenticação por voz + senha falada para o Jarvis.

Fluxo
-----
1a vez : pede o usuário -> define a senha (falada, com confirmação) -> aprende a voz (5 frases).
Depois : toda fala de comando tem a voz verificada.
         Voz reconhecida e perto do microfone  -> administrador, sem pedir nada.
         Voz desconhecida, diferente ou longe  -> pede a senha.
Senha errada várias vezes -> bloqueio temporário (persistido em disco).

Segurança
---------
- A senha nunca é guardada nem logada em texto: só hash scrypt com salt.
- Nenhum áudio é gravado em disco; só o "voice print" (192 números) e o hash.
- Tudo local. O modelo de voz (SpeechBrain ECAPA-TDNN) baixa uma vez e depois roda offline.

Uso rápido
----------
    python autenticacao_voz.py --cadastrar   # primeira vez
    python autenticacao_voz.py --testar      # mostra score/nível ao vivo (para calibrar)
    python autenticacao_voz.py --resetar     # apaga o cadastro
    python autenticacao_voz.py --cadastrar-de-arquivo minha_voz.ogg   # cadastra a partir de uma gravação
    python autenticacao_voz.py --refinar     # soma amostras ao vivo do seu microfone (recomendado)

Integração (no loop principal do Jarvis):
    auth = AutenticadorVoz(falar, ouvir, transcrever)
    if not auth.existe_perfil():
        auth.cadastrar()
    ...
    res = auth.autenticar(audio_do_comando)   # incluir o "Jarvis" no início do áudio ajuda
    if not res.autenticado:
        return
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import subprocess
import time
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

import numpy as np

SR = 16_000  # taxa de amostragem esperada (Hz), mono, float32 em [-1, 1]

FRASES_CADASTRO = [
    "Jarvis, toque a minha playlist de estudo",
    "Jarvis, qual é o horário de hoje",
    "Jarvis, abra o navegador, por favor",
    "Jarvis, aumente o volume para cinquenta",
    "Jarvis, estou pronto para trabalhar",
    "Jarvis, organize os meus arquivos",
]

MENSAGENS = {
    "longe": "Perdoe-me, senhor, o senhor parece estar um pouco distante do microfone. "
             "Poderia confirmar a senha?",
    "diferente": "Sua voz soa um pouco diferente do habitual, senhor. "
                 "Por segurança, poderia confirmar a senha?",
    "desconhecida": "Perdoe-me, não reconheci a sua voz. Poderia informar a senha, por favor?",
    "curta": "Não consegui captar o suficiente da sua voz, senhor. Poderia informar a senha?",
    "critica": "Esta ação é sensível, senhor. Poderia confirmar a senha?",
    "repetir": "Pode repetir a senha, por favor?",
    "ok": "Senha confirmada. Acesso liberado, senhor.",
    "bloqueado": "Perdoe-me, o acesso de administrador está bloqueado por mais {minutos} minuto(s). "
                 "Por segurança, só posso atender pedidos básicos até lá.",
}


# --------------------------------------------------------------------------- config
@dataclass
class ConfigAuth:
    pasta: Path = Path.home() / ".jarvis" / "auth"
    limiar_alto: float = 0.55        # padrão; o cadastro recalibra com a sua voz
    limiar_minimo: float = 0.30      # abaixo disso a voz é considerada desconhecida
    queda_db_longe: float = 12.0     # mais baixo que no cadastro por tanto = "longe"
    duracao_minima_s: float = 1.0    # fala mínima para dar para verificar a voz
    amostras_cadastro: int = 5
    segundos_por_amostra: float = 4.5
    segundos_senha: float = 5.0
    max_tentativas_senha: int = 3
    bloqueio_s: int = 300            # dobra a cada bloqueio seguido (até 16x)
    min_digitos_senha: int = 4
    senha_em_acoes_criticas: bool = False  # True = ações críticas pedem senha mesmo com voz ok
    validade_senha_s: int = 0        # >0: após acertar a senha, libera comandos por esse tempo


# --------------------------------------------------------------------------- texto/senha
def normalizar(texto: str) -> str:
    """minúsculas, sem acento e sem pontuação."""
    nfd = unicodedata.normalize("NFD", texto.lower())
    sem_acento = "".join(c for c in nfd if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9 ]+", " ", sem_acento).strip()


_UNID = {"zero": 0, "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4,
         "cinco": 5, "seis": 6, "sete": 7, "oito": 8, "nove": 9}
_TEEN = {"dez": 10, "onze": 11, "doze": 12, "treze": 13, "catorze": 14, "quatorze": 14,
         "quinze": 15, "dezesseis": 16, "dezessete": 17, "dezoito": 18, "dezenove": 19}
_DEZ = {"vinte": 20, "trinta": 30, "quarenta": 40, "cinquenta": 50, "sessenta": 60,
        "setenta": 70, "oitenta": 80, "noventa": 90}
_CENT = {"cem": 100, "cento": 100, "duzentos": 200, "trezentos": 300, "quatrocentos": 400,
         "quinhentos": 500, "seiscentos": 600, "setecentos": 700, "oitocentos": 800,
         "novecentos": 900}


def senha_para_digitos(texto: str) -> str:
    """
    Converte o que o STT entendeu em uma string de dígitos.
    Aceita: "2512", "2 5 1 2", "2.512", "dois cinco um dois",
            "vinte e cinco doze", "dois mil quinhentos e doze".
    """
    grupos: list[str] = []
    atual: Optional[int] = None
    ultimo = 99          # só aceita termos de nível menor que este dentro do mesmo número
    usou_mil = False

    def fechar() -> None:
        nonlocal atual, ultimo, usou_mil
        if atual is not None:
            grupos.append(str(atual))
        atual, ultimo, usou_mil = None, 99, False

    for t in normalizar(texto).split():
        if t.isdigit():
            fechar()
            grupos.append(t)
            continue
        if t == "e":
            continue
        if t == "mil":
            if usou_mil:
                fechar()
            atual = 1000 if atual is None else atual * 1000
            usou_mil, ultimo = True, 4
            continue
        if t in _UNID:
            nivel, valor, novo_ultimo = 1, _UNID[t], 1
        elif t in _TEEN:
            nivel, valor, novo_ultimo = 2, _TEEN[t], 1
        elif t in _DEZ:
            nivel, valor, novo_ultimo = 2, _DEZ[t], 2
        elif t in _CENT:
            nivel, valor, novo_ultimo = 3, _CENT[t], 3
        else:
            continue  # palavra qualquer ("senha", "é", ...)
        if atual is not None and nivel >= ultimo:
            fechar()
        atual = valor if atual is None else atual + valor
        ultimo = novo_ultimo
    fechar()
    return "".join(grupos)


def _hash_senha(senha: str, salt: bytes) -> str:
    return hashlib.scrypt(senha.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32).hex()


def _saudacao() -> str:
    h = datetime.now().hour
    return "Bom dia" if h < 12 else "Boa tarde" if h < 18 else "Boa noite"


# --------------------------------------------------------------------------- áudio
def _frames_db(audio: np.ndarray, tam: int = 480) -> np.ndarray:
    """Nível (dBFS) de cada janela de 30 ms."""
    n = len(audio) // tam
    if n == 0:
        return np.array([])
    f = audio[: n * tam].astype(np.float64).reshape(n, tam)
    return 20 * np.log10(np.sqrt((f ** 2).mean(axis=1)) + 1e-9)


def nivel_fala_db(audio: np.ndarray) -> float:
    """Nível médio (dBFS) só dos trechos com fala. Serve de proxy para a distância do microfone."""
    db = _frames_db(audio)
    if db.size == 0:
        return -120.0
    corte = max(db.max() - 20, -50.0)
    fala = db[db >= corte]
    return float(fala.mean()) if fala.size else -120.0


def duracao_fala_s(audio: np.ndarray) -> float:
    """Estima a duração ativa usando o mesmo critério de energia de extrair_fala."""
    db = _frames_db(audio)
    if db.size == 0:
        return 0.0

    corte = max(float(db.max()) - 35.0, -60.0)
    ativo = db >= corte

    # Preenche pequenas interrupções entre quadros ativos.
    folga = int(round(0.15 / 0.03))
    if folga > 0:
        ativo = np.convolve(
            ativo.astype(int),
            np.ones(2 * folga + 1, dtype=int),
            mode="same",
        ) > 0

    return float(ativo.sum() * 0.03)


def carregar_audio_arquivo(caminho: Path) -> np.ndarray:
    """Decodifica qualquer áudio (ogg/opus do WhatsApp, mp3, wav...) para float32 mono 16 kHz via ffmpeg."""
    caminho = Path(caminho).expanduser()
    if not caminho.exists():
        raise FileNotFoundError(f"Arquivo não encontrado: {caminho}")
    try:
        res = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(caminho), "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
            capture_output=True, check=True,
        )
    except FileNotFoundError:
        raise RuntimeError("ffmpeg não encontrado. Instale com: sudo apt install ffmpeg")
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"ffmpeg não conseguiu ler {caminho.name}: {e.stderr.decode(errors='ignore')[:200]}")
    return np.frombuffer(res.stdout, dtype=np.float32).copy()


def extrair_fala(audio: np.ndarray, margem_db: float = 35.0, folga_s: float = 0.15) -> np.ndarray:
    """
    Junta só os trechos com fala (gravações de WhatsApp têm longos silêncios digitais).
    Mantém uma folga em volta de cada trecho para não cortar o começo/fim das palavras.
    """
    db = _frames_db(audio)
    if db.size == 0:
        return np.zeros(0, dtype=np.float32)
    ativo = db >= max(db.max() - margem_db, -60.0)
    folga = int(round(folga_s / 0.03))
    if folga > 0:
        ativo = np.convolve(ativo.astype(int), np.ones(2 * folga + 1, dtype=int), mode="same") > 0
    frames = audio[: len(db) * 480].reshape(len(db), 480)
    return frames[ativo].reshape(-1).astype(np.float32)


def _limiar_por_amostras(embs: np.ndarray, indices: list[int]) -> float:
    """Pior parecença (leave-one-out) entre as amostras `indices` e o resto -> limiar calibrado."""
    scores = []
    for i in indices:
        resto = np.delete(embs, i, axis=0).mean(axis=0)
        resto /= np.linalg.norm(resto) + 1e-9
        scores.append(float(embs[i] @ resto))
    return float(np.clip(min(scores) - 0.05, 0.40, 0.70))


class EmbedderECAPA:
    """Gera o 'voice print' (192 números) com SpeechBrain ECAPA-TDNN, local, em CPU."""

    def __init__(self, pasta_modelo: Path):
        self.pasta = pasta_modelo
        self._modelo = None
        self._torch = None

    def _carregar(self) -> None:
        import torch
        try:
            from speechbrain.inference.speaker import EncoderClassifier
        except ImportError:  # speechbrain antigo
            from speechbrain.pretrained import EncoderClassifier
        self._torch = torch
        self._modelo = EncoderClassifier.from_hparams(
            source="speechbrain/spkrec-ecapa-voxceleb",
            savedir=str(self.pasta),
            run_opts={"device": "cpu"},
        )

    def __call__(self, audio: np.ndarray) -> np.ndarray:
        if self._modelo is None:
            self._carregar()
        with self._torch.no_grad():
            x = self._torch.from_numpy(audio.astype(np.float32)).unsqueeze(0)
            emb = self._modelo.encode_batch(x)
        v = emb.squeeze().cpu().numpy().astype(np.float64)
        return v / (np.linalg.norm(v) + 1e-9)


# --------------------------------------------------------------------------- resultados
@dataclass
class AvaliacaoVoz:
    situacao: str    # reconhecida | longe | diferente | desconhecida | curta
    score: float
    nivel_db: float


@dataclass
class ResultadoAuth:
    autenticado: bool
    metodo: Optional[str]      # "voz" | "senha" | "senha_recente" | None
    motivo: str
    usuario: Optional[str] = None
    score: float = 0.0


# --------------------------------------------------------------------------- autenticador
class AutenticadorVoz:
    """
    falar(texto)            -> toca/fala o texto (bloqueante: só retorna quando terminar de falar)
    ouvir(segundos)         -> np.ndarray float32 mono 16 kHz com a fala (pode ser o seu VAD)
    transcrever(audio)      -> str (faster-whisper em português)
    """

    def __init__(
        self,
        falar: Callable[[str], None],
        ouvir: Callable[[float], np.ndarray],
        transcrever: Callable[[np.ndarray], str],
        embedder: Optional[Callable[[np.ndarray], np.ndarray]] = None,
        config: Optional[ConfigAuth] = None,
        relogio: Callable[[], float] = time.time,
    ):
        self.falar, self.ouvir, self.transcrever = falar, ouvir, transcrever
        self.cfg = config or ConfigAuth()
        self.embedder = embedder or EmbedderECAPA(self.cfg.pasta / "modelo")
        self.relogio = relogio
        self._liberado_ate = 0.0
        self.cfg.pasta.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._p_perfil = self.cfg.pasta / "perfil.json"
        self._p_emb = self.cfg.pasta / "voz.npy"
        self._p_estado = self.cfg.pasta / "estado.json"
        self._p_historico_voz = self.cfg.pasta / "historico_voz.json"
        self._audio_senha_confirmada: Optional[np.ndarray] = None

    # ---- persistência (arquivos só do dono, permissão 600)
    def _gravar_privado(self, caminho: Path, conteudo: str) -> None:
        fd = os.open(caminho, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(conteudo)

    def existe_perfil(self) -> bool:
        return self._p_perfil.exists() and self._p_emb.exists()

    def _perfil(self) -> Optional[dict]:
        if not self.existe_perfil():
            return None
        return json.loads(self._p_perfil.read_text(encoding="utf-8"))

    def _centroide(self) -> np.ndarray:
        c = np.load(self._p_emb).mean(axis=0)
        return c / (np.linalg.norm(c) + 1e-9)

    def _registrar_amostra_voz(
        self, audio: np.ndarray, origem: str, score: Optional[float] = None
    ) -> bool:
        """Acrescenta uma impressão de voz autorizada e metadados, sem guardar áudio bruto."""
        if not self.existe_perfil() or duracao_fala_s(audio) < self.cfg.duracao_minima_s:
            return False
        nivel_db = nivel_fala_db(audio)
        if nivel_db <= -45:
            return False

        embedding = self.embedder(extrair_fala(audio)).astype(np.float64)
        antigas = np.load(self._p_emb)
        todas = np.vstack([antigas, embedding.reshape(1, -1)])
        np.save(self._p_emb, todas)
        os.chmod(self._p_emb, 0o600)
        perfil = self._perfil()
        if perfil is not None:
            perfil["limiar_alto"] = _limiar_por_amostras(todas, list(range(len(todas))))
            self._gravar_privado(self._p_perfil, json.dumps(perfil))

        historico = []
        if self._p_historico_voz.exists():
            try:
                historico = json.loads(self._p_historico_voz.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                historico = []
        historico.append({
            "data": datetime.now().astimezone().isoformat(timespec="seconds"),
            "origem": origem,
            "duracao_s": round(duracao_fala_s(audio), 2),
            "nivel_db": round(nivel_db, 1),
            "score": round(float(score), 4) if score is not None else None,
        })
        fd = os.open(self._p_historico_voz, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(historico, f, ensure_ascii=False, indent=2)
        return True

    def historico_amostras_voz(self) -> list[dict]:
        """Retorna o resumo local das amostras autorizadas usadas no perfil."""
        if not self._p_historico_voz.exists():
            return []
        try:
            return json.loads(self._p_historico_voz.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def _estado(self) -> dict:
        if self._p_estado.exists():
            return json.loads(self._p_estado.read_text(encoding="utf-8"))
        return {"bloqueado_ate": 0.0, "bloqueios": 0}

    def _salvar_estado(self, est: dict) -> None:
        self._gravar_privado(self._p_estado, json.dumps(est))

    def resetar(self) -> None:
        for p in (self._p_perfil, self._p_emb, self._p_estado, self._p_historico_voz):
            p.unlink(missing_ok=True)

    # ---- cadastro (primeira vez)
    def cadastrar(self) -> bool:
        self.falar(f"{_saudacao()}. Ainda não tenho o seu cadastro. "
                   "Para começarmos, qual é o seu usuário?")
        usuario = self._ouvir_usuario()
        if not usuario:
            self.falar("Perdoe-me, não consegui entender o usuário. Podemos tentar novamente depois.")
            return False

        credencial = self._definir_senha(usuario)
        if credencial is None:
            self.falar("Não consegui confirmar a senha. Podemos tentar novamente depois, senhor.")
            return False
        salt_hex, hash_hex = credencial

        self.falar("Agora vou aprender a sua voz. Repita as frases que eu disser, em tom normal, "
                   "a uma distância confortável do microfone.")
        embs, niveis = self._coletar_amostras()
        if len(embs) < 3:
            self.falar("Não consegui captar amostras suficientes da sua voz. Vamos tentar de novo depois.")
            return False

        embs_arr = np.vstack(embs)
        # calibra: quão parecidas são as suas próprias amostras entre si
        scores = []
        for i in range(len(embs_arr)):
            resto = np.delete(embs_arr, i, axis=0).mean(axis=0)
            resto /= np.linalg.norm(resto) + 1e-9
            scores.append(float(embs_arr[i] @ resto))
        limiar = float(np.clip(min(scores) - 0.05, 0.40, 0.70))

        np.save(self._p_emb, embs_arr)
        os.chmod(self._p_emb, 0o600)
        self._gravar_privado(self._p_perfil, json.dumps({
            "usuario": usuario, "salt": salt_hex, "hash": hash_hex,
            "baseline_db": float(np.mean(niveis)), "limiar_alto": limiar,
        }))
        self._salvar_estado({"bloqueado_ate": 0.0, "bloqueios": 0})
        self.falar(f"Cadastro concluído. Seja bem-vindo, {usuario.capitalize()}. Estou às suas ordens.")
        return True

    def _ouvir_usuario(self) -> Optional[str]:
        ignorar = {"meu", "nome", "usuario", "eu", "sou", "o", "a", "me", "chamo", "e", "de"}
        for _ in range(3):
            texto = self.transcrever(self.ouvir(4.0))
            for t in normalizar(texto).split():
                if t not in ignorar and t.isalpha() and len(t) >= 2:
                    return t
            self.falar("Desculpe, não entendi. Qual é o seu usuário?")
        return None

    def _definir_senha(self, usuario: str) -> Optional[tuple[str, str]]:
        for _ in range(3):
            self.falar(f"Prazer, {usuario.capitalize()}. Vou definir a sua senha de administrador. "
                       "Diga a senha, por favor.")
            s1 = senha_para_digitos(self.transcrever(self.ouvir(self.cfg.segundos_senha)))
            if len(s1) < self.cfg.min_digitos_senha:
                self.falar(f"A senha precisa ter ao menos {self.cfg.min_digitos_senha} dígitos.")
                continue
            self.falar("Para confirmar, repita a senha.")
            s2 = senha_para_digitos(self.transcrever(self.ouvir(self.cfg.segundos_senha)))
            if s1 == s2:
                salt = secrets.token_bytes(16)
                return salt.hex(), _hash_senha(s1, salt)
            self.falar("As senhas não conferem. Vamos tentar novamente.")
        return None

    def _coletar_amostras(self) -> tuple[list[np.ndarray], list[float]]:
        embs: list[np.ndarray] = []
        niveis: list[float] = []
        for frase in FRASES_CADASTRO[: self.cfg.amostras_cadastro]:
            for _ in range(2):
                self.falar(f"Repita, por favor: {frase}")
                audio = self.ouvir(self.cfg.segundos_por_amostra)
                if duracao_fala_s(audio) >= 1.5 and nivel_fala_db(audio) > -45:
                    embs.append(self.embedder(extrair_fala(audio)))
                    niveis.append(nivel_fala_db(audio))
                    break
                self.falar("Não consegui ouvir bem. Mais uma vez, por favor.")
        return embs, niveis

    # ---- cadastro a partir de uma gravação (ex.: áudio de voz do WhatsApp)
    def cadastrar_de_arquivo(
        self, caminho: Path, usuario: str, senha_digitos: str, limiar_alto: float = 0.45
    ) -> dict:
        """
        Aprende a voz de um arquivo de áudio, sem microfone. O áudio fica só na memória: nada dele
        é copiado; só o voice print (números) e o hash da senha vão para ~/.jarvis/auth.

        Como uma gravação de celular soa diferente do microfone do PC, o limiar começa mais
        brando (0,45) e o nível de "longe" fica desligado até você rodar --refinar.
        """
        usuario = normalizar(usuario).split(" ")[0] if usuario.strip() else ""
        if not usuario:
            raise ValueError("Informe o nome do usuário.")
        if not senha_digitos.isdigit() or len(senha_digitos) < self.cfg.min_digitos_senha:
            raise ValueError(f"A senha deve ter só dígitos, no mínimo {self.cfg.min_digitos_senha}.")

        fala = extrair_fala(carregar_audio_arquivo(caminho))
        dur = len(fala) / SR
        if dur < 3.0:
            raise ValueError(f"Só {dur:.1f}s de fala útil no arquivo; preciso de pelo menos 3 s. "
                             "Grave uma frase mais longa, falando continuamente.")

        # Uma impressão da fala toda + janelas de 3 s (passo de 1 s): mais amostras = limiar mais honesto
        embs = [self.embedder(fala)]
        jan, passo = int(3.0 * SR), int(1.0 * SR)
        for ini in range(0, max(1, len(fala) - jan + 1), passo):
            trecho = fala[ini: ini + jan]
            if len(trecho) >= jan:
                embs.append(self.embedder(trecho))
        embs_arr = np.vstack(embs)

        salt = secrets.token_bytes(16)
        np.save(self._p_emb, embs_arr)
        os.chmod(self._p_emb, 0o600)
        self._gravar_privado(self._p_perfil, json.dumps({
            "usuario": usuario, "salt": salt.hex(), "hash": _hash_senha(senha_digitos, salt),
            "baseline_db": None, "limiar_alto": float(limiar_alto), "origem": "arquivo",
        }))
        self._salvar_estado({"bloqueado_ate": 0.0, "bloqueios": 0})
        return {"usuario": usuario, "fala_s": dur, "amostras": len(embs), "limiar_alto": limiar_alto}

    def refinar(self, frases: Optional[list[str]] = None) -> dict:
        """
        Soma amostras AO VIVO do microfone ao cadastro existente e recalibra o limiar e o nível
        de referência (baseline) com a sua voz real no seu microfone. Não pede senha nem usuário.
        """
        perfil = self._perfil()
        if perfil is None:
            raise RuntimeError("Sem cadastro. Rode --cadastrar ou --cadastrar-de-arquivo primeiro.")
        frases = frases or FRASES_CADASTRO[: self.cfg.amostras_cadastro]
        self.falar("Vou refinar o reconhecimento da sua voz. Repita as frases em tom normal.")
        novas, niveis = [], []
        for frase in frases:
            for _ in range(2):
                self.falar(f"Repita, por favor: {frase}")
                audio = self.ouvir(self.cfg.segundos_por_amostra)
                if duracao_fala_s(audio) >= 1.5 and nivel_fala_db(audio) > -45:
                    novas.append(self.embedder(extrair_fala(audio)))
                    niveis.append(nivel_fala_db(audio))
                    break
                self.falar("Não consegui ouvir bem. Mais uma vez, por favor.")
        if len(novas) < 3:
            self.falar("Não captei amostras suficientes. O cadastro continua como estava.")
            return {"adicionadas": 0}

        antigas = np.load(self._p_emb)
        todas = np.vstack([antigas, *novas])
        indices_novas = list(range(len(antigas), len(todas)))
        limiar = _limiar_por_amostras(todas, indices_novas)
        np.save(self._p_emb, todas)
        os.chmod(self._p_emb, 0o600)
        perfil["baseline_db"] = float(np.mean(niveis))
        perfil["limiar_alto"] = limiar
        perfil["origem"] = "arquivo+microfone"
        self._gravar_privado(self._p_perfil, json.dumps(perfil))
        self.falar("Pronto. Reconhecimento refinado com a sua voz no microfone.")
        return {"adicionadas": len(novas), "limiar_alto": limiar, "baseline_db": perfil["baseline_db"]}

    # ---- verificação
    def avaliar_voz(self, audio: np.ndarray) -> AvaliacaoVoz:
        perfil = self._perfil()
        nivel = nivel_fala_db(audio)

        if perfil is None:
            return AvaliacaoVoz("desconhecida", 0.0, nivel)

        duracao = duracao_fala_s(audio)
        if duracao < self.cfg.duracao_minima_s:
            return AvaliacaoVoz("curta", 0.0, nivel)

        baseline = perfil.get("baseline_db")
        if baseline is not None and nivel < baseline - self.cfg.queda_db_longe:
            return AvaliacaoVoz("longe", 0.0, nivel)

        fala = extrair_fala(audio)
        if len(fala) < int(self.cfg.duracao_minima_s * SR):
            return AvaliacaoVoz("curta", 0.0, nivel)

        score = float(self.embedder(fala) @ self._centroide())

        if score < self.cfg.limiar_minimo:
            return AvaliacaoVoz("desconhecida", score, nivel)
        if score < perfil["limiar_alto"]:
            return AvaliacaoVoz("diferente", score, nivel)
        return AvaliacaoVoz("reconhecida", score, nivel)

    def autenticar(self, audio: np.ndarray, acao_critica: bool = False) -> ResultadoAuth:
        self._audio_senha_confirmada = None
        perfil = self._perfil()
        if perfil is None:
            return ResultadoAuth(False, None, "sem_cadastro")
        usuario = perfil["usuario"]

        est = self._estado()
        if est["bloqueado_ate"] > self.relogio():
            minutos = int((est["bloqueado_ate"] - self.relogio()) // 60) + 1
            self.falar(MENSAGENS["bloqueado"].format(minutos=minutos))
            return ResultadoAuth(False, None, "bloqueado", usuario)

        forcar_senha = acao_critica and self.cfg.senha_em_acoes_criticas
        if self._liberado_ate > self.relogio() and not forcar_senha:
            return ResultadoAuth(True, "senha_recente", "sessao_por_senha", usuario)

        aval = self.avaliar_voz(audio)
        if aval.situacao == "reconhecida" and not forcar_senha:
            try:
                self._registrar_amostra_voz(audio, "voz_reconhecida", aval.score)
            except Exception:
                pass  # Persistência de aprendizado não pode bloquear um comando autenticado.
            return ResultadoAuth(True, "voz", "voz_reconhecida", usuario, aval.score)

        motivo = "critica" if (aval.situacao == "reconhecida" and forcar_senha) else aval.situacao
        self.falar(MENSAGENS[motivo])
        if self._pedir_senha(perfil):
            # A senha correta autoriza incorporar a fala rejeitada e a fala da senha.
            # Guardamos apenas embeddings e métricas, nunca o áudio ou a transcrição.
            try:
                self._registrar_amostra_voz(audio, "senha_confirmada", aval.score)
                if self._audio_senha_confirmada is not None:
                    self._registrar_amostra_voz(self._audio_senha_confirmada, "senha_confirmada")
            except Exception:
                pass  # A senha correta continua válida mesmo se não for possível atualizar o perfil.
            if self.cfg.validade_senha_s > 0:
                self._liberado_ate = self.relogio() + self.cfg.validade_senha_s
            return ResultadoAuth(True, "senha", f"senha_apos_{motivo}", usuario, aval.score)
        return ResultadoAuth(False, None, "senha_incorreta", usuario, aval.score)

    def _pedir_senha(self, perfil: dict) -> bool:
        salt = bytes.fromhex(perfil["salt"])
        for tentativa in range(self.cfg.max_tentativas_senha):
            if tentativa > 0:
                self.falar(MENSAGENS["repetir"])
            audio_senha = self.ouvir(self.cfg.segundos_senha)
            digitos = senha_para_digitos(self.transcrever(audio_senha))
            if digitos and hmac.compare_digest(_hash_senha(digitos, salt), perfil["hash"]):
                self._audio_senha_confirmada = np.asarray(audio_senha, dtype=np.float32).copy()
                self._salvar_estado({"bloqueado_ate": 0.0, "bloqueios": 0})
                self.falar(MENSAGENS["ok"])
                return True
            restantes = self.cfg.max_tentativas_senha - tentativa - 1
            if restantes > 0:
                self.falar(f"Esta senha não confere. Resta{'m' if restantes > 1 else ''} "
                           f"{restantes} tentativa{'s' if restantes > 1 else ''}.")
        est = self._estado()
        duracao = self.cfg.bloqueio_s * 2 ** min(est["bloqueios"], 4)
        self._salvar_estado({"bloqueado_ate": self.relogio() + duracao, "bloqueios": est["bloqueios"] + 1})
        self.falar(f"Por segurança, o acesso de administrador ficará bloqueado por "
                   f"{max(1, duracao // 60)} minuto(s).")
        return False


# --------------------------------------------------------------------------- uso direto (teste)
def _io_padrao(modelo_whisper: str = "small"):
    """Entrada/saída simples para testar sem o resto do Jarvis (gravação de duração fixa)."""
    import sounddevice as sd

    whisper = None
    sintetizador = None

    def falar(texto: str) -> None:
        nonlocal sintetizador
        print(f"Jarvis: {texto}")
        # Usa a voz do Jarvis (Piper) quando houver; senão cai no espeak-ng.
        try:
            if sintetizador is None:
                from voz.tts import SintetizadorVoz
                sintetizador = SintetizadorVoz()
            if sintetizador.motor.disponivel():
                sintetizador.falar_dinamico(texto, bloqueante=True)
                return
        except Exception:
            pass
        subprocess.run(["espeak-ng", "-v", "pt-br", "-s", "160", texto], check=False)

    def ouvir(segundos: float) -> np.ndarray:
        print(f"  (ouvindo por {segundos:.0f}s...)")
        audio = sd.rec(int(segundos * SR), samplerate=SR, channels=1, dtype="float32")
        sd.wait()
        return audio[:, 0]

    def transcrever(audio: np.ndarray) -> str:
        nonlocal whisper
        if whisper is None:  # só carrega quando realmente precisa transcrever
            from faster_whisper import WhisperModel
            whisper = WhisperModel(modelo_whisper, device="cpu", compute_type="int8")
        segmentos, _ = whisper.transcribe(audio, language="pt", beam_size=1, vad_filter=True)
        return " ".join(s.text for s in segmentos)

    return falar, ouvir, transcrever


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Autenticação por voz do Jarvis")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--cadastrar", action="store_true", help="cadastra usuário, senha e voz")
    g.add_argument("--testar", action="store_true", help="mostra situação/score/nível ao vivo")
    g.add_argument("--resetar", action="store_true", help="apaga o cadastro")
    g.add_argument("--cadastrar-de-arquivo", metavar="AUDIO", help="cadastra a voz a partir de uma gravação (ogg, mp3, wav...)")
    g.add_argument("--refinar", action="store_true", help="soma amostras ao vivo do microfone ao cadastro existente")
    g.add_argument("--historico", action="store_true", help="mostra o resumo privado das amostras de voz aprendidas")
    ap.add_argument("--usuario", help="nome do usuário (com --cadastrar-de-arquivo)")
    args = ap.parse_args()

    if args.historico:
        auth = AutenticadorVoz(print, lambda _s: np.zeros(0, dtype=np.float32), lambda _a: "")
        historico = auth.historico_amostras_voz()
        print(f"Amostras de voz aprendidas: {len(historico)}")
        for item in historico:
            score = f" score={item['score']:.3f}" if item.get("score") is not None else ""
            print(f"{item['data']} | {item['origem']} | {item['duracao_s']}s | "
                  f"{item['nivel_db']} dB{score}")
        raise SystemExit(0)

    if args.cadastrar_de_arquivo:
        # Não precisa de microfone nem de Whisper: só ffmpeg + o modelo de voz (SpeechBrain).
        import getpass

        auth = AutenticadorVoz(print, lambda s: np.zeros(0, dtype=np.float32), lambda a: "")
        if auth.existe_perfil() and input("Já existe um cadastro. Substituir? Digite 'sim': ").strip().lower() != "sim":
            raise SystemExit("Mantido o cadastro atual.")
        usuario_ = args.usuario or input("Usuário: ").strip()
        senha_ = getpass.getpass("Defina a senha (só números, ao menos 4; você vai FALAR esses números): ")
        if senha_ != getpass.getpass("Repita a senha: "):
            raise SystemExit("As senhas não conferem. Nada foi salvo.")
        try:
            r = auth.cadastrar_de_arquivo(Path(args.cadastrar_de_arquivo), usuario_, senha_)
        except (ValueError, RuntimeError, FileNotFoundError) as e:
            raise SystemExit(f"Não foi possível cadastrar: {e}")
        print(f"Voz de '{r['usuario']}' cadastrada a partir de {r['fala_s']:.1f}s de fala "
              f"({r['amostras']} amostras, limiar {r['limiar_alto']:.2f}).")
        print("Próximo passo recomendado: python autenticacao_voz.py --refinar  (calibra com o seu microfone)")
        raise SystemExit(0)

    falar_, ouvir_, transcrever_ = _io_padrao()
    auth = AutenticadorVoz(falar_, ouvir_, transcrever_)

    if args.refinar:
        print(auth.refinar())
    elif args.resetar:
        if input("Apagar cadastro de voz e senha? Digite 'sim': ").strip().lower() == "sim":
            auth.resetar()
            print("Cadastro apagado.")
    elif args.cadastrar:
        auth.cadastrar()
    else:
        perfil = auth._perfil()
        if perfil is None:
            raise SystemExit("Sem cadastro. Rode com --cadastrar primeiro.")
        print(f"limiar_alto={perfil['limiar_alto']:.2f} limiar_minimo={auth.cfg.limiar_minimo:.2f} "
              f"baseline={perfil['baseline_db']:.1f} dB. Ctrl+C para sair.")
        while True:
            a = ouvir_(3.0)
            r = auth.avaliar_voz(a)
            print(f"  -> {r.situacao:12s} score={r.score:.2f} nível={r.nivel_db:.1f} dB")
