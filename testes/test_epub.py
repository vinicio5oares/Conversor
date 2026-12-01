import tempfile
import unittest
import zipfile
from pathlib import Path

from src.conversor.epub import EPUBError, contar_secoes_epub, iterar_textos_epub


def criar_epub(caminho: Path, capitulos: list[str]) -> None:
    with zipfile.ZipFile(caminho, "w") as arquivo:
        arquivo.writestr(
            "mimetype",
            "application/epub+zip",
            compress_type=zipfile.ZIP_STORED,
        )
        arquivo.writestr(
            "META-INF/container.xml",
            '<?xml version="1.0"?>'
            '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="OEBPS/content.opf" '
            'media-type="application/oebps-package+xml"/></rootfiles></container>',
        )

        manifest_items = "".join(
            f'<item id="chapter-{index}" href="chapter-{index}.xhtml" '
            'media-type="application/xhtml+xml"/>'
            for index in range(len(capitulos))
        )
        spine_items = "".join(
            f'<itemref idref="chapter-{index}"/>'
            for index in range(len(capitulos))
        )
        arquivo.writestr(
            "OEBPS/content.opf",
            '<?xml version="1.0"?>'
            '<package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
            f"<manifest>{manifest_items}</manifest><spine>{spine_items}</spine></package>",
        )

        for index, texto in enumerate(capitulos):
            arquivo.writestr(
                f"OEBPS/chapter-{index}.xhtml",
                "<html><head><title>Não narrar</title><meta charset=\"utf-8\"/>"
                "</head><body><h1>Capítulo</h1>"
                f"<p>{texto}</p><script>não narrar script</script>"
                "<style>não narrar estilo</style></body></html>",
            )


class EpubReaderTests(unittest.TestCase):
    def test_reads_spine_order_and_ignores_non_book_content(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "livro.epub"
            criar_epub(path, ["Primeiro capítulo.", "Segundo capítulo."])

            self.assertEqual(contar_secoes_epub(path), 2)
            self.assertEqual(
                list(iterar_textos_epub(path)),
                ["Capítulo Primeiro capítulo.", "Capítulo Segundo capítulo."],
            )

    def test_rejects_non_epub_zip(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "inválido.epub"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("not-an-epub.txt", "conteúdo")

            with self.assertRaises(EPUBError):
                contar_secoes_epub(path)


if __name__ == "__main__":
    unittest.main()
