<!-- last_updated: 2026-12-22 -->
<!-- rumdl-disable MD033 MD041 -->
<p align="center">
  <img src="assets/icons/icon-github-readme.svg" alt="PlainOpenPDF logo: a white printer on a red tile, printing a page with a peeled corner" width="96">
</p>

<h1 align="center">PlainOpenPDF</h1>

<p align="center">
  An open source PDF viewer and editor, for people who want to read,
  search, and edit PDFs. It reads PDFs and recognizes text with its own
  MIT-licensed engines.
</p>

<p align="center">
  <a href="https://github.com/PlainTxtOffice/plain-open-pdf/releases/latest"><img src="https://img.shields.io/github/v/release/PlainTxtOffice/plain-open-pdf?label=release" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-informational" alt="License: MIT"></a>
  <a href="#download"><img src="https://img.shields.io/badge/platforms-Windows%20%7C%20iPad%20%7C%20Android-informational" alt="Platforms: Windows, iPad, Android tablets"></a>
</p>

<p align="center">
  <a href="#download">Download</a> ·
  <a href="docs/USER_MANUAL.md">User manual</a> ·
  <a href="https://plaintxtoffice.com/apps/plain-open-pdf/">Website</a>
</p>
<!-- rumdl-enable MD033 MD041 -->

---

## About

PlainOpenPDF is a reader for PDF files.
Open a document from your file manager or the command line and start reading
right away: pages render as you reach them instead of waiting for the whole
file. To edit, redact a region, replace a line of text,
reorder pages, and save the result back over the original.

The program is open source from the PDF engine up. It opens, searches,
renders, edits, and saves PDFs with its own PDF engine, and it recognizes the
text of scanned pages with its own OCR engine and a model trained for it on
generated pages. Both engines are written in Rust, are in this repository (the
[PDF engine](platform/windows/plain_open_pdf_engine) and the
[OCR engine](platform/windows/plain_ocr_engine)), and are under the MIT
License with the rest of the code. The program does not connect to the
internet.

## Features

- Open several PDFs at once in tabs you can drag to reorder; launching again
  forwards the file to the running window
- Read in continuous scrolling or single-page view, and navigate with page
  jumps, thumbnails, bookmarks, and links inside the PDF
- On Windows, drop a PDF onto the window and resume on your last page the next
  time you open it
- Zoom to actual size, fit width, fit page, or with `Ctrl` + mouse wheel
- Search the whole document as you type and copy selectable text
- On Windows, select text across pages and copy it in reading order
- On Windows, expand or collapse all bookmarks, adjust the spacing between
  thumbnails, and right-click a thumbnail to delete a page
- Redact a page region or replace the text it covers
- Insert blank pages, reorder, rotate, or delete pages, and edit bookmarks
- Edit document metadata and keep plain-text notes stored inside the PDF
- Make scanned pages searchable with built-in text recognition (OCR) for
  English, on one page or the whole document, with nothing to install
- Save in place, save a copy, rename the file, or print all or part of it
- Remember passwords for encrypted PDFs using Windows protection

## App Screenshot

<!-- rumdl-disable MD033 -->
<p align="center">
  <a href="platform/windows/assets/screenshots/plain-open-pdf-main-window.png">
    <img src="platform/windows/assets/screenshots/plain-open-pdf-main-window.png" alt="PlainOpenPDF main window on Windows, with bookmarks on the left, a sample report in the center, and page thumbnails on the right" width="640">
  </a>
</p>
<p align="center">The main window with bookmarks and thumbnails.</p>

<p align="center">
  <a href="platform/windows/assets/screenshots/plain-open-pdf-text-recognition.png">
    <img src="platform/windows/assets/screenshots/plain-open-pdf-text-recognition.png" alt="PlainOpenPDF on Windows showing a scanned page, with the text it recognized listed in the pane below the page" width="640">
  </a>
</p>
<p align="center">A scanned page, with the text recognized from it below.</p>
<!-- rumdl-enable MD033 -->

## Download

| Platform | Download | Notes |
| --- | --- | --- |
| Windows (installer) | [plain-open-pdf-setup.exe](https://github.com/PlainTxtOffice/plain-open-pdf/releases/latest/download/plain-open-pdf-setup.exe) | Signed by Plain Text Office LLC for Windows x64. |
| Windows (Microsoft Store) | [Microsoft Store](https://apps.microsoft.com/detail/9N1PDPPM3CXL) | A one-time purchase of the same program, updated by the Store. |
| iPad | [App Store](https://apps.apple.com/app/id6844919486) | PlainOpenPDF for iPad, a one-time purchase. A reader with search, notes saved inside the PDF, and text recognition; page editing and redaction are not on iPad yet. |
| Android tablets | [Google Play](https://play.google.com/store/apps/details?id=com.plaintxtoffice.plainopenpdf) | PlainOpenPDF for Android tablets, a one-time purchase. The same reader as on iPad; page editing and redaction are not on tablets yet. |

The
[latest release notes](https://github.com/PlainTxtOffice/plain-open-pdf/releases/latest)
include the installer’s SHA-256 hash. See how to
[verify your download](docs/USER_MANUAL.md#verify-a-windows-download).

## User Manual

See the [User Manual](docs/USER_MANUAL.md) for installation, setup, usage, and
troubleshooting.

## Feedback

Send bug reports and feature requests to
[feedback@plaintxtoffice.com](mailto:feedback@plaintxtoffice.com), through the
[contact page](https://plaintxtoffice.com/contact/), or in
[GitHub Issues](https://github.com/PlainTxtOffice/plain-open-pdf/issues). In the
app, `Help > Send Feedback...` drafts the email in your email app (to
<support@plaintxtoffice.com> in version 1.1.1 and earlier) with your app version
and Windows version filled in, or opens the contact page. If PlainOpenPDF
showed its crash dialog, include the log file it names.

## License

PlainOpenPDF's original code is licensed under the [MIT License](LICENSE).

PlainOpenPDF reads, renders, and edits PDFs with our own MIT-licensed PDF
engine, and no longer uses PyMuPDF or MuPDF on any platform. It
recognizes text with our own MIT-licensed OCR engine and a model we trained
ourselves; see the
[model notes](platform/windows/plain_ocr_engine/README.md#the-built-in-model).

Third-party dependencies, such as Qt and PySide6 in the Windows app, retain
their own licenses. This repository's MIT license does not replace those
terms; distributing a build requires compliance with the licenses of the
dependencies it includes.
