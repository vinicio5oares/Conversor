from __future__ import annotations

import posixpath
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote
from xml.etree import ElementTree

MAX_EPUB_SECTION_BYTES = 32 * 1024 * 1024


class EPUBError(ValueError):
    """Raised when an EPUB archive does not contain a readable book spine."""


class _TextExtractor(HTMLParser):
    _BLOCK_TAGS = {
        "article",
        "blockquote",
        "br",
        "div",
        "h1",
        "h2",
        "h3",
        "h4",
        "li",
        "p",
        "section",
        "tr",
    }
    _IGNORED_TAGS = {"head", "script", "style", "svg"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._ignored_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._ignored_depth:
            if tag in self._IGNORED_TAGS:
                self._ignored_depth += 1
        elif tag in self._IGNORED_TAGS:
            self._ignored_depth = 1
        elif tag in self._BLOCK_TAGS:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if self._ignored_depth:
            if tag in self._IGNORED_TAGS:
                self._ignored_depth -= 1
        elif tag in self._BLOCK_TAGS:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._ignored_depth and data.strip():
            self._parts.append(data.strip())

    def text(self) -> str:
        return " ".join(" ".join(self._parts).split())


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _spine_paths(archive: zipfile.ZipFile) -> list[str]:
    try:
        container = ElementTree.fromstring(archive.read("META-INF/container.xml"))
        rootfile = next(
            element
            for element in container.iter()
            if _local_name(element.tag) == "rootfile"
        )
        package_path = rootfile.attrib["full-path"]
        package = ElementTree.fromstring(archive.read(package_path))
    except (ElementTree.ParseError, KeyError, StopIteration, zipfile.BadZipFile) as exc:
        raise EPUBError("O arquivo não contém uma estrutura EPUB válida.") from exc

    manifest = {
        item.attrib["id"]: item.attrib["href"]
        for item in package.iter()
        if _local_name(item.tag) == "item"
        and "id" in item.attrib
        and "href" in item.attrib
    }
    package_directory = posixpath.dirname(package_path)
    paths: list[str] = []

    for itemref in package.iter():
        if _local_name(itemref.tag) != "itemref":
            continue
        item_id = itemref.attrib.get("idref")
        href = manifest.get(item_id or "")
        if href:
            paths.append(
                posixpath.normpath(
                    posixpath.join(
                        package_directory,
                        unquote(href.split("#", 1)[0].split("?", 1)[0]),
                    )
                )
            )

    if not paths:
        raise EPUBError("O EPUB não possui capítulos na ordem de leitura.")
    return paths


def contar_secoes_epub(caminho_epub: str | Path) -> int:
    try:
        with zipfile.ZipFile(caminho_epub) as archive:
            return len(_spine_paths(archive))
    except (OSError, zipfile.BadZipFile) as exc:
        raise EPUBError("Não foi possível abrir o arquivo EPUB.") from exc


def iterar_textos_epub(caminho_epub: str | Path):
    try:
        with zipfile.ZipFile(caminho_epub) as archive:
            paths = _spine_paths(archive)
            for path in paths:
                try:
                    info = archive.getinfo(path)
                    if info.file_size > MAX_EPUB_SECTION_BYTES:
                        raise EPUBError(
                            f"A seção EPUB excede o limite de "
                            f"{MAX_EPUB_SECTION_BYTES // 1024**2} MB."
                        )
                    content = archive.read(path).decode("utf-8-sig")
                except (KeyError, UnicodeDecodeError) as exc:
                    raise EPUBError(f"Não foi possível ler o capítulo EPUB: {path}") from exc

                parser = _TextExtractor()
                parser.feed(content)
                parser.close()
                yield parser.text()
    except (OSError, zipfile.BadZipFile) as exc:
        raise EPUBError("Não foi possível abrir o arquivo EPUB.") from exc
