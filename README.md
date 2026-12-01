# Conversor

Aplicação local para converter livros PDF e EPUB em áudio, acompanhar o progresso e
reproduzir as partes geradas no navegador.

## Executar no Windows

Use Python 3.12 para criar o ambiente e instalar as dependências:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe server.py
```

Abra <http://127.0.0.1:8000>. O servidor aceita conexões somente da própria máquina;
mantenha-o ativo enquanto usa a interface. Encerre com `Ctrl+C`.

## Importação e conversão

Os botões **Converter PDF em áudio** e **Converter EPUB em áudio** selecionam o livro
e iniciam o envio ao servidor local. A barra acompanha o envio e depois a extração e a
geração do áudio. PDFs com texto são extraídos página a página; EPUBs são lidos na ordem
de capítulos. Páginas PDF escaneadas usam OCR e precisam do executável Tesseract e do
idioma português instalados. Para localizar o executável, defina `TESSERACT_CMD` ou
adicione `tesseract.exe` ao `PATH`; o aplicativo também detecta a instalação padrão
por usuário em `%LOCALAPPDATA%\Programs\Tesseract-OCR`.

Se uma página escaneada não puder ser processada, a conversão informa o número da
página e se o problema é o executável Tesseract ausente ou os dados do idioma `por`.
No PowerShell, configure o caminho antes de iniciar o servidor, se necessário:

```powershell
$env:TESSERACT_CMD = "C:\Program Files\Tesseract-OCR\tesseract.exe"
.\.venv\Scripts\python.exe server.py
```

O texto é sintetizado em partes WAV para limitar o uso de memória e permitir a
reprodução sequencial. O player oferece navegação entre partes; **Baixar partes (ZIP)**
salva o audiolivro completo. As saídas ficam em `saida/audiolivros/`. Livros com muitas
páginas podem levar bastante tempo e ocupar vários gigabytes, dependendo do texto e da
voz instalada; mantenha espaço livre em disco. O limite local de envio é 2 GiB por arquivo.

## Dependências e testes

As bibliotecas Python estão listadas em `requirements.txt`. O Tesseract é uma dependência
externa opcional, necessária para PDFs escaneados; PDFs com texto e EPUBs não precisam
dele.

Execute os testes automatizados com:

```powershell
.\.venv\Scripts\python.exe -m unittest testes.test_epub testes.test_audio_partes testes.test_jobs testes.test_ocr_config
```

O teste de conversão cria um PDF de 1.001 páginas e usa um gerador de áudio simulado
para verificar extração, progresso, divisão em partes e empacotamento sem depender da
duração da síntese de voz real.
