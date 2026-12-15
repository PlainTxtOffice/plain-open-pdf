---
last_updated: 2026-12-09
version: 0.1.0
description: Measurements of the project's own engines in the tablet apps.
---

# Engine Proof

Phase 1 of the tablet plan asks whether the project's own PDF and OCR engines
are good enough on tablets to build the reader on. This file records what was
measured. Add a dated section for each new run; do not overwrite earlier ones.

## 2026-12-09: Simulator and Emulator

Not real tablets. The owner chose to run on simulators for now, so these
numbers show that the engines work on both systems and how they compare, not
how fast a tablet is.

| | iPad | Android tablet |
| --- | --- | --- |
| Where it ran | iPad Pro 13-inch (M5) Simulator, iOS 27.2, on a MacBook with an Apple M3 Pro | `medium_tablet` emulator (Pixel Tablet, Android 15, x86-64) on the Windows PC |
| Test | `PDFSetTests` | `PdfSetTest` |
| Build | Debug app, release core | Debug app, release core |

The set is the eleven PDFs in `platform/windows/engine_lab/corpus/`, 0.4 MB
to 233 MB, 8 to 756 pages. For each file the test opens it, then draws and
reads (OCR) the first, middle, and last page: 33 pages. Pages are drawn at 2
pixels a point, about 1200 by 1600 pixels.

### Results

| Measure | iPad Simulator | Android emulator |
| --- | --- | --- |
| Files opened | 11 of 11 | 11 of 11 |
| Pages drawn | 33 of 33 | 33 of 33 |
| Draw one page | 1 to 215 ms, about 25 ms on average | 14 to 325 ms, about 55 ms on average |
| Read one page (OCR) | 76 to 565 ms, about 230 ms on average | 218 to 1,927 ms, about 770 ms on average |
| Open the 233 MB file | about 50 to 70 ms | 139 to 929 ms |
| Open the 22 MB, 756-page file | about 18 ms | 49 to 78 ms |
| Memory with the 233 MB file open | 277 MB footprint | 241 to 249 MB native heap |
| Memory with a 1 MB file open | 44 MB footprint | 10 to 18 MB native heap |

- The first page of every file is the same on both systems, pixel for pixel,
  for the five files compared (`archaeology`, `nature_s41586`, `ems212593`,
  `pdf32000_2008`, `world_models`).
- The emulator's times change from run to run; one run gave OCR times up to
  5.3 s while page images were also being written. The ranges above are from
  the run without that.
- The Android release APK with the core for `arm64-v8a` and `x86_64` is
  7.2 MB. Each core library is 2.3 to 2.5 MB, of which the fallback font is
  0.8 MB and the OCR model 0.5 MB.

### Findings

- **Memory follows the file size.** The engine holds the whole file, so the
  233 MB file costs about 250 MB while open. The apps no longer add a second
  copy: the core reads the file itself. A file near a tablet's memory limit
  will still fail to open; the reader needs a clear message for that, and a
  size check before opening.
- **The apps must not pass a PDF as bytes.** A 233 MB Java array does not fit
  the Java heap, which is why the Android app hands the core a file
  descriptor.
- **A fallback font is needed on iPad.** Without one, text in fonts that are
  not embedded is not drawn: OCR found 5 characters on a page where it finds
  3,938 with the font. DejaVu Sans is now built into the core for both apps.
- **Not measured:** a real iPad or Android tablet, a page with JPEG 2000
  images, mesh shadings, or soft masks (the set has none that failed to
  draw), a scanned document made only of page images, zooming, and saving.
  A second open document was not measured either.
