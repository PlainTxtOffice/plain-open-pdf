# Microsoft Store Images

The screenshots uploaded to the app's Microsoft Store listing in Partner
Center (Store listing > Screenshots > Desktop), in listing order. They stay
on this computer and Git ignores them; remake them with the steps below.

| File | Headline | What the capture shows |
| --- | --- | --- |
| `screenshot-1-reading.png` | Read PDFs without the wait | Reading view with bookmarks and thumbnails |
| `screenshot-2-tabs.png` | Several PDFs, one window | Three documents open in tabs |
| `screenshot-3-redact.png` | Redact and replace text | Edit PDF mode with removed and selected text |
| `screenshot-4-pages.png` | Put pages in order | Thumbnails pane with a rotated page |
| `screenshot-5-notes.png` | Notes that travel with the file | Notes pane under the page |
| `screenshot-6-dark.png` | Light or dark | Reading view in the dark theme |

Each image is 3840x2160: a real capture of the app's window (2560x1600 in the
frame) under a headline, on the icon's red gradient.

## How They Are Made

1. `scripts/msix/make_store_images.ps1` runs agent-workflow's shared
   `store_capture.py` with this app's scenes in `scripts/msix/store_scenes.py`.
   It opens the real main window with sample PDFs built from
   `scripts/msix/store_samples/` and saves one 3072x1920 capture per scene to
   `captures/`. The captures are not committed; the script remakes them in
   about a minute.
1. The frames live in the Figma file "PlainTxtOffice Microsoft Store
   screenshots" (`https://www.figma.com/design/cXykbNWjplL1itPk1Ur3EN`), page
   PlainOpenPDF. Each frame holds a `capture/<scene>-<theme>` rectangle;
   replace its image fill with the new capture.
1. Export each `screenshot-N-...` frame as PNG at 1x into this folder under
   the file names above, then strip the metadata (`magick <file> -strip
   <file>`).

## Rules

- Every capture shows the actual Windows app driven through its own features,
  never a mock-up. The title bar in the frame is decoration drawn in Figma;
  everything below it is the capture.
- Sample documents are fictional and contain no personal information.
- A headline must describe what its capture shows and match the Store
  listing's feature list in `dev-docs/store_listings/microsoft_store.csv`.
- The search scene was skipped until 2026-12-25 because the search bar did
  not appear in a shown window; it now captures. Its frame is still parked in
  the Figma file as `pending-search-light` and is not in the listing.
