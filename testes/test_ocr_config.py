import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.conversor.ocr import _find_tesseract_path


class OCRConfigurationTests(unittest.TestCase):
    def test_discovers_user_local_tesseract_installation(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            executable = (
                Path(temporary_directory)
                / "Programs"
                / "Tesseract-OCR"
                / "tesseract.exe"
            )
            executable.parent.mkdir(parents=True)
            executable.touch()

            with (
                patch.dict(os.environ, {"LOCALAPPDATA": temporary_directory}, clear=True),
                patch("src.conversor.ocr.shutil.which", return_value=None),
            ):
                self.assertEqual(_find_tesseract_path(), str(executable))

    def test_prefers_explicit_tesseract_command(self) -> None:
        configured_path = r"D:\Tools\Tesseract\tesseract.exe"

        with (
            patch.dict(os.environ, {"TESSERACT_CMD": configured_path}, clear=True),
            patch("src.conversor.ocr.shutil.which", return_value=None),
        ):
            self.assertEqual(_find_tesseract_path(), configured_path)


if __name__ == "__main__":
    unittest.main()
