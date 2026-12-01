from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Callable

# importando as lib necessarias (modulo de audio) 
import pyttsx3


# Funcao Cria o mecanismo de conversao de txt para fala 
def criar_motor():
    return pyttsx3.init()


#Funcao Lista das vozes disponiveis 

def listas_vozes():
    motor = criar_motor()
    return motor.getProperty("voices")

# funcao transforma txt em audio 

def texto_para_audio(texto, caminho_saida):

    motor = criar_motor()
    motor.save_to_file(
        texto,
        str(caminho_saida),
    )

    motor.runAndWait()


def texto_para_audio_em_partes(
    partes: Iterable[str],
    pasta_saida: str | Path,
    ao_progredir: Callable[[int, float], None] | None = None,
) -> Iterator[Path]:
    pasta = Path(pasta_saida)
    pasta.mkdir(parents=True, exist_ok=True)

    for indice, texto in enumerate(partes, start=1):
        if not texto.strip():
            continue

        caminho_audio = pasta / f"parte-{indice:04d}.wav"
        motor = pyttsx3.Engine()
        try:
            if ao_progredir:
                def registrar_palavra(nome, localizacao, tamanho):
                    fracao = min(1.0, (localizacao + tamanho) / len(texto))
                    ao_progredir(indice, fracao)

                motor.connect("started-word", registrar_palavra)

            motor.save_to_file(texto, str(caminho_audio))
            motor.runAndWait()
        finally:
            motor.stop()

        if not caminho_audio.is_file() or caminho_audio.stat().st_size <= 44:
            raise RuntimeError(
                f"O mecanismo de voz não gerou o arquivo da parte {indice}."
            )
        if ao_progredir:
            ao_progredir(indice, 1.0)
        yield caminho_audio