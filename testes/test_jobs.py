import tempfile
import unittest
import wave
import zipfile
from pathlib import Path
from unittest.mock import patch

import pymupdf
from pytesseract.pytesseract import TesseractNotFoundError

from src.conversor.jobs import ConversionManager, _extrair_ocr_pagina


def fake_audio_parts(parts, output_directory, ao_progredir=None):
    output_directory.mkdir(parents=True, exist_ok=True)
    for index, _ in enumerate(parts, start=1):
        path = output_directory / f"parte-{index:04d}.wav"
        with wave.open(str(path), "wb") as audio_file:
            audio_file.setnchannels(1)
            audio_file.setsampwidth(2)
            audio_file.setframerate(8000)
            audio_file.writeframes(b"\x00\x00" * 100)
        if ao_progredir:
            ao_progredir(index, 0.5)
        yield path


class ConversionJobTests(unittest.TestCase):
    def test_scanned_pdf_error_identifies_missing_tesseract_and_page(self) -> None:
        document = pymupdf.open()
        page = document.new_page()

        with patch(
            "src.conversor.jobs.fazer_ocr",
            side_effect=TesseractNotFoundError(),
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                r"página 3.*Tesseract.*TESSERACT_CMD",
            ):
                _extrair_ocr_pagina(page, 3)
        document.close()

    def test_converts_a_pdf_with_more_than_one_thousand_pages_in_parts(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            manager = ConversionManager(root / "saida")
            job_id = "a" * 32
            source = manager.caminho_upload(job_id, ".pdf")

            document = pymupdf.open()
            for page_number in range(1001):
                page = document.new_page()
                page.insert_text(
                    (72, 72),
                    f"Conteúdo de teste da página {page_number + 1}. "
                    "Uma frase para verificar a extração de texto.",
                )
            document.save(source)
            document.close()

            progress_values = []
            update = manager._atualizar

            def record_progress(current_job_id, **fields):
                if "progress" in fields:
                    progress_values.append(fields["progress"])
                update(current_job_id, **fields)

            with (
                patch.object(manager, "_atualizar", side_effect=record_progress),
                patch(
                    "src.conversor.jobs.texto_para_audio_em_partes",
                    side_effect=fake_audio_parts,
                ),
            ):
                worker = manager.iniciar(job_id, "livro-grande.pdf", source)
                worker.join(timeout=60)

            self.assertFalse(worker.is_alive(), "A conversão excedeu o tempo do teste.")
            state = manager.obter_estado(job_id)
            self.assertIsNotNone(state)
            self.assertEqual(state["status"], "done")
            self.assertEqual(state["units_total"], 1001)
            self.assertEqual(state["units_done"], 1001)
            self.assertGreater(state["parts_total"], 1)
            self.assertTrue(progress_values)
            self.assertTrue(
                all(
                    previous <= current
                    for previous, current in zip(progress_values, progress_values[1:])
                )
            )

            archive_path = manager.caminho_download(job_id)
            self.assertIsNotNone(archive_path)
            with zipfile.ZipFile(archive_path) as archive:
                self.assertEqual(
                    len([name for name in archive.namelist() if name.endswith(".wav")]),
                    state["parts_total"],
                )


if __name__ == "__main__":
    unittest.main()
