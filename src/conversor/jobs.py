from __future__ import annotations

import logging
import re
import shutil
import threading
import zipfile
from pathlib import Path
from typing import Any

import pymupdf
from PIL import Image
from pytesseract.pytesseract import TesseractError, TesseractNotFoundError

from src.conversor.audio import texto_para_audio_em_partes
from src.conversor.epub import contar_secoes_epub, iterar_textos_epub
from src.conversor.ocr import fazer_ocr

LOGGER = logging.getLogger(__name__)
TEXT_CHUNK_SIZE = 1000
EXTRACTION_PROGRESS = 35
SYNTHESIS_PROGRESS = 60
_AUDIO_ENGINE_LOCK = threading.Lock()


def _iterar_partes_texto(caminho_texto: Path):
    buffer = ""
    with caminho_texto.open("r", encoding="utf-8") as arquivo:
        while True:
            bloco = arquivo.read(8192)
            if not bloco:
                break
            buffer += bloco

            while len(buffer) > TEXT_CHUNK_SIZE:
                limite = buffer.rfind(" ", 0, TEXT_CHUNK_SIZE + 1)
                if limite <= 0:
                    limite = TEXT_CHUNK_SIZE
                parte = buffer[:limite].strip()
                buffer = buffer[limite:].lstrip()
                if parte:
                    yield parte

    parte_final = buffer.strip()
    if parte_final:
        yield parte_final


def _extrair_ocr_pagina(pagina: pymupdf.Page, numero_pagina: int) -> str:
    pixmap = pagina.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
    imagem = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
    try:
        return fazer_ocr(imagem).strip()
    except TesseractNotFoundError as exc:
        raise RuntimeError(
            f"A página {numero_pagina} precisa de OCR, mas o executável Tesseract "
            "não foi encontrado. Instale o Tesseract OCR ou configure a variável "
            "TESSERACT_CMD com o caminho de tesseract.exe."
        ) from exc
    except TesseractError as exc:
        raise RuntimeError(
            f"O OCR da página {numero_pagina} falhou. Verifique se os dados do "
            f"idioma português ('por') estão instalados. Detalhes: {exc}"
        ) from exc


def _nome_seguro(nome_arquivo: str) -> str:
    nome = re.sub(r"[^a-zA-Z0-9._-]+", "-", Path(nome_arquivo).stem).strip(".-")
    return nome or "audiolivro"


