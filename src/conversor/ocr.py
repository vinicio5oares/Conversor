# Importaçoes
import os
from pathlib import Path
import shutil

import pytesseract
from PIL import Image


def _find_tesseract_path() -> str:
    configured_path = os.environ.get("TESSERACT_CMD")
    if configured_path:
        return configured_path

    path_executable = shutil.which("tesseract")
    if path_executable:
        return path_executable

    local_app_data_value = os.environ.get("LOCALAPPDATA")
    local_app_data = (
        Path(local_app_data_value)
        if local_app_data_value
        else Path.home() / "AppData" / "Local"
    )
    default_path = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    candidates = (
        local_app_data / "Programs" / "Tesseract-OCR" / "tesseract.exe",
        default_path,
    )
    return str(next((path for path in candidates if path.is_file()), default_path))


TESSERACT_PATH = _find_tesseract_path()
pytesseract.pytesseract.tesseract_cmd = str(TESSERACT_PATH)


# Funcao para verificar o tesseract 
def verificar_tesseract():
    return str(pytesseract.get_tesseract_version())
# Funcao para ver a lista de idiomas instalados 

def listar_idiomas():
    return pytesseract.get_languages(config="")

# Funcao para fazer a ocr 
def fazer_ocr(imagem: Image.Image, idioma="por"):
    return pytesseract.image_to_string(
        imagem,
        lang=idioma,
    )