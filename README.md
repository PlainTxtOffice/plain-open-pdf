<!-- last_updated: 2026-12-26 -->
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
  <a href="https://github.com/PlainTxtOffice/plain-open-pdf/releases/latest"><img src="https://img.shields.io/github/v/release/PlainTxtOffice/plain-open-pdf?label=release&amp;color=0078D4" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-750014" alt="License: MIT"></a>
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

PlainOpenPDF is a completely open source reader and editor for PDF files.
It was designed for efficiency while still having essential tools for editing.
Pages render as you reach them instead of waiting for the whole
file. It allows you to view and edit your PDF files quickly and intuitively.

The program is open source, including the document and text recognition engines.
Both the [PDF engine](platform/windows/plain_open_pdf_engine) and the
[OCR engine](platform/windows/plain_ocr_engine) are written in Rust.

## Features

### Reading and Navigation

- Open several PDFs in one window and drag their tabs to reorder them
- Read in continuous scrolling or single-page view, and navigate with page
  jumps, thumbnails, bookmarks, and links inside the PDF
- On Windows, drop a PDF onto the window and reopen it at the page and zoom
  you last used
- Zoom to actual size, fit width, fit page, or with `Ctrl` + mouse wheel
- Search the whole document as you type
- On Windows, select text across pages and copy it in reading order
- On Windows, arrange Bookmarks, Thumbnails, Extracted Text, and Notes on
  either side or below the PDF and keep your layout between sessions
- On Windows, expand or collapse all bookmarks, adjust the spacing between
  thumbnails, and right-click a thumbnail to delete a page

### Editing and Saving

- Redact a page region or replace the text it covers
- Insert blank pages, reorder, rotate, or delete pages, and edit bookmarks
- Edit document metadata and keep plain-text notes stored inside the PDF
- On Windows, export notes to a text file or use the toolbar Save button to
  save changes in the active PDF
- Make scanned pages searchable with built-in text recognition (OCR) for
  English
- Rename PDF files directly in the app
- Remember passwords for encrypted PDFs using Windows protection

## App Screenshot

<!-- rumdl-disable MD033 -->
<p align="center">
  <a href="platform/windows/assets/screenshots/plain-open-pdf-main-window.png">
    <img src="platform/windows/assets/screenshots/plain-open-pdf-main-window.png" alt="PlainOpenPDF on Windows showing the Plain Text Office annual report between a bookmark list and page thumbnails" width="640">
  </a>
</p>
<!-- rumdl-enable MD033 -->

## Download

| Platform | Download | Notes |
| --- | --- | --- |
| Windows (installer) | [plain-open-pdf-setup.exe](https://github.com/PlainTxtOffice/plain-open-pdf/releases/latest/download/plain-open-pdf-setup.exe) | Signed by Plain Text Office LLC for Windows x64. |
| Windows (Microsoft Store) | [Microsoft Store](https://apps.microsoft.com/detail/9N1PDPPM3CXL) | A one-time purchase to support PlainTxtOffice's open source publishing. Provides automatic updates. |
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
[feedback form](https://plaintxtoffice.com/feedback/), or in
[GitHub Issues](https://github.com/PlainTxtOffice/plain-open-pdf/issues). On
Windows, choose `Help > Send Feedback...` in the app.

## License

The [MIT License](LICENSE) covers PlainOpenPDF's original code, including our
PDF and OCR engines. It also covers the
[OCR model we trained](platform/windows/plain_ocr_engine/README.md#the-built-in-model).

[Windows licensing details](platform/windows/README.md#licensing)