class ConversionManager:
    def __init__(self, saida: str | Path) -> None:
        self.saida = Path(saida)
        self.diretorio_trabalho = self.saida / ".conversor_jobs"
        self.diretorio_audiolivros = self.saida / "audiolivros"
        self._jobs: dict[str, dict[str, Any]] = {}
        self._lock = threading.RLock()
        self.diretorio_trabalho.mkdir(parents=True, exist_ok=True)
        self.diretorio_audiolivros.mkdir(parents=True, exist_ok=True)

    def caminho_upload(self, job_id: str, extensao: str) -> Path:
        pasta = self.diretorio_trabalho / job_id
        pasta.mkdir(parents=True, exist_ok=True)
        return pasta / f"origem{extensao}"

    def limpar_trabalho(self, job_id: str) -> None:
        pasta = self.diretorio_trabalho / job_id
        if pasta.exists():
            shutil.rmtree(pasta)

    def iniciar(
        self,
        job_id: str,
        nome_arquivo: str,
        caminho_upload: Path,
    ) -> threading.Thread:
        estado: dict[str, Any] = {
            "id": job_id,
            "filename": nome_arquivo,
            "status": "queued",
            "phase": "Aguardando conversão",
            "progress": 0,
            "units_done": 0,
            "units_total": 0,
            "unit_label": "unidades",
            "parts_done": 0,
            "parts_total": 0,
            "error": None,
        }
        with self._lock:
            self._jobs[job_id] = estado

        worker = threading.Thread(
            target=self._processar,
            args=(job_id, nome_arquivo, caminho_upload),
            name=f"conversao-{job_id}",
            daemon=True,
        )
        worker.start()
        return worker

    def obter_estado(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            estado = self._jobs.get(job_id)
            if estado is None:
                return None
            resultado = dict(estado)

        if resultado["status"] == "done":
            resultado["download_url"] = f"/api/jobs/{job_id}/download"
        return resultado

    def caminho_parte_audio(self, job_id: str, indice: int) -> Path | None:
        with self._lock:
            estado = self._jobs.get(job_id)
            if (
                estado is None
                or estado["status"] != "done"
                or indice < 1
                or indice > estado["parts_total"]
            ):
                return None
        return (
            self.diretorio_audiolivros
            / job_id
            / "partes"
            / f"parte-{indice:04d}.wav"
        )

    def caminho_download(self, job_id: str) -> Path | None:
        with self._lock:
            estado = self._jobs.get(job_id)
            if estado is None or estado["status"] != "done":
                return None
            archive_name = estado["archive_name"]
        return self.diretorio_audiolivros / job_id / archive_name

    def _atualizar(self, job_id: str, **campos: Any) -> None:
        with self._lock:
            self._jobs[job_id].update(campos)

    def _extrair_pdf(self, job_id: str, origem: Path, destino: Path) -> bool:
        tem_texto = False
        with pymupdf.open(origem) as documento:
            if documento.needs_pass:
                raise ValueError("O PDF está protegido por senha.")
            total = documento.page_count
            if total == 0:
                raise ValueError("O PDF não contém páginas.")

            self._atualizar(
                job_id,
                units_total=total,
                unit_label="páginas",
                phase="Extraindo texto do PDF",
            )
            with destino.open("w", encoding="utf-8", newline="\n") as arquivo:
                for indice, pagina in enumerate(documento, start=1):
                    texto = pagina.get_text("text").strip()
                    if not texto and pagina.get_images(full=True):
                        texto = _extrair_ocr_pagina(pagina, indice)
                    if texto:
                        arquivo.write(texto)
                        arquivo.write("\n\n")
                        tem_texto = True
                    self._atualizar(
                        job_id,
                        units_done=indice,
                        progress=int(indice / total * EXTRACTION_PROGRESS),
                        phase=f"Extraindo página {indice} de {total}",
                    )
        return tem_texto

    def _extrair_epub(self, job_id: str, origem: Path, destino: Path) -> bool:
        total = contar_secoes_epub(origem)
        self._atualizar(
            job_id,
            units_total=total,
            unit_label="seções",
            phase="Extraindo capítulos do EPUB",
        )

        tem_texto = False
        with destino.open("w", encoding="utf-8", newline="\n") as arquivo:
            for indice, texto in enumerate(iterar_textos_epub(origem), start=1):
                texto = texto.strip()
                if texto:
                    arquivo.write(texto)
                    arquivo.write("\n\n")
                    tem_texto = True
                self._atualizar(
                    job_id,
                    units_done=indice,
                    progress=int(indice / total * EXTRACTION_PROGRESS),
                    phase=f"Extraindo seção {indice} de {total}",
                )
        return tem_texto

    def _processar(self, job_id: str, nome_arquivo: str, origem: Path) -> None:
        pasta_trabalho = self.diretorio_trabalho / job_id
        pasta_saida = self.diretorio_audiolivros / job_id
        caminho_texto = pasta_trabalho / "livro.txt"
        partes_dir = pasta_saida / "partes"

        try:
            pasta_saida.mkdir(parents=True, exist_ok=True)
            self._atualizar(job_id, status="extracting", progress=0)

            if origem.suffix.lower() == ".pdf":
                tem_texto = self._extrair_pdf(job_id, origem, caminho_texto)
            elif origem.suffix.lower() == ".epub":
                tem_texto = self._extrair_epub(job_id, origem, caminho_texto)
            else:
                raise ValueError("Formato não suportado. Envie um PDF ou EPUB.")

            if not tem_texto:
                raise ValueError(
                    "Não foi possível extrair texto. O documento pode estar vazio "
                    "ou ser um escaneamento sem texto reconhecível."
                )

            total_partes = sum(1 for _ in _iterar_partes_texto(caminho_texto))
            if total_partes == 0:
                raise ValueError("O documento não contém texto para converter.")

            self._atualizar(
                job_id,
                status="synthesizing",
                phase="Aguardando mecanismo de voz",
                parts_done=0,
                parts_total=total_partes,
            )
            partes_dir.mkdir(parents=True, exist_ok=True)
            caminhos_audio: list[Path] = []

            def registrar_progresso_audio(indice: int, fracao: float) -> None:
                progresso = EXTRACTION_PROGRESS + (
                    ((indice - 1 + fracao) / total_partes) * SYNTHESIS_PROGRESS
                )
                self._atualizar(
                    job_id,
                    parts_done=indice - 1,
                    progress=min(progresso, 95),
                    phase=f"Gerando áudio: parte {indice} de {total_partes}",
                )

            with _AUDIO_ENGINE_LOCK:
                self._atualizar(job_id, phase="Gerando áudio")
                for indice, caminho_audio in enumerate(
                    texto_para_audio_em_partes(
                        _iterar_partes_texto(caminho_texto),
                        partes_dir,
                        ao_progredir=registrar_progresso_audio,
                    ),
                    start=1,
                ):
                    caminhos_audio.append(caminho_audio)
                    progresso = EXTRACTION_PROGRESS + (
                        indice / total_partes * SYNTHESIS_PROGRESS
                    )
                    self._atualizar(
                        job_id,
                        parts_done=indice,
                        progress=min(progresso, 95),
                        phase=f"Gerando áudio: parte {indice} de {total_partes}",
                    )

            if len(caminhos_audio) != total_partes:
                raise RuntimeError(
                    "A geração do áudio terminou com uma quantidade inesperada de partes."
                )

            self._atualizar(
                job_id,
                status="packaging",
                phase="Preparando arquivo para download",
                progress=97,
            )
            archive_name = f"{_nome_seguro(nome_arquivo)}-audio.zip"
            archive_path = pasta_saida / archive_name
            with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_STORED) as archive:
                for caminho_audio in caminhos_audio:
                    archive.write(caminho_audio, arcname=caminho_audio.name)

            self._atualizar(
                job_id,
                status="done",
                phase="Conversão concluída",
                progress=100,
                archive_name=archive_name,
            )
        except Exception as exc:
            LOGGER.exception("Falha na conversão do job %s", job_id)
            self._atualizar(
                job_id,
                status="failed",
                phase="Falha na conversão",
                error=str(exc) or exc.__class__.__name__,
            )
            if pasta_saida.exists():
                try:
                    shutil.rmtree(pasta_saida)
                except OSError:
                    LOGGER.exception("Não foi possível remover a saída parcial do job %s", job_id)
        finally:
            try:
                self.limpar_trabalho(job_id)
            except OSError:
                LOGGER.exception("Não foi possível limpar os arquivos temporários do job %s", job_id)
