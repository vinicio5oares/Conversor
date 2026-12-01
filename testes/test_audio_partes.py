import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from src.conversor.audio import texto_para_audio_em_partes


class FakeEngine:
    def __init__(self) -> None:
        self.pending_path: Path | None = None
        self.stopped = False
        self.word_callback = None

    def connect(self, event: str, callback) -> str:
        self.word_callback = callback
        return "word-callback"

    def save_to_file(self, text: str, path: str) -> None:
        self.pending_path = Path(path)

    def runAndWait(self) -> None:
        if self.pending_path is None:
            raise AssertionError("Nenhum arquivo de áudio foi enfileirado.")
        with wave.open(str(self.pending_path), "wb") as arquivo:
            arquivo.setnchannels(1)
            arquivo.setsampwidth(2)
            arquivo.setframerate(8000)
            arquivo.writeframes(b"\x00\x00" * 100)
        if self.word_callback:
            self.word_callback("voice", 0, 5)
        self.pending_path = None

    def stop(self) -> None:
        self.stopped = True


class AudioPartsTests(unittest.TestCase):
    def test_generates_separate_playable_wav_files(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            engines = []

            def create_engine():
                engine = FakeEngine()
                engines.append(engine)
                return engine

            progress = []
            with patch("src.conversor.audio.pyttsx3.Engine", side_effect=create_engine):
                files = list(
                    texto_para_audio_em_partes(
                        ["primeira parte", "segunda parte"],
                        Path(temporary_directory),
                        ao_progredir=lambda part, fraction: progress.append(
                            (part, fraction)
                        ),
                    )
                )

            self.assertEqual(
                [path.name for path in files],
                ["parte-0001.wav", "parte-0002.wav"],
            )
            self.assertEqual(len(engines), 2)
            self.assertTrue(all(engine.stopped for engine in engines))
            self.assertIn((1, 1.0), progress)
            self.assertIn((2, 1.0), progress)
            with wave.open(str(files[0]), "rb") as arquivo:
                self.assertEqual(arquivo.getnframes(), 100)


if __name__ == "__main__":
    unittest.main()
