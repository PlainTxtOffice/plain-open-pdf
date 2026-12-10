# OCR Lab

The tools that train the line recognizer of the
[Plain OCR Engine](../plain_ocr_engine/README.md) and write its weights file.
Nothing here ships with the app; see
[OCR status](../plain_ocr_engine/OCR_STATUS.md) for where the work stands.

## Setup

Run from `platform/windows/ocr_lab/`. The lab has its own virtual environment,
separate from the app's, with PyTorch built for the NVIDIA graphics card:

```powershell
py -3.14 -m venv .venv
```

```powershell
.venv/Scripts/python.exe -m pip install -r requirements.txt --extra-index-url https://download.pytorch.org/whl/cu130
```

## Commands

Run each as `.venv/Scripts/python.exe -m pocr.NAME` from this folder. The
engine's Python module must be installed in this environment first: run
`./scripts/engine/build.ps1 -PythonExecutable ocr_lab/.venv/Scripts/python.exe`
from `platform/windows/`.

| Command | What it does |
| --- | --- |
| `pocr.fetch` | Downloads the fonts and books listed in `sources/` into the lab's data folder. A file already there is not fetched again. |
| `pocr.generate NAME` | Sets lines of text in every fetched font, renders them with the PDF engine, cuts each line with the OCR engine's line cutter, and writes training and validation lines named `NAME`. |
| `pocr.train MODEL --lines NAME` | Trains the recognizer on the lines named `NAME` and keeps the best network as `models/MODEL.pt` and, for the engine, `models/MODEL.pocr`. |
| `pocr.evaluate MODEL --lines NAME` | Has the Rust engine read the validation lines of `NAME` with `models/MODEL.pocr`, and reports the share of characters and lines wrong, the worst lines, and the time a line takes. This measures what ships. |
| `pocr.pages MODEL` | Sets whole pages in the held-out fonts, in one and two columns, has the engine read each page image, and compares with the PDF's own text: characters wrong in reading order, lines found, and how far word sides are off. |
| `pocr.scans MODEL --pages DIR --truth DIR` | Has the engine read real scanned page images in `DIR` and compares each with the text file of the same name: characters and words wrong, by group of pages, with Tesseract on the same pages when `--tesseract` names the program. It needs ImageMagick on the path, and it only measures: these pages are not training data. |
| `pocr.golden` | Writes the small random model and the line scores that the engine's golden test compares itself with, into `plain_ocr_engine/tests/golden/`. Run it after changing the network or the file format. |
| `pocr.timing_model PATH` | Writes a full-size model with random weights to `PATH`, for timing the engine with its `time_line` example. |

The lab's data folder is the one the `PLAIN_OPEN_OCR_LAB` environment variable
names, or `%LOCALAPPDATA%\plain-open-ocr-lab\` when it is not set. It grows to
several gigabytes, so point the variable at a drive with room. Nothing in it
is committed.

## Sources

`sources/fonts.json` lists every font file, from the
[Google Fonts repository](https://github.com/google/fonts), under the SIL Open
Font License or the Apache License. `sources/texts.json` lists the books, from
[Project Gutenberg](https://www.gutenberg.org), which are in the public domain
in the United States. About one font family in eight, and the last three
books, are kept out of training and used only to measure the result.

## Layout

| File | Purpose |
| --- | --- |
| `pocr/charset.py` | The characters the English model reads. |
| `pocr/model.py` | The network, as PyTorch trains it. |
| `pocr/export.py` | Writes a model file, and scores a line from stored weights as the engine does. |
| `pocr/pdf.py` | Writes small PDFs whose text is set in an embedded font. |
| `pocr/texts.py` | Picks the lines of text: runs of words from the books, and made-up numbers, dates, addresses, and codes. |
| `pocr/generate.py` | Makes the line images. |
| `pocr/train.py` | Trains the network and measures it. |
| `pocr/evaluate.py` | Measures a model file with the Rust engine. |
| `pocr/pages.py` | Measures the engine on whole pages. |
| `pocr/scans.py` | Measures the engine on real scanned pages with their text. |
| `pocr/fetch.py`, `pocr/paths.py` | Downloading, and where the lab keeps its data. |
| `pocr/golden.py`, `pocr/timing_model.py` | Files for the engine's golden test and for timing. |

Pages that imitate scans are not written yet.
