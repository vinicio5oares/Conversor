from __future__ import annotations

import json
import logging
import re
import shutil
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from src.conversor.jobs import ConversionManager

ROOT = Path(__file__).resolve().parent
MAX_UPLOAD_BYTES = 2 * 1024**3
UPLOAD_BLOCK_SIZE = 1024 * 1024
JOB_ID_PATTERN = re.compile(r"[0-9a-f]{32}\Z")
MANAGER = ConversionManager(ROOT / "saida")
LOGGER = logging.getLogger("conversor.server")


class RequestHandler(BaseHTTPRequestHandler):
    server_version = "ConversorLocal/1.0"

    def _send_json(self, status: int, payload: dict[str, object]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(
        self,
        path: Path,
        content_type: str,
        download_name: str | None = None,
        head_only: bool = False,
    ) -> None:
        try:
            file_size = path.stat().st_size
            start = 0
            end = file_size - 1
            status = 200
            range_header = self.headers.get("Range")
            if range_header:
                match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header, re.IGNORECASE)
                if not match:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{file_size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return

                range_start, range_end = match.groups()
                if range_start:
                    start = int(range_start)
                    end = int(range_end) if range_end else end
                elif range_end:
                    suffix_length = int(range_end)
                    start = max(file_size - suffix_length, 0)
                else:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{file_size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return

                end = min(end, file_size - 1)
                if start >= file_size or start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{file_size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status = 206

            with path.open("rb") as arquivo:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(end - start + 1))
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Cache-Control", "no-store")
                if status == 206:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
                self.send_header(
                    "Content-Security-Policy",
                    "default-src 'self'; connect-src 'self'; img-src 'self' data:; "
                    "media-src 'self'; style-src 'self'; script-src 'self'; "
                    "object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
                )
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Referrer-Policy", "no-referrer")
                if download_name:
                    self.send_header(
                        "Content-Disposition",
                        f'attachment; filename="{download_name}"',
                    )
                self.end_headers()
                if not head_only:
                    arquivo.seek(start)
                    restante = end - start + 1
                    while restante:
                        bloco = arquivo.read(min(UPLOAD_BLOCK_SIZE, restante))
                        if not bloco:
                            break
                        self.wfile.write(bloco)
                        restante -= len(bloco)
        except FileNotFoundError:
            self._send_json(404, {"error": "Arquivo não encontrado."})
        except (BrokenPipeError, ConnectionResetError):
            LOGGER.info("O cliente encerrou o download de %s", path.name)

    def do_GET(self) -> None:
        route = urlsplit(self.path).path
        assets = {
            "/": (ROOT / "index.html", "text/html; charset=utf-8"),
            "/index.html": (ROOT / "index.html", "text/html; charset=utf-8"),
            "/styles.css": (ROOT / "styles.css", "text/css; charset=utf-8"),
            "/app.js": (ROOT / "app.js", "text/javascript; charset=utf-8"),
        }
        asset = assets.get(route)
        if asset:
            self._send_file(*asset)
            return

        match = re.fullmatch(r"/api/jobs/([0-9a-f]{32})", route)
        if match:
            state = MANAGER.obter_estado(match.group(1))
            if state is None:
                self._send_json(404, {"error": "Conversão não encontrada."})
            else:
                self._send_json(200, state)
            return

        match = re.fullmatch(r"/api/jobs/([0-9a-f]{32})/parts/([0-9]+)", route)
        if match:
            path = MANAGER.caminho_parte_audio(match.group(1), int(match.group(2)))
            if path is None:
                self._send_json(404, {"error": "Parte de áudio não encontrada."})
            else:
                self._send_file(path, "audio/wav")
            return

        match = re.fullmatch(r"/api/jobs/([0-9a-f]{32})/download", route)
        if match:
            state = MANAGER.obter_estado(match.group(1))
            path = MANAGER.caminho_download(match.group(1))
            if state is None or path is None:
                self._send_json(404, {"error": "Arquivo de áudio ainda não está disponível."})
            else:
                self._send_file(
                    path,
                    "application/zip",
                    f"{re.sub(r'[^a-zA-Z0-9._-]+', '-', Path(state['filename']).stem)}-audio.zip",
                )
            return

        self._send_json(404, {"error": "Rota não encontrada."})

    def do_HEAD(self) -> None:
        route = urlsplit(self.path).path
        assets = {
            "/": (ROOT / "index.html", "text/html; charset=utf-8"),
            "/index.html": (ROOT / "index.html", "text/html; charset=utf-8"),
            "/styles.css": (ROOT / "styles.css", "text/css; charset=utf-8"),
            "/app.js": (ROOT / "app.js", "text/javascript; charset=utf-8"),
        }
        asset = assets.get(route)
        if asset:
            self._send_file(*asset, head_only=True)
            return

        match = re.fullmatch(r"/api/jobs/([0-9a-f]{32})/parts/([0-9]+)", route)
        if match:
            path = MANAGER.caminho_parte_audio(match.group(1), int(match.group(2)))
            if path:
                self._send_file(path, "audio/wav", head_only=True)
                return

        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self) -> None:
        if urlsplit(self.path).path != "/api/jobs":
            self._send_json(404, {"error": "Rota não encontrada."})
            return

        try:
            content_length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self._send_json(411, {"error": "O tamanho do arquivo não foi informado."})
            return

        if content_length <= 0:
            self._send_json(400, {"error": "O arquivo enviado está vazio."})
            return
        if content_length > MAX_UPLOAD_BYTES:
            self._send_json(
                413,
                {"error": f"O limite local de envio é {MAX_UPLOAD_BYTES // 1024**2} MB."},
            )
            return

        encoded_name = self.headers.get("X-File-Name", "")
        try:
            nome_arquivo = unquote(encoded_name, errors="strict")
        except UnicodeDecodeError:
            self._send_json(400, {"error": "O nome do arquivo é inválido."})
            return

        nome_arquivo = nome_arquivo.replace("\\", "/").rsplit("/", 1)[-1].strip()
        extensao = Path(nome_arquivo).suffix.lower()
        if extensao not in {".pdf", ".epub"}:
            self._send_json(415, {"error": "Selecione um arquivo PDF ou EPUB."})
            return
        if not nome_arquivo or len(nome_arquivo) > 240:
            self._send_json(400, {"error": "O nome do arquivo é inválido."})
            return

        job_id = uuid.uuid4().hex
        caminho_upload = MANAGER.caminho_upload(job_id, extensao)
        restante = content_length
        try:
            with caminho_upload.open("wb") as arquivo:
                while restante:
                    bloco = self.rfile.read(min(UPLOAD_BLOCK_SIZE, restante))
                    if not bloco:
                        raise ConnectionError("O envio do arquivo foi interrompido.")
                    arquivo.write(bloco)
                    restante -= len(bloco)
        except (ConnectionError, OSError):
            try:
                MANAGER.limpar_trabalho(job_id)
            except OSError:
                LOGGER.exception("Não foi possível limpar o envio incompleto %s", job_id)
            LOGGER.exception("O envio do arquivo %s foi interrompido", nome_arquivo)
            return

        MANAGER.iniciar(job_id, nome_arquivo, caminho_upload)
        self._send_json(202, {"id": job_id})


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    servidor = ThreadingHTTPServer(("127.0.0.1", 8000), RequestHandler)
    servidor.daemon_threads = True
    print("Biblioteca Encantada disponível em http://127.0.0.1:8000")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor encerrado.")
    finally:
        servidor.server_close()


if __name__ == "__main__":
    main()
