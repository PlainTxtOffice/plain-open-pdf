# Replacing Tesseract: what the OCR engine needs

This is the checklist for giving Plain Open PDF its own OCR, bundled with the
app, in place of the optional Tesseract support. The owner approved the plan on
2026-12-08. Update the status column as the work goes.

Status: **Done**, **Partial** (works, with the gap named), or **Missing**.

## Decisions

- A small neural network that this project trains reads each text line; code
  written by hand finds the lines. Only a weights file ships.
- English only in the first version.
- Tesseract support is removed from the Windows app once this works.
- The engine is its own crate, exposed to Python through the existing
  `plain_open_pdf_engine` module.
- The training code is published in `ocr_lab/`. Fonts, texts, checkpoints, and
  comparison runs stay on the training PC.
- A JBIG2 decoder is added to the PDF engine alongside, because scans stored
  that way render blank today.
- About 1.5 to 4 seconds a page is acceptable; accuracy comes first.

## Order of work

| Phase | Work | Done when | Status |
| --- | --- | --- | --- |
| 1 | Crate, model file reader, network, decoder | The network's scores match PyTorch's on a model with random weights, and the time for a line is measured | Done on 2026-12-08: scores agree within 0.001; a full-size model is 539 KB and reads a line 1,500 pixels wide in about 50 ms on one core of the training PC |
| 2 | Training lab: PDF writer with embedded fonts, page generator, training on clean pages, first weights | At most 1% of characters wrong on clean lines in fonts held out of training | Done on 2026-12-08: a first model, trained for 12 passes on 68,510 clean lines, gets 0.20% of characters wrong on 10,171 lines in held-out fonts and books when the engine runs it from its 526 KB file, at about 19 ms a line. The model is a trial and is not in the repository |
| 3 | Layout and the page interface | Clean 300 dpi pages meet the gate against the PDF's own text | Done on 2026-12-08: on 30 generated pages in held-out fonts, in one and two columns, the trial model gets 0.33% of characters wrong in reading order, at about 0.2 s a page; word sides are about 5 pixels off on average. Gap: widely spaced fonts still have some lines split in two (1,922 lines found where there are 1,877) |
| 4 | Python bindings, app adapter, page coordinates, cache, app tests | Search and selection work on rotated pages in the app | Done on 2026-12-08, with the trial model `english-0` built in: the app's OCR actions use the engine; words come back in the page's own space at every rotation, within 4 points of the PDF's own words in the tests; a scanned-style page becomes searchable; the cache loads only this engine's results. Not yet tried by hand in the running app. The Tesseract code is still in the tree, unused |
| 5 | Scan-like training pages, skew, rule removal, threads, real scans, comparison with Tesseract | The gates below are met, or the owner accepts the gap | Partial on 2026-12-08, with the model `english-1` built in, trained on 119,624 clean and scan-like lines. On 48 generated pages in held-out fonts it gets 0.46% of characters wrong on clean renders and 0.57% on scan-like copies (turned up to 3 degrees, blurred, faint, grainy), at 0.2 to 0.3 s a page. Tesseract 5.4 gets 2.91% on the same scan-like pages at 1.4 s a page, and 0.37% on 12 of the clean ones. Pages are straightened before lines are found. Real scans were first measured on 2026-12-09 with `python -m pocr.scans`: on the 322 pages of the Old Books Dataset at 300 dpi, `english-1` gets 8.31% of characters and 12.64% of words wrong at 0.25 s a page, against Tesseract 5.4's 1.43% and 4.61% at 1.09 s. The median page is 2.72%; 19 pages are over 50% wrong because only one to four lines were found on them, a fault of the line finder and not of the model. Fixed on 2026-12-10: blocks of ink many rows high and filled pieces too tall for letters are set aside as pictures with what lies in them, a line no longer grows with each mark it takes, and a line the network is unsure of (under 0.5) is dropped. The same 322 pages then give 3.32% of characters and 9.37% of words wrong at 0.23 s a page, with a median page of 1.64% and two pages over 50%, both full-page photographs read as text; the 48 generated pages give 0.33% clean and 0.39% scan-like. Gaps: the gate for clean scans is not met, and upside-down pages are not detected |
| 6 | Remove Tesseract, documentation, notices, CI, app version 1.3.0 | A signed build recognizes text | Partial on 2026-12-08: the Tesseract adapter, its tests, and the `ocr` extra are gone; the manual, README, Store listing source, and privacy page source describe the built-in engine; the crate README has the model notes; CI runs both crates' tests; the app is version 1.3.0. Signed builds with the engine were released on GitHub as 1.3.2 on 2026-12-09 and sent to the Microsoft Store the same day. JPEG 2000 page images, which many scans use, are drawn from 1.4.0 on, so those pages can be read too. Not recorded here: text recognition tried by hand in a signed build |
| J | JBIG2 decoder in the PDF engine | JBIG2 scans render and are recognized | Done on 2026-12-08: see the PDF engine's README |

## Gates for shipping

| Pages | Characters wrong | Words wrong | Other |
| --- | --- | --- | --- |
| Clean renders | At most 0.5% | | |
| Clean 300 dpi scans | At most 2%, and within twice Tesseract's | At most 6% | |
| Any page | | | About 3 seconds a page |

Pages with noise, low resolution, or skew are reported, not gated.

## What the first version will not do well

Noisy or low-resolution scans, text under about 8 points, tables and forms,
pages with several columns and margin notes, photographed pages, and anything
that is not English. Handwriting is out of scope.
