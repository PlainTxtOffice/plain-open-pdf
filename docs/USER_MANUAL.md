---
last_updated: 2026-12-26
version: 7.2.0
product_versions:
  windows: "1.6.0"
  linux: "1.4.1"
  mac_os: "1.4.0"
  ios: "1.0.0"
  android: "1.0.0"
---

# User Manual

## Overview

Plain Open PDF is a desktop PDF viewer and editor. It provides a window
for opening, viewing, searching, editing, printing, and saving PDF
files, and it also accepts an optional PDF path on launch.

On Windows, install PlainOpenPDF from GitHub or the Microsoft Store.
The [Linux](#linux-in-development) and [macOS](#macos) versions are in
development. Neither has a public download yet.

The menu paths in this manual are for Windows and Linux. The macOS section
describes the Mac menus and windows. The manual also explains differences
between platforms, such as where each app keeps settings and how it remembers
passwords. Details for Linux and macOS may change before release.
<!-- Verified from: README.md; platform/windows/pyproject.toml [project.scripts]; platform/windows/plain_open_pdf/main.py [main]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [MainWindow]; GitHub release v1.0.1 assets; platform/linux/pyproject.toml [project.version]; platform/mac_os/PlainOpenPDF.xcodeproj/project.xcproj [MARKETING_VERSION]; platform/linux/plain_open_pdf/gui/views/menus/; platform/mac_os/PlainOpenPDF/App/Commands.swift; platform/mac_os/README.md -->

## Installation and Setup

### Check the requirements

| Requirement | Verified Value | Notes |
| --- | --- | --- |
| Operating system | Windows x64 (64-bit) | Linux (in development) is built for Ubuntu 24.04 x86-64 and needs a graphical desktop; it is meant to run under X11 or XWayland. macOS needs macOS 27.0 or later on a Mac with Apple silicon, the oldest version it has been tested on. |
| Python | Included on Windows | You do not need to install Python separately. |
| OCR engine | Built in on Windows, macOS, and Linux | On Windows, from version 1.3.0, text recognition is part of the app, reads English, and needs nothing installed. On macOS and Linux (in development), text recognition is part of the app too, with the same engine; Linux no longer uses Tesseract. |
<!-- Verified from: platform/linux/README.md; platform/linux/plain_open_pdf/adapters/ocr/engine.py [create_engine_ocr_backend]; platform/linux/plain_open_pdf/main.py [_create_default_ocr_backend]; README.md; GitHub release v1.0.1 notes; platform/windows/scripts/nuitka/onefile.ps1; platform/windows/scripts/advanced_installer/README.md; platform/windows/plain_open_pdf/adapters/ocr/engine.py [create_engine_ocr_backend]; platform/windows/plain_open_pdf/main.py [_create_default_ocr_backend]; platform/windows/plain_ocr_engine/README.md; platform/windows/pyproject.toml -->

### Windows Setup

For Windows x64, use the signed installer from GitHub or get PlainOpenPDF
from the [Microsoft Store](https://apps.microsoft.com/detail/9N1PDPPM3CXL).
If you bought the app from the Store, use the Store for updates.

#### Install with the Windows Installer

1. Open the
   [latest GitHub release](https://github.com/PlainTxtOffice/plain-open-pdf/releases/latest).
   Under **Assets**, download `plain-open-pdf-setup.exe`.
1. [Verify the download](#verify-a-windows-download).
1. If you are updating, save your work and close PlainOpenPDF.
1. Run `plain-open-pdf-setup.exe` and follow the prompts. Setup needs
   administrator approval. All Windows accounts on the PC can then use the app.
1. Open **PlainOpenPDF** from the Start menu. The empty window says
   `Open a PDF to begin.` Choose `Help > About PlainOpenPDF` to check the
   version.

From version 1.4.2, upgrades use the current installation folder,
`C:\Program Files\Plain Text Office\PlainOpenPDF` by default. If an old
shortcut stops working, open the app from Start and pin it again.
<!-- Verified from: platform/windows/scripts/advanced_installer/build_installer.ps1; platform/windows/tests/test_installer_upgrade_location.py; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_build_document_view] -->

#### Verify a Windows Download

1. In File Explorer, right-click `plain-open-pdf-setup.exe` and choose
   **Properties > Digital Signatures**. Select **Plain Text Office LLC**
   and click **Details**. Check that Windows reports a valid signature.

1. To check the file against the release, open PowerShell in the folder
   where you saved it and run this command.

   ```powershell
   Get-FileHash -Algorithm SHA256 .\plain-open-pdf-setup.exe
   ```

1. Compare the `Hash` value with the SHA-256 in the GitHub release notes
   for that version. Letter case does not matter. If the signature is
   missing or invalid, or the hashes differ, do not run the file.
<!-- Verified from: platform/windows/scripts/nuitka/ReleaseSigning.psm1 [Assert-ReleaseSignature]; platform/windows/scripts/advanced_installer/build_installer.ps1 -->

### Linux (in development)

The Linux version is in development for Ubuntu 24.04 on x86-64 computers.
It uses the same PDF engine as the Windows app. There is no Linux installer
or public download yet.
<!-- Verified from: README.md; .github-push; platform/linux/README.md; platform/linux/pyproject.toml [project.version, project.dependencies]; platform/linux/tests/test_gui_imports.py [test_app_does_not_import_pymupdf]; platform/mac_os/README.md -->

### macOS

PlainOpenPDF for macOS is in development and has no public download yet.
It uses the same PDF and text recognition engines as the Windows app.
The development build requires macOS 27.0 or later on a Mac with Apple
silicon. Older versions have not been tested.

Each PDF opens in its own window. Open one with `File > Open`, from Finder with
**Open With**, or by dropping it on the Dock icon. After version 1.4.0 you can
also drop one PDF on a window: an empty window shows it, and a window that
already shows a PDF opens it in a new window. The sidebar shows `Pages`,
`Bookmarks`, or `Notes`, and the toolbar holds the page number, zoom, and the
search field.

| Menu | Commands |
| --- | --- |
| `File` | `Open`, `Save`, `Save As`, `Save as One Continuous Page`, `Properties`, `Remember Passwords`, `Forget Saved Passwords`, `Print` |
| `Edit` | `Copy`, `Select All`, `Find`, `Find Next`, `Find Previous`, `Remove Selected Content`, `Replace Selected Text` |
| `Pages` | `Insert Blank Page Before`, `Insert Blank Page After`, `Delete Page`, `Rotate Page Clockwise`, `Move Page Up`, `Move Page Down`, `Add Bookmark` |
| `Tools` | `Recognize Text on This Page`, `Recognize Text on All Pages`, `Stop Recognizing Text` |
| `View` | `Zoom In`, `Zoom Out`, `Actual Size`, `Fit Width`, `Fit Page` |
| `Go` | `Back`, `Forward`, `Next Page`, `Previous Page`, `First Page`, `Last Page` |
| `Help` | `Keyboard Shortcuts` (after version 1.4.0), `Send Feedback`, `Privacy Policy`, `Terms of Service` |

After version 1.4.0, `PlainOpenPDF > Settings` (`Cmd+,`) holds the Appearance
choice; see [Settings and Preferences](#settings-and-preferences).
<!-- Verified from: .github-push; platform/mac_os/README.md; platform/mac_os/PlainOpenPDF/App/Commands.swift [FileCommands, ViewerCommands, HelpCommands]; platform/mac_os/PlainOpenPDF/Viewer/DocumentWindow.swift [DocumentWindow]; platform/mac_os/PlainOpenPDF/App/FileDrop.swift [singlePDF]; platform/mac_os/PlainOpenPDF/Viewer/SidebarView.swift [SidebarView]; platform/mac_os/PlainOpenPDF/Viewer/DocumentView.swift [ViewerToolbar]; platform/mac_os/PlainOpenPDF.xcodeproj/project.xcproj [MACOSX_DEPLOYMENT_TARGET]; platform/mac_os/Info.plist [CFBundleDocumentTypes] -->

To edit on macOS:

1. Select text by dragging over it, or hold `Option` and drag to choose a
   rectangle of the page, for pictures and anything else that is not text.
1. Choose `Edit > Remove Selected Content` to remove what is under the
   selection from the PDF for good. If something could only be covered and is
   still in the file, the app says so, as the Windows app does.
1. Choose `Edit > Replace Selected Text` to change a run of text. The new text
   stays on one line and is made smaller if it is longer.
1. Use the `Pages` menu, or right-click a page in the `Pages` sidebar, to
   insert, delete, rotate, and move pages. A document keeps at least one page.
1. Right-click a bookmark in the `Bookmarks` sidebar to rename or delete it.
1. Type in the `Notes` sidebar to keep notes inside the PDF. They are the same
   notes the Windows app shows.
1. Choose `File > Save`. In development builds, you can also click the disk
   icon on the toolbar. If saving fails, your edits stay open in the window.
1. Choose `File > Save as One Continuous Page` to save a copy with the pages
   joined into one tall page, as the Windows app does. The save panel has the
   `Trim blank space above and below each page` option, and the copy opens in
   a window of its own.
<!-- Verified from: platform/mac_os/PlainOpenPDF/Viewer/PageCanvas+Input.swift [mouseDown, mouseDragged]; platform/mac_os/PlainOpenPDF/Document/DocumentSession+Editing.swift [removeSelectedContent, redactionNotice, replaceText, deletePage, save]; platform/mac_os/PlainOpenPDF/Document/EditService.swift [DocumentNotes, replace]; platform/mac_os/PlainOpenPDFTests/EditingTests.swift -->

The macOS app differs from the Windows app in these ways:

- It has no `Rename File` command. Rename the file in Finder.
- The app asks for confirmation when you `Control`-click a web or email link.
  It blocks links to other files.
- Closing a window that has unsaved changes offers `Discard Changes` or
  `Cancel`. Cancel and choose `File > Save` to keep them.
- Pages are moved with `Move Page Up` and `Move Page Down`, not by dragging.
- Text recognition can run while the document has unsaved changes. Changing a
  page clears the recognized text, so run it again afterwards.
- Copying text does not check a protected PDF's permissions.
- Marks that Microsoft Word leaves in a PDF's bookmarks, such as `_GoBack`,
  are not listed in the `Bookmarks` sidebar. They stay in the file.
- It has no crash dialog and writes no log file.
<!-- Verified from: platform/mac_os/PlainOpenPDF/Document/DocumentSession.swift [activate, prompt]; platform/mac_os/PlainOpenPDF/Viewer/DocumentView.swift [dismissalConfirmationDialog]; platform/mac_os/PlainOpenPDF/Document/DocumentSession+Editing.swift [contentChanged]; platform/mac_os/PlainOpenPDF/Document/DocumentSession+Text.swift [recognizeText] -->

### iPad and Android Tablets (in development)

PlainOpenPDF for iPad and for Android tablets is in development and has not been
released, so there are no downloads for them yet. Both are written for their own
system and use the same PDF engine as the Windows app. So far they read PDFs,
keep notes inside them, replace text on a page, save, save a copy as one
continuous page, print, and recognize the text of scanned pages; they do not
yet remove content or insert, delete, rotate, or move pages. They have been
tried in the iPad Simulator and an Android tablet emulator, not yet on tablets.

The two apps work alike:

1. Tap `Open` and choose a PDF. On Android, another app can also send one with
   **Open With**. Each PDF opens in its own tab above the pages. Tap a tab to
   show it and its cross to close it. A PDF that is already open is shown again
   instead of opening twice.
1. Scroll to move through the pages. The page number shows at the bottom.
1. Pinch to zoom, or double-tap a page to zoom in on the place tapped and
   double-tap again to fit the page to the width of the screen. The place
   tapped stays in view. `Fit Width` appears in the top bar while the page is
   zoomed.
1. Tap `Pages` for small images of the pages, or `Bookmarks` for the PDF's
   bookmarks, and tap one to go there. Tap the same button again to hide the
   panel.
1. Tap the search button and type to find text. Matches are marked on the
   pages as they are found; the arrows go to the previous and next match.
1. Press and hold a word to select it, and keep the finger down and move it to
   select more. Tap `Copy` to copy the selected text, or `Cancel`.
1. To change text on a page, select a word in it and tap `Replace Text…`. The
   field shows the run of text the selection is in; change it and tap
   `Replace`. As on the desktop, the new text stays on one line and is made
   smaller if it is longer, and leaving the field empty removes the text. Text
   read from a scanned page cannot be replaced, and the app says so. The
   change is in the open PDF until you save it, and closing the PDF first asks
   whether to save it.
1. Tap a link to follow it. Links to places in the same PDF and to web and
   email addresses work. Any other link, such as one to another file or a
   phone number, is not opened, and the app says so.
1. In the `More` menu, turn on `Single Page View` to show one page at a time
   and swipe sideways between pages.
1. Tap `Notes` and type to keep notes inside the PDF. They are the same notes
   the Windows and macOS apps show, so they travel with the file.
1. In the `More` menu, choose `Save` to write the notes into the PDF, or `Save
   As` to write a copy somewhere else; the copy is then the open document. If
   a save fails, the notes stay open so that you can try `Save As`. Closing a
   PDF whose notes are not saved asks whether to save, discard, or cancel.
1. In the `More` menu, choose `Save as One Continuous Page` to save a copy with
   the pages joined into one tall page, as the desktop apps do. Choose `Trim
   Blank Space` to leave out the blank space above and below each page, and
   blank pages, or `Keep Blank Space`, then where to put the copy. The copy is
   named after the PDF with "- continuous" added, includes notes not yet
   saved, and opens in a tab of its own; the open PDF is not changed. A
   protected PDF's copy keeps its password.
1. In the `More` menu, choose `Export Notes` to save the notes as a plain text
   file, named after the PDF, wherever you choose. It writes the notes as they
   are typed, saved or not, and does not change the PDF. It is unavailable
   while the notes are empty.
1. In the `More` menu, choose `Print` to send the PDF to the system's print
   screen. A protected PDF prints without being asked for its password again.
1. In the `More` menu, choose `Recognize Text on This Page` to read the text of
   a scanned page, or `Recognize Text in Document` to read every page that has
   no text yet. A bar shows how far it has come, with `Stop`. Afterwards search
   and selection find that text. The app reads printed English on the tablet
   itself, as the Windows app does, and keeps what it read so that the same
   file does not have to be read again; the recognized text is not written
   into the PDF.
1. To send feedback, choose `Send Feedback` on the start screen or in the `More`
   menu. `Report a Bug` and `Request a Feature` open a draft in your email app
   with the app's version, the system's version, and the tablet's model filled
   in, and `Use the Web Form` opens the feedback form in the browser. Nothing
   is sent unless you send it, and no PDF, file name, note, or password is
   added. In the `More` menu, `About PlainOpenPDF` shows the app's icon,
   version, and build, and links to the website, the Privacy Policy, the
   Terms of Service, this manual, `Send Feedback`, and the `Licence Notices` of
   what the app includes.
<!-- Verified from: platform/android/app/src/main/kotlin/com/plaintxtoffice/plainopenpdf/feature/reader/ReaderViewModel.kt [open, switchTab, closeTab, zoomBy, toggleSidebar, search, selectWord, follow, setSinglePage]; platform/android/app/src/main/kotlin/com/plaintxtoffice/plainopenpdf/feature/reader/ReaderScreen.kt [ReaderScreen, TabStrip, SearchBar, MoreMenu]; platform/android/app/src/main/AndroidManifest.xml [intent-filter]; platform/ios/PlainOpenPDF/Reader/ReaderModel.swift [open, switchTab, closeTab, zoomBy, toggleSidebar, search, selectWord, follow, setSinglePage]; platform/ios/PlainOpenPDF/Reader/ReaderView.swift [ReaderView, TabStrip, SearchBar]; platform/ios/Info.plist [CFBundleDocumentTypes]; platform/android/app/src/test/kotlin/com/plaintxtoffice/plainopenpdf/feature/reader/ReaderViewModelTest.kt; platform/ios/PlainOpenPDFTests/PlainOpenPDFTests.swift [ReaderModelTests]; platform/ios/PlainOpenPDFUITests/PlainOpenPDFUITests.swift; platform/tablet_core/core/src/editing.rs [selected_run_text, replace_selected_text]; platform/ios/PlainOpenPDF/Reader/SelectionActions.swift [SelectionActions]; platform/ios/PlainOpenPDFTests/PlainOpenPDFTests.swift [TextReplacementTests]; platform/tablet_core/core/src/notes.rs [notes, set_notes, save_to_file, save_continuous_copy, write_print_copy]; platform/android/app/src/main/kotlin/com/plaintxtoffice/plainopenpdf/core/PdfEngine.kt [save, saveContinuousCopy, printCopy]; platform/ios/PlainOpenPDF/Core/PDFEngine.swift [save, writeCopy, writeContinuousCopy, printCopy]; platform/ios/PlainOpenPDF/Reader/ContinuousPageSaving.swift [ContinuousPageSaving]; platform/ios/PlainOpenPDFTests/PDFSetTests.swift [savesNotesInsideAPDFAndReadsThemBack, aScannedPageIsSearchableAfterItIsRead]; platform/tablet_core/core/src/ocr.rs [recognize_words, needs_recognition, search, store, load]; platform/android/app/src/androidTest/kotlin/com/plaintxtoffice/plainopenpdf/core/ScannedPageTest.kt; platform/android/app/src/main/kotlin/com/plaintxtoffice/plainopenpdf/feature/feedback/Feedback.kt [FeedbackRoute]; platform/android/app/src/main/kotlin/com/plaintxtoffice/plainopenpdf/feature/feedback/About.kt [AboutRoute]; platform/ios/PlainOpenPDF/Feedback/AboutView.swift [AboutView]; platform/android/app/src/main/kotlin/com/plaintxtoffice/plainopenpdf/feature/feedback/FeedbackLinks.kt [openFeedbackEmail, deviceSummary]; platform/ios/PlainOpenPDF/Feedback/Feedback.swift [FeedbackView, Feedback.emailURL]; platform/android/app/src/androidTest/kotlin/com/plaintxtoffice/plainopenpdf/feature/feedback/FeedbackScreenTest.kt; platform/ios/PlainOpenPDFUITests/PlainOpenPDFUITests.swift [testMoreMenuOpensFeedback, testMoreMenuOpensAboutWithTheAppsDetailsAndLinks] -->

A PDF that is protected asks for its password. In the `More` menu, `Remember
Passwords` saves the password when a protected PDF opens, so it is not asked
for again; it is off until you turn it on. `Forget Saved Passwords` deletes
every saved password after you confirm. Passwords are kept on the tablet only:
in the Keychain on iPad, and encrypted with a key held by the Android Keystore
on Android. A password is saved for the place the file was opened from, so the
same file opened from another place asks again.
<!-- Verified from: platform/android/app/src/main/kotlin/com/plaintxtoffice/plainopenpdf/core/PasswordStore.kt [KeystorePasswordStore]; platform/ios/PlainOpenPDF/Core/PasswordStore.swift [KeychainPasswordStore]; platform/android/app/src/androidTest/kotlin/com/plaintxtoffice/plainopenpdf/core/KeystorePasswordStoreTest.kt; platform/ios/PlainOpenPDFTests/PlainOpenPDFTests.swift [RememberedPasswordTests, KeychainPasswordStoreTests] -->

## Starting the Program

Plain Open PDF accepts one optional PDF path when it starts. For a default
Windows installation from GitHub, run these commands in PowerShell.
Replace `C:\Books\Sample.pdf` with the path to your PDF.

```powershell
$app = "$env:ProgramFiles\Plain Text Office\PlainOpenPDF\plain-open-pdf.exe"
& $app "C:\Books\Sample.pdf"
```

The table uses `plain-open-pdf` as shorthand for the program's path.

| Command | Purpose | Behavior |
| --- | --- | --- |
| `plain-open-pdf` | Start the desktop app without opening a file first. | The main window opens and shows the empty state until a PDF is opened. |
| `plain-open-pdf path/to/file.pdf` | Start the desktop app and request one PDF at launch. | The path is parsed as an optional positional argument and opened in the window. |
<!-- Verified from: platform/windows/pyproject.toml [project.scripts]; platform/windows/plain_open_pdf/main.py [build_argument_parser, main]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_build_document_view]; platform/windows/plain_open_pdf/gui/views/root_window/tabs/document_tabs.py [_open_path_in_tab] -->

If Plain Open PDF is already running, launching it again activates the existing
window and can forward the requested PDF into that running instance. On Linux
(in development), each user and each graphical session has its own running
copy.
<!-- Verified from: platform/windows/plain_open_pdf/adapters/runtime/single_instance.py [SingleInstanceCoordinator]; platform/linux/plain_open_pdf/adapters/runtime/desktop_session.py [instance_server_name] -->

macOS has no `plain-open-pdf` command. PDFs opened from the
app, from Finder with **Open With**, or dropped on the Dock icon each open in
their own window.
<!-- Verified from: platform/mac_os/PlainOpenPDF/App/PlainOpenPDFApp.swift [PlainOpenPDFApp, AppDelegate]; platform/mac_os/PlainOpenPDF/Viewer/DocumentWindow.swift [DocumentWindow] -->

Plain Open PDF has no other command-line options. `--help` only describes the
optional PDF path.
<!-- Verified from: platform/windows/plain_open_pdf/main.py [build_argument_parser]; platform/linux/plain_open_pdf/main.py [build_argument_parser] -->

## Getting Around

### Moving Around a Document

1. Use the page number control on the tool bar to jump directly to a page.
1. Click a page in the page thumbnails pane to navigate there.
1. Click a bookmark in the bookmarks pane to jump through the document outline.
   On Windows from version 1.3.1, marks that Microsoft Word leaves in a PDF's
   bookmarks, such as `_GoBack`, are not listed. They stay in the file.
1. Click a link within the PDF to jump to its destination. On Windows and
   Linux, use `Read` mode for this.
1. Hold `Ctrl` (`Control` on Mac) while clicking a web or email link to open
   it in your browser or email app. On Mac, confirm when asked. PlainOpenPDF
   only opens addresses that use `http`, `https` or `mailto`. On Windows and
   Linux, this works in both `Read` and `Edit PDF`.
1. On Windows and Linux, hold `Ctrl` while clicking a link to another local
   PDF to open it in a new tab. PlainOpenPDF asks before opening other
   supported files in their default apps. On Mac, links to files stay blocked.
1. Use `View > Single Page View` to show only the current page in the document
   view. While this mode is on and the document view has focus, `Up` and `Down`
   move to the previous or next page.

Plain Open PDF keeps a back and forward page history that records the scroll
position you were reading at, not just the page number, so returning to an
entry puts you back where you were. The history is maintained internally, but
its back and forward actions carry no menu item, tool bar button, or keyboard
shortcut in this version, so there is currently no way to trigger them from
the UI.
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/rendering/page_surface.py [PageSurfaceLabel, PageTextOverlay]; platform/linux/plain_open_pdf/gui/views/rendering/page_surface.py [PageSurfaceLabel, PageTextOverlay]; platform/linux/plain_open_pdf/gui/views/root_window/navigation/page_links.py [_open_page_link_file_target]; platform/mac_os/PlainOpenPDF/Viewer/PageCanvas+Input.swift [mouseDown, mouseUp]; platform/mac_os/PlainOpenPDF/Document/DocumentSession.swift [activate] -->
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/root_window/window.py [_handle_page_selected]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_go_back_history]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_go_forward_history]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_set_single_page_view_enabled]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [eventFilter]; platform/windows/plain_open_pdf/gui/views/menus/toolbars.py [add_history_actions]; platform/windows/plain_open_pdf/gui/views/menus/view_menu.py [populate_view_menu]; platform/windows/plain_open_pdf/gui/views/root_window/panes/thumbnails.py [_handle_thumbnail_selected]; platform/windows/plain_open_pdf/gui/views/root_window/navigation/page_links.py [_handle_page_link_activated]; platform/windows/plain_open_pdf/application/document/session.py [record_history_position]; platform/windows/plain_open_pdf/domains/document/pages/history.py [ScrollState]; platform/windows/tests/test_reader.py [test_navigation_history_tracks_direct_page_jumps]; platform/windows/tests/test_reader.py [test_history_restores_the_scroll_position_it_recorded]; platform/windows/tests/test_page_history.py [test_go_back_restores_the_position_not_just_the_page]; platform/windows/tests/test_app.py [test_clicking_internal_pdf_link_navigates_to_target_page]; platform/windows/tests/test_app.py [test_clicking_pdf_uri_link_opens_external_browser]; platform/windows/tests/test_app.py [test_clicking_pdf_file_link_opens_target_pdf_in_app]; platform/windows/tests/test_app.py [test_single_page_view_shows_only_current_page]; platform/windows/tests/test_app.py [test_single_page_view_uses_up_down_for_page_steps]; platform/windows/plain_open_pdf/gui/views/root_window/navigation/page_links.py [_open_page_link_uri, _open_other_linked_file, _open_page_link_file_target]; platform/windows/tests/test_app.py [test_clicking_uri_link_that_is_not_web_or_email_is_refused, test_clicking_local_non_pdf_file_link_asks_before_opening, test_clicking_file_link_to_a_program_or_script_is_refused, test_clicking_file_link_to_another_computer_is_refused] -->

### Layout and Pane Controls

1. Use the `View` menu to show or hide `Bookmarks`, `Thumbnails`, `Extracted
   Text`, or `Notes`.
1. On Windows from version 1.6.0, drag a pane by its title to the left,
   bottom, or right of the PDF. You can also click the down arrow beside the
   title and choose an edge. Thumbnails run horizontally along the bottom.
1. Drop a pane beside or below another pane to keep both visible. Drag the
   divider between them to adjust their sizes.
1. To give Notes the whole right side, move it to the right and click the
   **×** on Thumbnails. This hides only Thumbnails. Choose `View > Thumbnails`
   to bring it back. Hiding Notes keeps your edits.

The Windows layout applies to all tabs. When you close the window,
PlainOpenPDF remembers pane positions, sizes, and visibility. Earlier Windows
builds and Linux use `View > Bookmarks On Left` or `View > Thumbnails On Left`
to swap sides.
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/menus/view_menu.py [populate_view_menu]; platform/windows/plain_open_pdf/gui/views/root_window/navigation/view_panes.py [PaneLayout]; platform/windows/plain_open_pdf/gui/views/root_window/panes/pane_header.py [PaneHeader]; platform/windows/tests/test_movable_panes.py; platform/windows/tests/test_app.py [test_view_menu_toggles_panes, test_pane_visibility_persists_between_windows, test_legacy_pane_layout_retains_the_chosen_sides] -->

On Windows from version 1.5.0, an outline marks the thumbnail of the
page you're reading. It stays visible when you click back in the document.
Right-click any thumbnail and choose **Delete Page** to remove that page.
Check the page number in the prompt. Choose **No** to keep your place or
**Yes** to remove the page, then **File > Save** to save the change.
**Delete Page** is dimmed when only one page remains.
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/root_window/panes/thumbnail_list.py [ThumbnailList, _ThumbnailDelegate]; platform/windows/plain_open_pdf/gui/views/root_window/panes/thumbnails.py [_show_thumbnail_context_menu, _delete_thumbnail_page]; platform/windows/tests/test_app.py [test_thumbnail_outline_follows_page_without_focus, test_thumbnail_delete_targets_right_clicked_page, test_thumbnail_menu_disables_delete_for_only_page] -->

On Windows from version 1.5.0, you can also adjust the side panes.

1. At the top of **Bookmarks**, click **Expand All** (+) to show every level
   or **Collapse All** (−) to show just the top level. Each tab remembers
   your choice while it stays open. Both buttons are dimmed if there are no
   nested bookmarks.
1. Drag **Gap** above the page thumbnails to the right for more space between
   previews or to the left for less. The previews keep their size. The gap
   applies to all tabs and stays the same when you reopen the app.
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/root_window/panes/bookmark_pane.py [BookmarkPane]; platform/windows/plain_open_pdf/gui/views/root_window/navigation/bookmarks.py [_set_bookmarks_expanded, _show_tab_bookmarks]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_build_thumbnail_controls]; platform/windows/plain_open_pdf/gui/views/root_window/panes/thumbnails.py [_change_thumbnail_spacing]; platform/windows/tests/test_app.py [test_bookmark_buttons_use_all_levels_and_preserve_reading_page, test_thumbnail_gap_follows_tabs_and_persists_on_release] -->

### Help

On Windows from version 1.6.0, choose `Help > About PlainOpenPDF` to find
the build number below the version. Include both numbers when reporting a
problem. PlainOpenPDF Dev also shows the build number in the title bar.
<!-- Verified from: platform/windows/plain_open_pdf/config/edition.py [Edition]; platform/windows/plain_open_pdf/gui/views/menus/help/about_plain_open_pdf.py [version_text] -->

Use `Help > About Plain Open PDF` to show the About dialog. On Windows, from
version 1.3.0, the app shows its name without spaces, so the command is
`Help > About PlainOpenPDF` and the window title, Start menu shortcut and
installed program name read PlainOpenPDF. On Windows, from version 1.4.2, the
About window shows the app icon, name, and version, with buttons for the
website, Privacy Policy, Terms of Service, User Manual, and Send Feedback. On
macOS, **About PlainOpenPDF** is in
the application menu, the **PlainOpenPDF** menu, instead of **Help**. After
macOS version 1.4.0, and on Linux (in development), the About window shows the
app icon, name, version, and build, with links to the website, Privacy Policy,
Terms of Service, User Manual, and Send Feedback. Use
`Help > Send Feedback...` to report a bug or request a feature; see
[Feedback](#feedback). On Windows, from version 1.2.0, `Help > Privacy Policy`
and `Help > Terms of Service` open those pages of the Plain Text Office website
in the default browser.

On Windows, from version 1.4.2, and on Linux (in development),
`Help > Keyboard Shortcuts` (`Ctrl+/`) lists every keyboard shortcut in the
app. On macOS, after version 1.4.0, it opens with `Cmd+/`. The list is read
from the app's menus, so it always matches what the keys do.
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/dialogs/shortcuts_dialog.py [shortcut_rows, ShortcutsDialog]; platform/linux/plain_open_pdf/gui/views/dialogs/shortcuts_dialog.py [shortcut_rows]; platform/mac_os/PlainOpenPDF/App/KeyboardShortcuts.swift [rows]; platform/mac_os/PlainOpenPDF/App/AboutView.swift [AboutView]; platform/mac_os/PlainOpenPDF/App/Commands.swift [HelpCommands]; platform/windows/plain_open_pdf/gui/views/menus/help/help_menu.py [populate_help_menu]; platform/windows/plain_open_pdf/gui/views/menus/help/about_plain_open_pdf.py [show_about_plain_open_pdf_dialog]; platform/windows/tests/test_app.py [test_file_menu_has_exit_and_help_menu_has_about]; platform/windows/plain_open_pdf/gui/views/menus/help/help_menu.py [PRIVACY_POLICY_URL, TERMS_OF_SERVICE_URL]; platform/windows/tests/test_feedback.py [test_help_menu_opens_the_privacy_policy_and_terms_pages] -->

## Everyday Tasks

### Opening PDFs and Managing Tabs

1. Use `File > Open` to choose a PDF from disk.
1. On Windows, from version 1.4.2, drag one PDF from File Explorer onto the
   window to open it. The file itself is not moved or changed. On Linux (in
   development), drag one from your file manager the same way.
1. On Windows, right-click a PDF in File Explorer and choose **Open with**, then
   **PlainOpenPDF**. The Microsoft Store app offers this, and so does the
   installer from version 1.4.2. PlainOpenPDF
   never makes itself the default app for PDFs. On Linux (in development),
   the desktop entry lists PlainOpenPDF under **Open With** for PDFs in the
   same way.
1. If a PDF is already open, opening a different file creates another tab.
1. If you try to open a PDF that is already open in another tab, Plain Open PDF
   reuses the existing tab instead of creating a duplicate.
1. Drag a tab along the tab bar to reorder it. Each tab keeps its own page,
   zoom, notes, and search state.
1. Use `File > Close Tab`, `Ctrl+W`, or the close button on the tab itself to
   close the active tab.
1. On Windows from version 1.4.2 and in the Linux and macOS development builds,
   reopen the same PDF at the same location to return to the page you were
   reading when you closed the tab or window or quit the app.
   PlainOpenPDF remembers each file's page on this computer without changing
   the PDF. Close it on page one to start there next time.
1. On Windows from version 1.3.3, the mouse wheel over the tab bar no longer
   switches tabs unless `View > Switch Tabs With Mouse Wheel` is ticked. In
   earlier versions the wheel always switched tabs, with or without `Ctrl`.
<!-- Verified from: platform/windows/tests/test_app.py [test_reopen_after_tab_and_window_close]; platform/windows/tests/test_open_with.py; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_choose_pdf]; platform/windows/plain_open_pdf/gui/views/root_window/tabs/document_tabs.py [_open_path_in_tab]; platform/windows/plain_open_pdf/gui/views/root_window/tabs/document_tabs.py [_close_current_tab]; platform/windows/plain_open_pdf/gui/views/menus/file_menu.py [populate_file_menu]; platform/windows/tests/test_app.py [test_opening_second_document_creates_new_tab_and_preserves_first_state]; platform/windows/tests/test_app.py [test_opening_existing_document_path_reuses_existing_tab]; platform/windows/tests/test_app.py [test_drag_reordering_tabs_preserves_session_state] -->

On Windows from version 1.5.0 and in the Linux development build, closing a
window asks you about each PDF with unsaved changes. The prompt names the file.
If two tabs share a filename, the full path appears below the question. Choose
**Save** or **Discard** for that PDF, or **Cancel** to keep all tabs open. If
you cancel, files you saved stay saved. Edits you chose to discard remain in
their tabs until the window closes.
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/root_window/window.py [_confirm_unsaved_changes, _confirm_close_all_tabs]; platform/windows/plain_open_pdf/gui/views/root_window/tabs/document_tabs.py [_has_duplicate_filename]; platform/windows/tests/test_app.py [test_window_close_names_edited_pdfs]; platform/linux/plain_open_pdf/gui/views/root_window/window.py [_confirm_unsaved_changes, _confirm_close_all_tabs] -->

### Search and Zoom Controls

Windows from version 1.6.0 and the Linux and macOS development builds
remember each PDF's zoom, even if you close it on page one. Reopen the file
at the same location to restore its zoom. Windows and Linux remember the
percentage. On macOS, `Fit Page` and `Fit Width` adjust to the new window size.
<!-- Verified from: platform/windows/plain_open_pdf/adapters/persistence/desktop.py [load_zoom, save_zoom]; platform/linux/plain_open_pdf/adapters/persistence/desktop.py [load_zoom, save_zoom]; platform/mac_os/PlainOpenPDF/App/PasswordStore.swift [readingZoom, rememberZoom] -->

1. Press `Ctrl+F` to show the search bar. On Windows, from version 1.4.2,
   and on Linux (in development), `Edit > Find` does the same.
1. Enter a query in the `Find` box. Results update as you type.
1. Use `Previous Match` and `Next Match` to move through results.
1. Press `Escape` or hide the search bar to clear the current query and matches.
1. Use `View > Actual Size`, `View > Fit Width`, or the `Fit Page` tool bar
   button to change zoom.
1. Use `Ctrl` plus the mouse wheel over the document view to zoom around the
   pointer. On Windows and Linux, the words you select on a page stay
   highlighted when you zoom.
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/rendering/page_surface.py [PageTextOverlay]; platform/linux/plain_open_pdf/gui/views/rendering/page_surface.py [PageTextOverlay]; platform/windows/plain_open_pdf/gui/views/rendering/selection.py [_refresh_zoomed_view]; platform/linux/plain_open_pdf/gui/views/rendering/selection.py [_refresh_zoomed_view]; platform/windows/tests/test_app.py [test_ctrl_wheel_keeps_words_selectable_after_zoom, test_zoom_commands_preserve_selected_words_only_in_this_pdf]; platform/linux/tests/test_app.py [test_ctrl_wheel_keeps_words_selectable_after_zoom, test_zoom_commands_preserve_selected_words_only_in_this_pdf] -->
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/menus/toolbars.py [add_search_actions]; platform/windows/plain_open_pdf/gui/views/menus/view_menu.py [populate_view_menu]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_focus_search_input]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_hide_search_bar]; platform/windows/plain_open_pdf/gui/views/rendering/zoom/interaction.py [_zoom_to_actual_size]; platform/windows/plain_open_pdf/gui/views/rendering/zoom/interaction.py [_zoom_fit_width]; platform/windows/plain_open_pdf/gui/views/rendering/zoom/interaction.py [_zoom_fit_page]; platform/windows/plain_open_pdf/gui/views/rendering/zoom/interaction.py [_ctrl_wheel_zoom_target]; platform/windows/tests/test_app.py [test_find_action_reveals_search_bar]; platform/windows/tests/test_app.py [test_search_updates_as_user_types]; platform/windows/tests/test_app.py [test_escape_hides_search_bar]; platform/windows/tests/test_app.py [test_hide_search_bar_clears_query_and_matches]; platform/windows/tests/test_app.py [test_ctrl_wheel_zoom_uses_smaller_increment_than_shortcut_zoom] -->

### Editing Page Content

1. Click `Edit PDF` on the tool bar to switch into `Mode: Edit PDF`. On
   Windows from version 1.3.0, clicking the mode button itself switches
   between `Mode: Read` and `Mode: Edit PDF`. On Windows and Linux, a colored
   bar above the PDF shows `Edit PDF` while you edit.
1. Click and drag a rectangle over the page content you want to change.
   On Windows and Linux, you can start the drag on a link without opening it.
   On Windows from version 1.3.2, the status bar shows an Edit PDF hint for
   as long as the mode is on. After a drag it quotes the text the rectangle
   caught, which is also highlighted on the page, and a menu with `Replace
   Text...` and `Remove Content` opens where the drag ended.
1. Right-click the selection and choose `Remove Content`, or use `Edit > Remove
   Content`, to redact that region from the PDF.
1. Right-click the selection and choose `Replace Text...` to rewrite the text
   span the selection covers. The dialog opens pre-filled with the current text,
   and a longer replacement is shrunk so it still fits on one line.
1. `Replace Text...` needs the selection to land on a single editable text span.
   If the selection covers no editable text, Plain Open PDF reports that no
   editable text was found.
1. On Windows and Linux, click `Back to Read` in the colored bar to resume
   reading and selecting text. Switching modes keeps your changes without
   saving them.
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/root_window/panes/edit_mode_bar.py [EditModeBar]; platform/linux/plain_open_pdf/gui/views/root_window/panes/edit_mode_bar.py [EditModeBar]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_update_mouse_mode_indicator]; platform/linux/plain_open_pdf/gui/views/root_window/window.py [_update_mouse_mode_indicator]; platform/windows/tests/test_app.py [test_edit_pdf_action_switches_to_edit_mode, test_edit_pdf_action_redacts_selected_rectangle]; platform/linux/tests/test_app.py [test_edit_pdf_action_switches_to_edit_mode, test_edit_pdf_action_redacts_selected_rectangle]; platform/windows/tests/test_page_surface.py [test_edit_drag_from_link_selects_region]; platform/linux/tests/test_page_surface.py [test_edit_drag_from_link_selects_region] -->

On Windows, from version 1.2.0, `Remove Content` also removes what else says
what the region held, so that it is not left in the saved file:

- Comments, form fields, and other annotations that reach into the region are
  removed, and a form field loses its value. `Replace Text...` leaves them in
  place, so a replaced line under a link keeps its link.
- Hidden replacement text and descriptions for the removed content, the page's
  stored thumbnail, and the accessibility text for that page are removed.
- An image or graphic that only that page showed is taken out of the file even
  when other pages share the same resources.

Plain Open PDF warns you when something under the region is covered but is
still in the file: an image partly inside the region that it could not edit, an
image or graphic that another page still shows, or content nested too deeply to
edit. To remove an image completely, select all of it, on every page that shows
it. Bookmarks and `File > Properties` hold text of their own, which removing
content from a page does not change; the status bar reminds you to check them
after the first removal in each document.
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/menus/toolbars.py [add_pdf_edit_actions]; platform/windows/plain_open_pdf/gui/views/menus/edit_menu.py [populate_edit_menu]; platform/windows/plain_open_pdf/gui/views/rendering/selection.py [_enter_pdf_edit_mode]; platform/windows/plain_open_pdf/gui/views/rendering/selection.py [_show_page_surface_context_menu]; platform/windows/plain_open_pdf/gui/views/workflows/text_editing.py [_remove_selected_text]; platform/windows/plain_open_pdf/gui/views/workflows/text_editing.py [_replace_selected_text]; platform/windows/plain_open_pdf/application/document/session.py [replace_text_span]; platform/windows/plain_open_pdf/adapters/document/engine/content/editing.py [replace_text_span]; platform/windows/plain_open_pdf/gui/views/rendering/page_surface.py [set_edit_selection_enabled]; platform/windows/tests/test_app.py [test_edit_pdf_action_redacts_selected_rectangle]; platform/windows/tests/test_text_editing.py [test_longer_replacement_shrinks_to_stay_on_one_line]; platform/windows/plain_open_pdf/adapters/document/engine/content/editing.py [redact_page_rectangles]; platform/windows/plain_open_pdf/gui/views/workflows/text_editing.py [redaction_warning, _remove_selected_text]; platform/windows/plain_open_pdf_engine/src/document/mod.rs [redact, erase]; platform/windows/tests/test_page_redaction.py [test_redaction_removes_an_image_shared_resources_still_name, test_redaction_reports_an_image_another_page_still_shows, test_redaction_removes_an_annotation_over_the_selection, test_replacing_text_keeps_an_annotation_over_it] -->

### Managing Pages

1. Use `Edit > Insert Blank Page Before` or `Edit > Insert Blank Page After` to
   add a blank page next to the current page. The new page copies the size of
   its neighbour rather than defaulting to Letter, and becomes the current page.
1. Select a page in the thumbnails pane, then use the arrow buttons above the
   thumbnail list (`Move page up` and `Move page down`) to move that page within
   the document.
1. Right-click a page thumbnail and choose `Rotate Right` to rotate that page
   clockwise.
1. Right-click a page thumbnail and choose `Delete Page` to remove a page after
   confirmation.

Page moves and insertions clear the current search results and rebuild the
bookmarks and thumbnails panes, because page numbering has shifted.
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/menus/edit_menu.py [add_page_actions]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_insert_blank_page_at]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_move_current_page_by]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_build_page_move_button]; platform/windows/plain_open_pdf/gui/views/root_window/panes/thumbnails.py [_show_thumbnail_context_menu]; platform/windows/plain_open_pdf/gui/views/root_window/panes/thumbnails.py [_rotate_thumbnail_page]; platform/windows/plain_open_pdf/gui/views/root_window/panes/thumbnails.py [_delete_thumbnail_page]; platform/windows/plain_open_pdf/application/document/session.py [insert_blank_page]; platform/windows/plain_open_pdf/application/document/session.py [move_page]; platform/windows/plain_open_pdf/domains/document/pages/reordering.py [page_index_after_move]; platform/windows/tests/test_reader.py [test_inserted_page_matches_the_neighbour_page_size]; platform/windows/tests/test_reader.py [test_inserting_a_blank_page_shifts_the_following_pages]; platform/windows/tests/test_reader.py [test_move_page_marks_document_dirty_and_keeps_moved_page_selected]; platform/windows/tests/test_app.py [test_thumbnail_arrow_buttons_reorder_selected_page]; platform/windows/tests/test_app.py [test_thumbnail_context_menu_can_delete_a_page]; platform/windows/tests/test_app.py [test_thumbnail_context_menu_can_rotate_its_page] -->

### Saving, Renaming, and Printing

On Windows from version 1.6.0 and in the Linux and macOS development builds,
click the disk icon on the toolbar to save the current PDF. The button is
available when the PDF has unsaved changes. Edits in other tabs stay unsaved.
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/menus/toolbars.py [build_toolbar]; platform/linux/plain_open_pdf/gui/views/menus/toolbars.py [build_toolbar]; platform/mac_os/PlainOpenPDF/Viewer/DocumentView.swift [ViewerToolbar] -->

1. On Windows from version 1.6.0, open `Tools > Recognize Scanned Text`
   and choose `Current Page` or `Entire Document`. This makes scanned text
   searchable and selectable. In earlier Windows builds and on Linux, use
   `Edit > Run OCR on Current Page` or `Edit > Run OCR on Document`. Both are
   disabled while the document has unsaved changes. On Windows, from version
   1.3.0, the app's own engine reads the page on your PC; it reads printed
   English, and straightens a page that was scanned a few degrees off. On
   macOS, the same engine is built in; use the `Tools` menu.
   On Linux (in development), the same engine is built in too.
1. Use `File > Save` to write supported in-place changes back to the currently
   opened file. On Windows, from version 1.2.0, if the save fails, for example
   because another program has the file open, the document stays open with
   your changes so that you can save again or use `File > Save As`. If the PDF
   holds damaged parts that cannot be read, they are left out of the saved
   file and Plain Open PDF tells you how many.
1. Use `File > Save As` to save a copy and switch the active document to that
   new file.
1. Use `File > Rename File` to write the document under a new name and remove
   the old file. If the chosen name already exists, Plain Open PDF asks before
   replacing it, and a remembered password follows the document to its new path.
1. Use `File > Print` to open the print dialog. The app supports printing all
   pages, the current page, or a page range.
1. Use `File > Properties` to edit PDF Info Dictionary fields and raw XMP
   metadata.
1. On Windows from version 1.6.0, open `File > Settings...` to turn on
   `Remember Passwords` or choose `Forget Saved Passwords...`. In earlier
   Windows builds from version 1.2.0, both commands are in the File menu.
1. On Windows from version 1.4.0, use `File > Save as One Continuous Page...`
   to save a copy with the pages joined into one tall page, for reading on
   screen without page breaks. The original file is not changed, and the
   copy opens in a new tab. Text stays selectable, and bookmarks and links
   lead to the same place. Tick `Trim blank space above and below each page`
   to leave out each page's top and bottom margins and any blank pages; a
   header or footer printed on every page stays. A document longer than 200
   inches, about 18 Letter pages untrimmed, becomes several tall pages,
   because many PDF readers stop at that length.
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/menus/tools_menu.py [populate_tools_menu]; platform/windows/plain_open_pdf/gui/views/menus/file_menu.py [populate_file_menu]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_save]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_save_as]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_refresh_actions]; platform/windows/plain_open_pdf/gui/views/workflows/file_rename.py [_rename_file]; platform/windows/plain_open_pdf/gui/views/workflows/file_rename.py [_confirm_rename_file_overwrite]; platform/windows/plain_open_pdf/gui/views/workflows/printing.py [_print_document]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_edit_document_properties]; platform/windows/tests/test_reader.py [test_save_writes_changes_back_to_opened_file]; platform/windows/tests/test_app.py [test_save_as_switches_to_new_file]; platform/windows/tests/test_app.py [test_rename_file_replaces_old_path]; platform/windows/tests/test_app.py [test_rename_file_can_overwrite_existing_destination]; platform/windows/tests/test_app.py [test_file_menu_includes_print_action_and_triggers_handler]; platform/windows/tests/test_app.py [test_print_document_honors_selected_page_range]; platform/windows/tests/test_app.py [test_properties_action_updates_pdf_metadata]; platform/windows/plain_open_pdf/adapters/document/engine/lifecycle.py [save_document_in_place]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_warn_about_objects_left_out]; platform/windows/plain_open_pdf/gui/views/menus/file_menu.py [add_file_menu_actions]; platform/windows/plain_open_pdf/gui/views/root_window/persistence.py [_remember_document_password, _set_remember_passwords]; platform/windows/plain_open_pdf/gui/views/dialogs/settings_dialog.py [_confirm_forget_passwords]; platform/windows/tests/test_reader.py [test_save_keeps_unsaved_edits_when_the_file_is_held, test_save_reports_damaged_objects_it_leaves_out]; platform/windows/tests/test_app.py [test_password_is_not_saved_unless_remembering_is_turned_on, test_forget_saved_passwords_deletes_them_after_confirmation] -->

### Text Selection and Bookmark Editing

1. Use `Mode: Read` to browse the document and select text.
1. Select text either in the extracted text pane or directly on the page text
   overlay.
1. Drag in either direction on the page. When PlainOpenPDF recognizes two
   columns, it reads down the left column, then down the right. Moving through
   the gap keeps the selection in place until you enter the other column.
   If you start below both columns and drag up into the left one, the selection
   includes the right column. Check the highlight before copying or editing
   text on pages with unusual layouts.
1. On Windows from version 1.5.0, turn off `View > Single Page View` to select
   across pages. Drag from the first word to the last, or start at the end and
   drag up. You can scroll with the wheel while holding the left mouse button.
   Press `Ctrl+C` or right-click the highlight and choose `Copy` to copy the
   text in page order. Click a blank area to clear the whole selection. To
   create a bookmark, replace text, or remove content, select text on one page.
1. Use the context menu to `Copy`, `Select All`, or `Add Bookmark From
   Selection`.
1. Right-click an item in the bookmarks pane to `Rename Bookmark` or `Delete
   Bookmark`.
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/rendering/document_selection.py [DocumentSelection]; platform/windows/plain_open_pdf/gui/views/rendering/selection.py [_show_page_surface_context_menu]; platform/windows/plain_open_pdf/gui/views/workflows/text_editing.py [TextEditingMixin] -->
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/menus/view_menu.py [add_mouse_mode_actions]; platform/windows/plain_open_pdf/gui/views/rendering/selection.py [_show_page_text_context_menu]; platform/windows/plain_open_pdf/gui/views/rendering/selection.py [_show_page_surface_context_menu]; platform/windows/plain_open_pdf/gui/views/root_window/navigation/bookmarks.py [_show_bookmark_context_menu]; platform/windows/plain_open_pdf/gui/views/rendering/page_surface.py [createStandardContextMenu]; platform/windows/tests/test_app.py [test_text_selection_mode_updates_toolbar_indicator_and_page_overlay]; platform/windows/tests/test_app.py [test_page_overlay_context_menu_includes_selection_actions]; platform/windows/tests/test_app.py [test_bookmark_context_menu_can_rename_bookmark]; platform/windows/tests/test_app.py [test_bookmark_context_menu_can_delete_bookmark]; platform/windows/plain_open_pdf/domains/document/pages/text/columns.py [reading_order]; platform/windows/plain_open_pdf/domains/document/pages/text/selection.py [SelectionLayout.drag_index]; platform/windows/tests/test_page_surface.py [test_column_selection_in_both_directions, test_drag_up_from_full_width_text]; platform/linux/plain_open_pdf/domains/document/pages/text/selection.py [SelectionLayout.drag_index]; platform/mac_os/PlainOpenPDF/Document/SelectionLayout.swift [SelectionLayout.focus] -->

### Document Notes

1. Type plain text in the `Notes` pane.
1. On Windows from version 1.6.0, choose `File > Export Notes...` and select
   a location for the text file. For `Report.pdf`, the suggested name is
   `Report_notes.txt`. This exports the active tab's notes, including unsaved
   edits. The command is unavailable when the notes are empty.
1. Use `File > Save` or `File > Save As` to persist the notes as an embedded
   `notes.txt` attachment inside the PDF.
1. Clear the pane and save to remove the embedded notes attachment.

Exporting writes a separate UTF-8 text file. A password on the PDF does
not protect the text file. Save the PDF to keep your edits inside it as well.
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/root_window/window.py [_export_notes, _refresh_actions]; platform/windows/plain_open_pdf/application/document/session.py [export_notes]; platform/windows/tests/test_app.py [test_export_notes_follows_active_tab] -->
<!-- Verified from: platform/windows/plain_open_pdf/application/document/session.py [notes_text]; platform/windows/plain_open_pdf/application/document/session.py [update_notes]; platform/windows/plain_open_pdf/adapters/document/engine/content/attachments.py [read_text_attachment]; platform/windows/plain_open_pdf/adapters/document/engine/content/attachments.py [write_text_attachment]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_handle_notes_changed]; platform/windows/tests/test_reader.py [test_clearing_document_notes_removes_embedded_attachment]; platform/windows/tests/test_app.py [test_notes_pane_edits_are_saved_inside_pdf] -->

## Settings and Preferences

On Windows, from version 1.4.2, and on Linux (in development),
`File > Settings...` (`Ctrl+,`) opens the Settings window. On macOS, after
version 1.4.0, choose `PlainOpenPDF > Settings` (`Cmd+,`). Each choice applies
and is saved at once.

| Setting | What It Does | Values | Default |
| --- | --- | --- | --- |
| Appearance | Sets light or dark colors for the app. PDF pages keep their own colors. | `System`, which follows the system setting, `Light`, `Dark` | `System` |
| Remember Passwords | On Windows from version 1.6.0, saves passwords you enter for protected PDFs. On macOS, the same choice as `File > Remember Passwords`. | On, Off | Off |

On Windows from version 1.6.0, turning off `Remember Passwords` stops saving
new passwords. To remove existing ones, click `Forget Saved Passwords...` and
confirm. This leaves the checkbox unchanged.

The Settings window also has buttons for Send Feedback and About. Earlier
Windows and macOS versions have no settings screen.
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/dialogs/settings_dialog.py [SettingsDialog]; platform/windows/plain_open_pdf/gui/views/appearance.py [apply_appearance]; platform/windows/tests/test_settings_and_help.py; platform/linux/plain_open_pdf/gui/views/dialogs/settings_dialog.py [SettingsDialog]; platform/linux/tests/test_settings_and_help.py; platform/mac_os/PlainOpenPDF/App/Appearance.swift [SettingsView]; platform/mac_os/PlainOpenPDFTests/SettingsAndHelpTests.swift -->

### Windows Storage

The GitHub installer keeps settings, reading positions and logs separately
for each Windows account under `%LOCALAPPDATA%\plain-open-pdf`. Paste that
path into the File Explorer address bar to open the folder. See
[Your Data Files](#your-data-files) for the contents.

On first launch, if that folder does not exist, PlainOpenPDF looks for
an older data folder named `Open PDF` or `open-pdf` under `%LOCALAPPDATA%`
and tries to rename it.
<!-- Verified from: platform/windows/plain_open_pdf/config/path_handler.py [resolve_storage, resolve_user_data_dir]; platform/windows/plain_open_pdf/application/startup.py [prepare_storage]; platform/windows/plain_open_pdf/adapters/persistence/desktop.py [DesktopPersistence]; platform/windows/tests/test_path_handler.py -->

### Linux and macOS Storage

Linux (in development) and macOS keep their files in the user's own folders.

| Item | Linux (in development) | macOS |
| --- | --- | --- |
| Settings | `ui-state.json` in `~/.config/plain-open-pdf/` | The app's preferences |
| Reading position and zoom (development builds) | `~/.config/plain-open-pdf/reading-positions/` | The app's preferences |
| OCR cache | `~/.cache/plain-open-pdf/ocr/` | `Library/Caches/Plain Open PDF/ocr/` inside the app's container, `~/Library/Containers/com.plaintxtoffice.plainopenpdf.mac/Data/` |
| Logs | `~/.local/state/plain-open-pdf/logs/` | None |
| Remembered PDF passwords | The desktop keyring (Secret Service) | macOS Keychain |

On Linux, an absolute `XDG_CONFIG_HOME`, `XDG_CACHE_HOME`, or `XDG_STATE_HOME`
replaces `~/.config`, `~/.cache`, or `~/.local/state`. On Linux, folders left
by builds from before the app was renamed (`open-pdf`) are renamed on first
launch. The macOS app keeps recognized text by each file's contents, so it
survives renaming or moving the file. Neither app writes a password file.
<!-- Verified from: platform/linux/plain_open_pdf/config/path_handler.py [xdg_directory, CONFIG_DIR, CACHE_DIR, ROOT_DIR, LOGS_DIR]; platform/linux/plain_open_pdf/application/startup.py [prepare_storage]; platform/linux/plain_open_pdf/gui/views/root_window/window.py [_PANE_SETTINGS_PATH, _OCR_CACHE_DIRECTORY]; platform/linux/plain_open_pdf/adapters/persistence/passwords.py [DocumentPasswordStore]; platform/mac_os/PlainOpenPDF/Document/TextRecognition.swift [RecognizedTextStore]; platform/mac_os/PlainOpenPDF.xcodeproj/project.xcproj [ENABLE_APP_SANDBOX, PRODUCT_BUNDLE_IDENTIFIER]; platform/mac_os/PlainOpenPDF/App/PasswordStore.swift [KeychainPasswordStore, AppSettings] -->

### Saved Runtime Settings

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `bookmarks_visible` | `bool` | `true` | Shows or hides the bookmarks pane on startup. |
| `thumbnails_visible` | `bool` | `true` | Shows or hides the page thumbnails pane on startup. |
| `thumbnail_spacing` | `int` | System spacing | On Windows from version 1.5.0, the **Gap** slider sets the space between page thumbnails from 0 to 48 pixels. |
| `text_visible` | `bool` | `true` | Shows or hides the extracted text pane on startup. |
| `notes_visible` | `bool` | `true` | Shows or hides the editable document-notes pane on startup. |
| `text_selection_mode` | `bool` | `true` | Legacy-compatible setting that keeps Read Mode text selection enabled. |
| `thumbnails_on_left` | `bool` | `false` | Keeps your previous choice of sides until Windows version 1.6.0 or later saves a movable pane layout. |
| `pane_layout` | `string` | Absent | On Windows from version 1.6.0, remembers how the panes share space and how wide or tall each one is. |
| `remember_passwords` | `bool` | `false` | On Windows from version 1.2.0, saves the password typed for a protected PDF. Choose `Remember Passwords` in Settings from version 1.6.0 or in the File menu in earlier builds. |
| `switch_tabs_with_wheel` | `bool` | `false` | On Windows, from version 1.3.3, lets the mouse wheel over the tab bar switch tabs. Set with `View > Switch Tabs With Mouse Wheel`. |
| `appearance` | `str` | `system` | On Windows, from version 1.4.2, and Linux (in development), sets the app's colors to `system`, `light`, or `dark`. Set with `File > Settings...`. |
| `passwords` | `object` | `{}` | Stores remembered document-password entries keyed by normalized document path. |
<!-- Verified from: platform/windows/plain_open_pdf/gui/models/window_state.py [PaneSettings]; platform/windows/plain_open_pdf/adapters/persistence/passwords.py [DocumentPasswordStore] -->

### Environment Variable Notes

Normal use needs no environment variables. Windows, from version 1.3.0, macOS,
and Linux (in development) do not read `TESSERACT_CMD`. On Windows and Linux (in
development), the app sets `QT_QPA_FONTDIR` internally when bundled fonts are
present. Windows reads `LOCALAPPDATA` to place per-user storage, and Linux reads
the XDG variables listed in [Linux and macOS Storage](#linux-and-macos-storage).
Linux run from source also looks under `XDG_DATA_HOME` and `XDG_DATA_DIRS` for
the system's DejaVu Sans font, which draws text whose own font is missing from a
PDF; the packaged app carries its own copy.
<!-- Verified from: platform/windows/plain_open_pdf/main.py [_configure_qt_font_directory]; platform/windows/plain_open_pdf/config/path_handler.py [resolve_user_data_dir]; platform/linux/plain_open_pdf/adapters/document/engine/document.py [fallback_font_candidates]; platform/linux/scripts/build.py [compiler_arguments]; platform/linux/plain_open_pdf/main.py [_configure_qt_font_directory]; platform/linux/plain_open_pdf/config/path_handler.py [xdg_directory] -->

## Importing and Exporting

Not Applicable.
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/menus/file_menu.py [populate_file_menu] -->

## Commands and Shortcuts

### Keyboard Shortcuts

These shortcuts apply on Windows and Linux (in development). macOS uses the Mac
shortcuts listed after them.

| Shortcut | Action |
| --- | --- |
| `Ctrl+C` | Copy the selected text across pages in the Windows document view. |
| `Ctrl+F` | Show the search bar and focus the `Find` box. |
| `Ctrl+W` | Close the active document tab. |
| `Ctrl+,` | Open Settings. Windows from version 1.4.2, and Linux. |
| `Ctrl+/` | Show the list of keyboard shortcuts. Windows from version 1.4.2, and Linux. |
| `Escape` | Hide the search bar while the `Find` box has focus. |
| `Up` / `Down` | Step to the previous or next page while `Single Page View` is on and the document view has focus. |
| `Ctrl` plus mouse wheel | Zoom the document view around the pointer. |
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/rendering/document_selection.py [DocumentSelection.copy]; platform/windows/plain_open_pdf/gui/views/dialogs/shortcuts_dialog.py [PANE_KEYS] -->
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/menus/toolbars.py [add_search_actions]; platform/windows/plain_open_pdf/gui/views/menus/file_menu.py [add_file_menu_actions]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [eventFilter]; platform/windows/plain_open_pdf/gui/views/rendering/zoom/interaction.py [_ctrl_wheel_zoom_target] -->

On Windows in version 1.4.1 and earlier, `Ctrl+F` and `Ctrl+W` are the only
assigned key sequences. Page stepping, zoom in and
out, and history back and forward exist as actions without key sequences in this
version.
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/menus/toolbars.py [build_toolbar]; platform/windows/tests/test_app.py [test_only_listed_actions_have_keyboard_shortcuts]; platform/linux/plain_open_pdf/gui/views/menus/toolbars.py [build_toolbar]; platform/linux/plain_open_pdf/gui/views/menus/file_menu.py [add_file_menu_actions] -->

On macOS, the app uses the standard Mac shortcuts:

| Shortcut | Action |
| --- | --- |
| `Cmd+O` | Open a PDF. |
| `Cmd+S` | Save. |
| `Shift+Cmd+S` | Save As. |
| `Cmd+I` | Show Properties. |
| `Cmd+P` | Print. |
| `Cmd+C` | Copy the selected text. |
| `Cmd+A` | Select the text of the current page. |
| `Cmd+F` | Move to the search field. |
| `Cmd+G` / `Shift+Cmd+G` | Show the next or previous match. |
| `Cmd+Delete` | Remove the selected content. |
| `Cmd+R` | Rotate the current page clockwise. |
| `Cmd+D` | Add a bookmark for the current page. |
| `Cmd++` / `Cmd+-` | Zoom in or out. |
| `Cmd+0` / `Cmd+1` / `Cmd+2` | Actual size, fit width, or fit page. |
| `Cmd+[` / `Cmd+]` | Go back or forward between jumps. |
| `Cmd+Right` / `Cmd+Left` | Next or previous page. |
| `Cmd+Up` / `Cmd+Down` | First or last page. |
| `Cmd+,` | Open Settings. After version 1.4.0. |
| `Cmd+/` | Show the list of keyboard shortcuts. After version 1.4.0. |
| `Cmd+W` | Close the window. |
| `Cmd+Q` | Quit PlainOpenPDF. |
| `Cmd` plus mouse wheel, or pinch | Zoom the document view. |
<!-- Verified from: platform/mac_os/PlainOpenPDF/App/Commands.swift [FileCommands, ViewerCommands]; platform/mac_os/PlainOpenPDF/Viewer/PageCanvas+Input.swift [copy, selectAll, magnify, scrollWheel] -->

### Feature Reference

| Feature | What It Does | How to Access It |
| --- | --- | --- |
| Open from disk | Opens a PDF chosen from the file picker. | `File > Open` |
| Drag and drop | On Windows, from version 1.4.2, on macOS, after version 1.4.0, and on Linux (in development), opens one PDF dropped on the window. | Drag a PDF from File Explorer, Finder, or your file manager onto the window. |
| Open with | On Windows, lists PlainOpenPDF for PDFs in File Explorer: in the Microsoft Store app, and in the installer from version 1.4.2. | Right-click a PDF, then **Open with** |
| Settings | On Windows, from version 1.4.2, on macOS, after version 1.4.0, and on Linux (in development), changes the app's appearance. | `File > Settings...`; on macOS, `PlainOpenPDF > Settings` |
| Keyboard shortcut list | On Windows, from version 1.4.2, on macOS, after version 1.4.0, and on Linux (in development), lists every keyboard shortcut. | `Help > Keyboard Shortcuts` |
| Optional launch file | Opens a PDF passed on startup. | `plain-open-pdf path/to/file.pdf` |
| Single running app instance | Reuses the existing app window and forwards later launch requests. | Launch the app again while it is already running. |
| Multi-document tabs | Opens additional PDFs in separate tabs, reuses an existing tab for the same path, and keeps per-tab state across drag reordering. | Open another file while one is already loaded. |
| Single Page View | Shows only the current page in the main document view and uses `Up` / `Down` for page steps. | `View > Single Page View` |
| Page thumbnails | Shows page previews for direct navigation. | `View > Thumbnails` and the thumbnails pane |
| Bookmarks pane | Shows the PDF outline and app-created bookmarks. | `View > Bookmarks` and the bookmarks pane |
| Document notes | Edits plain text stored as an embedded `notes.txt` attachment inside the PDF. | `View > Notes` and the notes pane |
| Text search | Finds text and steps through matches as you type. | `Ctrl+F` and the search controls |
| Text copy and selection overlay | Lets you select text from the extracted text pane or the page overlay and copy it. | Read Mode and context menus |
| Bookmark creation from selected text | Creates a bookmark from selected text. | `Add Bookmark From Selection` in the text-selection context menu |
| Remove content | Redacts the currently selected page region from the PDF. On Windows, from version 1.2.0, also removes annotations over the region and warns when something is covered but still in the file. | `Edit PDF` on the tool bar, then `Remove Content` from the page-selection context menu or `Edit` menu |
| Replace text | Rewrites the single text span the current edit selection covers, shrinking an overlong replacement to stay on one line. | `Edit PDF` on the tool bar, then `Replace Text...` from the page-selection context menu |
| Insert blank page | Adds a blank page before or after the current page, matching the neighbouring page size. | `Edit > Insert Blank Page Before`, `Edit > Insert Blank Page After` |
| Page reordering | Moves the selected page one position earlier or later in the document. | The `Move page up` and `Move page down` buttons above the thumbnails list |
| Bookmark rename and delete | Modifies or removes bookmarks from the bookmarks pane. | Bookmark context menu |
| Rotate page | Rotates a page clockwise. | Thumbnail context menu `Rotate Right` |
| Page deletion | Removes a page from the document after confirmation. | Thumbnail context menu `Delete Page` |
| OCR | Adds recognized text for a page or the whole document and caches the result per source file. | Windows version 1.6.0 and later use `Tools > Recognize Scanned Text`. Earlier Windows builds and Linux use `Edit > Run OCR on Current Page` or `Edit > Run OCR on Document`. |
| Export notes | On Windows from version 1.6.0, writes the active tab's notes to a separate text file. | `File > Export Notes...` |
| Save and Save As | Writes the document back in place or to a chosen file. | `File > Save`, `File > Save As`, or the toolbar Save button on Windows from version 1.6.0 |
| Continuous page | On Windows from version 1.4.0, saves a copy with the pages joined into one tall page, optionally without blank space. | `File > Save as One Continuous Page...` |
| Rename file | Writes the document under a new name, removes the old file, and carries a remembered password across. | `File > Rename File` |
| Print | Sends the current document to the system print dialog and printer. | `File > Print` |
| PDF properties editing | Edits Info Dictionary fields and raw XMP metadata. | `File > Properties` |
| Position-aware page history | Records the scroll position of each visited spot so returning restores where you were, not just the page. | Maintained automatically; no UI trigger in this version. |
| Crash reporting | Routes unhandled exceptions to a crash dialog that names the log file. | Automatic on an unhandled error |
| Remember passwords | On Windows from version 1.2.0, saves PDF passwords on this PC when enabled. Off by default. | `Remember Passwords` in Settings from version 1.6.0 or in the File menu in earlier builds |
| Forget saved passwords | On Windows from version 1.2.0, deletes every saved PDF password after confirmation. | `Forget Saved Passwords...` in Settings from version 1.6.0 or in the File menu in earlier builds |
| Privacy policy and terms | On Windows, from version 1.2.0, opens the app's privacy policy or terms of service page in the default browser. | `Help > Privacy Policy`, `Help > Terms of Service` |
| About dialog | Shows the application name and a one-line description; on Windows from version 1.3.0, also the version number, and from version 1.4.2, the app icon and links; the same on macOS after version 1.4.0 and on Linux (in development). | `Help > About Plain Open PDF`; on Windows from version 1.3.0, `Help > About PlainOpenPDF` |
| Send feedback | Drafts a bug report or feature request email, or opens the contact page; on Windows from version 1.4.2, macOS after version 1.4.0, and Linux (in development), opens the web form instead of the contact page. | `Help > Send Feedback...` |
| Layout persistence | Remembers pane visibility, text-selection mode, and placement. Windows version 1.6.0 and later also remember pane sizes. | Automatic between launches |
<!-- Verified from: platform/windows/tests/test_app.py [test_reopen_after_tab_and_window_close]; platform/windows/tests/test_open_with.py; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_choose_pdf]; platform/windows/plain_open_pdf/main.py [build_argument_parser]; platform/windows/plain_open_pdf/main.py [main]; platform/windows/plain_open_pdf/adapters/runtime/single_instance.py [SingleInstanceCoordinator]; platform/windows/tests/test_main.py [test_single_instance_coordinator_forwards_pdf_path]; platform/windows/plain_open_pdf/gui/views/root_window/tabs/document_tabs.py [_open_path_in_tab]; platform/windows/tests/test_app.py [test_opening_second_document_creates_new_tab_and_preserves_first_state]; platform/windows/tests/test_app.py [test_drag_reordering_tabs_preserves_session_state]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_set_single_page_view_enabled]; platform/windows/plain_open_pdf/gui/views/root_window/document_sync.py [_build_page_placeholders]; platform/windows/tests/test_app.py [test_single_page_view_shows_only_current_page]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_build_side_panes]; platform/windows/plain_open_pdf/gui/views/root_window/panes/thumbnails.py [ThumbnailNavigationMixin]; platform/windows/tests/test_reader.py [test_outline_items_returns_pdf_bookmarks]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_handle_notes_changed]; platform/windows/plain_open_pdf/application/document/session.py [update_notes]; platform/windows/tests/test_app.py [test_notes_pane_edits_are_saved_inside_pdf]; platform/windows/plain_open_pdf/gui/views/menus/toolbars.py [add_search_actions]; platform/windows/plain_open_pdf/gui/views/search/search_navigation.py [_run_search]; platform/windows/tests/test_app.py [test_search_updates_as_user_types]; platform/windows/plain_open_pdf/gui/views/rendering/page_surface.py [createStandardContextMenu]; platform/windows/tests/test_app.py [test_page_text_overlay_uses_word_boxes_for_selection]; platform/windows/plain_open_pdf/gui/views/root_window/navigation/bookmarks.py [_add_bookmark_from_selected_text]; platform/windows/tests/test_app.py [test_page_overlay_context_menu_includes_selection_actions]; platform/windows/plain_open_pdf/gui/views/menus/toolbars.py [add_pdf_edit_actions]; platform/windows/plain_open_pdf/gui/views/menus/edit_menu.py [populate_edit_menu]; platform/windows/plain_open_pdf/gui/views/workflows/text_editing.py [_remove_selected_text]; platform/windows/plain_open_pdf/gui/views/workflows/text_editing.py [_replace_selected_text]; platform/windows/plain_open_pdf/application/document/session.py [replace_text_span]; platform/windows/tests/test_text_editing.py [test_longer_replacement_shrinks_to_stay_on_one_line]; platform/windows/plain_open_pdf/gui/views/menus/edit_menu.py [add_page_actions]; platform/windows/plain_open_pdf/application/document/session.py [insert_blank_page]; platform/windows/tests/test_reader.py [test_inserted_page_matches_the_neighbour_page_size]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_move_current_page_by]; platform/windows/plain_open_pdf/application/document/session.py [move_page]; platform/windows/tests/test_app.py [test_thumbnail_arrow_buttons_reorder_selected_page]; platform/windows/plain_open_pdf/gui/views/root_window/navigation/bookmarks.py [_rename_bookmark_item]; platform/windows/plain_open_pdf/gui/views/root_window/navigation/bookmarks.py [_delete_bookmark_item]; platform/windows/plain_open_pdf/gui/views/root_window/panes/thumbnails.py [_rotate_thumbnail_page]; platform/windows/tests/test_app.py [test_thumbnail_context_menu_can_rotate_its_page]; platform/windows/plain_open_pdf/gui/views/root_window/panes/thumbnails.py [_delete_thumbnail_page]; platform/windows/tests/test_app.py [test_thumbnail_context_menu_can_delete_a_page]; platform/windows/plain_open_pdf/gui/views/menus/tools_menu.py [populate_tools_menu]; platform/windows/plain_open_pdf/gui/ocr/workflow.py [OcrWorkflowMixin]; platform/windows/plain_open_pdf/adapters/ocr/cache.py [OcrCache]; platform/windows/tests/test_app.py [test_ocr_page_action_updates_extracted_text_and_enables_actions]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_save]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_save_as]; platform/windows/plain_open_pdf/gui/views/workflows/file_rename.py [_rename_file]; platform/windows/plain_open_pdf/application/document/rename.py [DocumentFileRenamer]; platform/windows/tests/test_app.py [test_rename_file_replaces_old_path]; platform/windows/plain_open_pdf/gui/views/workflows/printing.py [_print_document]; platform/windows/tests/test_app.py [test_print_document_honors_selected_page_range]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_edit_document_properties]; platform/windows/plain_open_pdf/gui/views/dialogs/properties_dialog.py [DocumentPropertiesDialog]; platform/windows/plain_open_pdf/application/document/session.py [record_history_position]; platform/windows/plain_open_pdf/domains/document/pages/history.py [ScrollState]; platform/windows/tests/test_page_history.py [test_go_back_restores_the_position_not_just_the_page]; platform/windows/plain_open_pdf/config/crash_reporting.py [install_crash_handlers]; platform/windows/plain_open_pdf/gui/views/dialogs/crash_dialog.py [QtCrashNotifier]; platform/windows/tests/test_crash_reporting.py; platform/windows/plain_open_pdf/gui/views/menus/help/about_plain_open_pdf.py [show_about_plain_open_pdf_dialog]; platform/windows/tests/test_app.py [test_file_menu_has_exit_and_help_menu_has_about]; platform/windows/plain_open_pdf/gui/views/root_window/persistence.py [_persist_pane_visibility_settings]; platform/windows/tests/test_app.py [test_pane_visibility_persists_between_windows]; platform/windows/plain_open_pdf/gui/views/menus/file_menu.py [add_file_menu_actions]; platform/windows/plain_open_pdf/gui/views/menus/help/help_menu.py [populate_help_menu] -->

## Your Data Files

The `data/` and `logs/` paths below are relative to
`%LOCALAPPDATA%\plain-open-pdf` for the [Windows installer](#windows-storage).
Linux (in development) uses the folders in
[Linux and macOS Storage](#linux-and-macos-storage), with the same log file
names and no `document-passwords.json`. macOS keeps only what
that section lists.

| Path or Output | Purpose | When Created or Updated |
| --- | --- | --- |
| `data/ui-state.json` | Stores appearance, pane visibility, mouse mode, and pane layout. | Updated when you change a preference and, on Windows from version 1.6.0, when you close the window. |
| `data/reading-positions/` | Stores each PDF's last page and, on Windows from version 1.6.0 and in Linux development builds, its zoom. | Closing a tab or quitting saves both. Page one clears the saved page. Actual Size clears the saved zoom. |
| `data/document-passwords.json` | Stores remembered PDF password entries as protected strings when platform support is available. | Updated after a password is remembered, moved by a rename, or removed. |
| `data/ocr-cache/*.json` | Caches OCR text and word boxes per source document so results survive reopening. | Written after an OCR run, and read when a document is opened. |
| `logs/Plain_Open_PDF.log` | Main rotating application log file. | Created on app startup when logging is configured. |
| `logs/Plain_Open_PDF.1.log`, `logs/Plain_Open_PDF.2.log`, `logs/Plain_Open_PDF.3.log` | Rotated backup logs beside the main log. | Created when the main log rolls over. |
| `path/you/opened.pdf` | The current source PDF. | Updated by `Save`, including edits that require a full in-place rewrite instead of an incremental append. |
| `path/you/choose.pdf` | A saved copy of the active document, or the renamed document. | Created or replaced by `Save As` or `Rename File`. |
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/root_window/window.py [_PANE_SETTINGS_PATH]; platform/windows/plain_open_pdf/adapters/persistence/preferences.py [UiPreferencesStore]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_DOCUMENT_PASSWORDS_PATH]; platform/windows/plain_open_pdf/adapters/persistence/passwords.py [DocumentPasswordStore]; platform/windows/plain_open_pdf/adapters/persistence/protected_data.py [protect_string]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_OCR_CACHE_DIRECTORY]; platform/windows/plain_open_pdf/adapters/ocr/cache.py [OcrCache]; platform/windows/tests/test_app.py [test_open_document_loads_cached_ocr_results_without_backend]; platform/windows/plain_open_pdf/main.py [main]; platform/windows/plain_open_pdf/config/logging/log_config.py [configure_logging]; platform/windows/plain_open_pdf/config/logging/log_config.py [_rotating_handler_factory]; platform/windows/plain_open_pdf/application/document/session.py [save]; platform/windows/plain_open_pdf/adapters/document/engine/lifecycle.py [save_document_in_place]; platform/windows/plain_open_pdf/application/document/session.py [save_as]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_save_as]; platform/windows/plain_open_pdf/application/document/rename.py [DocumentFileRenamer] -->

## Troubleshooting

| Symptom | Likely Cause | Resolution |
| --- | --- | --- |
| A PDF does not open and you are prompted for a password. | The PDF is encrypted. | Enter the correct password. If the first password is wrong, Plain Open PDF prompts again. If you cancel the prompt, the file is not opened. |
| Windows asks for a PDF's password every time. | From version 1.2.0, `Remember Passwords` is off by default. | Turn it on in `File > Settings...` from version 1.6.0 or in the File menu in earlier builds. Open the PDF and enter its password once. |
| A PDF opens on page one instead of the page you last read. | The file may have moved, or you may be using an earlier version. | On Windows, check for version 1.4.2 or later under `Help > About PlainOpenPDF`. Close the tab on the page you want, then reopen the PDF from the same folder with the same name. |
| `Ctrl+F` does not show the search bar. | The shortcut failed in older Windows and Linux builds. | On Windows, update to 1.4.2 or later. Press `Ctrl+F` or choose `Edit > Find`. |
| A link in a PDF does not open. | On desktop, a regular click only follows links within the PDF. Windows also blocks links to programs, scripts and files on other network shares. | Hold `Ctrl` (`Control` on Mac) until you release the mouse button. If asked, check the address or file path before you agree. |
| `Remove Content` warns that something is still in the file. | An image is only partly inside the region and could not be edited, or another page still shows the same image or graphic. | Select all of the image, on every page that shows it, and use `Remove Content` again before saving. |
| A remembered password stops working. | The stored password entry is invalid or outdated. | Re-enter the password when prompted. The app forgets invalid remembered passwords and stores the new one after a successful open. |
| Linux or macOS asks for a PDF's password every time. | The desktop keyring (Linux) or Keychain (macOS) is locked, unavailable, or denied access. On macOS, `File > Remember Passwords` is also off until you turn it on. | Unlock the keyring, or allow Keychain access when macOS asks. Without it, enter the password each time; nothing is saved to a file instead. |
| The OCR actions are greyed out. | The document has unsaved changes or an OCR run is already in progress. | Save the document, or wait for the running OCR job. On Windows, from version 1.3.0, OCR is built in and needs no setup; versions 1.2.0 and earlier did not include it. On Linux (in development), OCR is built in too. On macOS, OCR is built in and is in the `Tools` menu. |
| OCR text has mistakes or is missing. | On Windows, the built-in engine reads printed English. It does less well on noisy or low-resolution scans, very small print, tables and forms, photographed pages, and upside-down pages, and it does not read handwriting or other languages. | Scan at 300 dpi with the page upright. Text found by an earlier version or by Tesseract is recognized again the next time you run OCR. |
| `Replace Text...` reports that no editable text was found. | The edit selection does not cover a single editable text span, for example because the page region is an image. | Reselect a tighter rectangle over real text, or use `Remove Content` instead. |
| The `Move page up` or `Move page down` button is greyed out. | The selected page is already the first or the last page of the document. | Select a different page in the thumbnails pane. |
| `Save` is disabled or cannot complete. | Either there are no unsaved changes, or the source file cannot be rewritten successfully. | Retry `File > Save`. If the save still fails, use `File > Save As` to write a copy to a new file. |
| `Rename File` reports that cleanup was incomplete. | The document was written under its new name, but the old file could not be removed. | Delete the leftover source file manually. The renamed document stays open and valid. |
| Closing the tab or window appears to do nothing. | A close was cancelled because unsaved changes were not resolved. | In the `Unsaved Changes` prompt, choose `Save`, `Discard`, or `Cancel`. `Cancel` keeps the document open. |
| Printing sends the wrong pages. | The print dialog honors the selected print range. | Reopen `File > Print` and confirm whether the dialog is set to all pages, the current page, or a page range. |
| Search shows no results. | The query is not present in the current in-memory document state. | Refine the query or confirm that the text still exists after edits such as page deletion. Plain Open PDF searches the current in-memory document, not an old on-disk copy. |
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/root_window/window.py [_open_document]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_prompt_for_document_password]; platform/windows/tests/test_app.py [test_open_document_prompts_for_password_and_retries_until_success]; platform/windows/tests/test_app.py [test_open_document_returns_when_password_prompt_is_cancelled]; platform/windows/plain_open_pdf/gui/views/root_window/persistence.py [_recall_document_password]; platform/windows/plain_open_pdf/gui/views/root_window/persistence.py [_forget_document_password]; platform/windows/tests/test_app.py [test_invalid_remembered_password_is_forgotten_and_replaced]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_refresh_actions]; platform/windows/plain_open_pdf/main.py [_default_ocr_unavailable_message]; platform/windows/tests/test_app.py [test_ocr_action_shows_tesseract_setup_guidance_when_backend_missing]; platform/windows/plain_open_pdf/gui/views/workflows/text_editing.py [_replace_selected_text]; platform/windows/plain_open_pdf/application/document/session.py [span_for_rectangles]; platform/windows/plain_open_pdf/application/document/session.py [can_save]; platform/windows/plain_open_pdf/application/document/session.py [save]; platform/windows/plain_open_pdf/adapters/document/engine/lifecycle.py [save_document_in_place]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_save_as]; platform/windows/plain_open_pdf/gui/views/workflows/file_rename.py [_perform_file_rename]; platform/windows/plain_open_pdf/application/document/rename.py [DocumentFileRenamer]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_confirm_unsaved_changes]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [closeEvent]; platform/windows/tests/test_app.py [test_close_event_cancel_keeps_unsaved_document_open]; platform/windows/plain_open_pdf/gui/views/workflows/printing.py [_selected_print_page_indexes]; platform/windows/tests/test_app.py [test_print_document_honors_selected_page_range]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_update_search_bar_state]; platform/windows/tests/test_app.py [test_dirty_document_search_uses_in_memory_state]; platform/linux/plain_open_pdf/adapters/persistence/passwords.py [DocumentPasswordStore]; platform/windows/plain_open_pdf/adapters/ocr/tesseract.py [tesseract_setup_message]; platform/windows/plain_open_pdf/gui/views/root_window/navigation/page_links.py [_open_other_linked_file]; platform/windows/plain_open_pdf/gui/views/workflows/text_editing.py [redaction_warning] -->

## FAQ

**Can I open a PDF directly from the command line?**

Yes. On Windows, use the PowerShell example in
[Starting the Program](#starting-the-program). On Linux, use
`plain-open-pdf path/to/file.pdf`. On macOS, open PDFs from the app,
Finder or the Dock.
<!-- Verified from: platform/windows/pyproject.toml [project.scripts]; platform/windows/plain_open_pdf/main.py [build_argument_parser] -->

**Can I run more than one main window at the same time?**

Plain Open PDF is designed around a single primary UI process. Later launches
activate the existing window and can forward another PDF to that running
instance.
<!-- Verified from: platform/windows/plain_open_pdf/adapters/runtime/single_instance.py [SingleInstanceCoordinator]; platform/windows/tests/test_main.py [test_single_instance_coordinator_forwards_pdf_path] -->

**Does Plain Open PDF remember my layout choices?**

Yes. Pane visibility, text-selection mode, and side-pane placement are persisted
between launches in `data/ui-state.json` on Windows, or in `ui-state.json` in
the settings folder on Linux (in development). The macOS app
has no panes to place and keeps only the `Remember Passwords` choice.
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/root_window/persistence.py [_persist_pane_visibility_settings]; platform/windows/tests/test_app.py [test_pane_visibility_persists_between_windows]; platform/windows/tests/test_app.py [test_mouse_mode_persists_between_windows] -->

**Does Plain Open PDF remember PDF passwords?**

Yes. On Windows from version 1.2.0, turn on `Remember Passwords` to save new
passwords. Use `Forget Saved Passwords...` to delete them all. Both controls
are in `File > Settings...` from version 1.6.0 and in the File menu in earlier
builds. Version 1.1.2 and earlier saved the password whenever a protected
PDF opened. Remembered passwords are stored as protected
values in `data/document-passwords.json`. If the platform protection helper is
unavailable, remembered passwords are not available. On Linux (in development),
they are stored in the desktop keyring through Secret Service, and on macOS in
Keychain, only while `File > Remember Passwords` is turned on; neither writes a
password file. If the keyring or Keychain cannot be used, the app asks for the
password each time. On Linux, `File > Forget Saved Passwords...` removes the
app's entries from the keyring.
<!-- Verified from: platform/windows/plain_open_pdf/adapters/persistence/protected_data.py [protect_string]; platform/windows/plain_open_pdf/gui/views/root_window/persistence.py [_remember_document_password]; platform/windows/plain_open_pdf/adapters/persistence/passwords.py [DocumentPasswordStore]; platform/linux/plain_open_pdf/adapters/persistence/passwords.py [DocumentPasswordStore]; platform/linux/plain_open_pdf/gui/views/root_window/persistence.py [_remember_document_password]; platform/mac_os/PlainOpenPDF/App/PasswordStore.swift [KeychainPasswordStore, AppSettings] -->

**Can I save over the original PDF?**

Yes, when there are unsaved changes and the PDF was opened from disk. Plain Open
PDF writes the whole document to a temporary file and then replaces the
original, keeping a backup until the replacement succeeds.
<!-- Verified from: platform/windows/plain_open_pdf/application/document/session.py [can_save]; platform/windows/plain_open_pdf/application/document/session.py [save]; platform/windows/plain_open_pdf/adapters/document/engine/lifecycle.py [save_document_in_place] -->

**What is the difference between `Save As` and `Rename File`?**

`Save As` writes a copy and leaves the original file in place. `Rename File`
writes the document under the new name and then removes the original, moving any
remembered password with it.
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/root_window/window.py [_save_as]; platform/windows/plain_open_pdf/gui/views/workflows/file_rename.py [_perform_file_rename]; platform/windows/tests/test_app.py [test_rename_file_replaces_old_path] -->

**Do OCR results survive closing the document?**

Yes. Results are cached per source file under `data/ocr-cache/` on Windows, or
in the `ocr` cache folder on Linux (in development) and macOS, and reloaded
when the document is opened again, even without an OCR backend installed. On
Windows, from version 1.3.0, only results from the built-in engine's current
model are reloaded; run OCR again for a document recognized by an earlier
version.
<!-- Verified from: platform/windows/plain_open_pdf/adapters/ocr/cache.py [OcrCache]; platform/windows/tests/test_app.py [test_open_document_loads_cached_ocr_results_without_backend]; platform/linux/plain_open_pdf/gui/views/root_window/window.py [_OCR_CACHE_DIRECTORY] -->

## Feedback

Send bug reports and feature requests to
[feedback@plaintxtoffice.com](mailto:feedback@plaintxtoffice.com), through the
[feedback form](https://plaintxtoffice.com/feedback/), or in
[GitHub Issues](https://github.com/PlainTxtOffice/plain-open-pdf/issues).

| Platform | How to open feedback |
| --- | --- |
| Windows | Choose `Help > Send Feedback...`. From version 1.4.2, also on the start screen, in `File > Settings...`, and in the About window. |
| Linux (in development) | Choose `Help > Send Feedback...`, or use the button on the start screen, in `File > Settings...`, or in the About window. |
| macOS | Choose `Help > Send Feedback...`. After version 1.4.0, also on the start screen, in Settings, and in the About window. |
<!-- Verified from: platform/windows/plain_open_pdf/gui/views/menus/help/help_menu.py [populate_help_menu]; platform/linux/plain_open_pdf/gui/views/menus/help/help_menu.py [populate_help_menu]; platform/mac_os/PlainOpenPDF/App/Commands.swift [HelpCommands]; https://github.com/PlainTxtOffice/plain-open-pdf [has_issues, license MIT] -->

In each app, choose `Help > Send Feedback...`. `Report a Bug` and
`Request a Feature` open a draft email to that address
(<support@plaintxtoffice.com> in Windows 1.1.1 and earlier) in your email app,
with your app version and system version filled in: the Windows version, the
Linux distribution and kernel version on Linux (in development), or the macOS
version on macOS. `Open Contact Form` opens the contact page in your browser. On
Windows, from version 1.4.2, on macOS, after version 1.4.0, and on Linux (in
development), `Use the Web Form` takes its place and opens the
[feedback form](https://plaintxtoffice.com/feedback/). Nothing is sent unless
you send it.

Include your platform and, on Windows, whether you used the GitHub installer or
the Microsoft Store. Describe what you did and include any error message. If
Plain Open PDF showed its crash dialog, the dialog names the log file that holds
the details; the main log is `Plain_Open_PDF.log` in the logs folder that
[Settings and Preferences](#settings-and-preferences) and
[Linux and macOS Storage](#linux-and-macos-storage) list. The macOS app has no
crash dialog or log file. Check a log for private file names before sharing it,
and do not include private documents.
<!-- Verified from: platform/windows/plain_open_pdf/config/crash_reporting.py [crash_message, install_crash_handlers]; platform/windows/plain_open_pdf/gui/views/dialogs/crash_dialog.py [QtCrashNotifier]; platform/windows/plain_open_pdf/config/logging/log_config.py [configure_logging]; platform/windows/plain_open_pdf/gui/views/menus/help/help_menu.py [populate_help_menu]; platform/windows/plain_open_pdf/gui/views/menus/help/feedback.py [FeedbackDialog, feedback_mailto]; platform/linux/plain_open_pdf/gui/views/menus/help/feedback.py [linux_os_name]; platform/mac_os/PlainOpenPDF/App/Feedback.swift [Feedback]; platform/linux/plain_open_pdf/config/logging/log_config.py [application_log_path] -->

## Glossary

| Term | Definition |
| --- | --- |
| Menu bar | The top application menu strip, holding the `File`, `Edit`, `View`, and `Help` menus. Windows version 1.6.0 and later also have a `Tools` menu. On macOS, it is the menu bar at the top of the screen, where the **PlainOpenPDF** menu holds About and Quit. |
| Tool bar | The strip below the menu bar with the page selector, `Edit PDF`, `Fit Page`, the search bar, and the mouse-mode indicator. On Windows from version 1.3.0, `Fit Page` is a text button and the indicator is a button that switches between `Mode: Read` and `Mode: Edit PDF`. |
| Page thumbnails | The pane that lists page previews for direct navigation, with the page move buttons above it. |
| Document view | The central scrolling PDF surface. |
| Bookmarks | The pane that shows the PDF outline tree and user-created bookmarks. |
| Status bar | The strip along the bottom of the main window that shows page, zoom, search, and OCR progress. |
| Edit PDF mode | The interaction mode that lets you drag out a page rectangle for content removal or text replacement. |
| Read Mode | The normal document interaction mode, including text selection in the extracted text pane and page overlay. |
| Text span | One run of same-styled text on a page. `Replace Text...` rewrites exactly one span at a time. |
| Page history | The back and forward navigation stack, where each entry records a page and the scroll position within it. |
<!-- Verified from: README.md; platform/windows/plain_open_pdf/gui/views/menus/file_menu_bar.py [build_menu_bar]; platform/windows/plain_open_pdf/gui/views/menus/toolbars.py [build_toolbar]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_build_side_panes]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_build_document_view]; platform/windows/plain_open_pdf/gui/views/root_window/window.py [_update_status_bar]; platform/windows/plain_open_pdf/gui/views/rendering/selection.py [_enter_pdf_edit_mode]; platform/windows/plain_open_pdf/gui/views/rendering/page_surface.py [set_edit_selection_enabled]; platform/windows/plain_open_pdf/gui/views/menus/view_menu.py [add_mouse_mode_actions]; platform/windows/tests/test_app.py [test_text_selection_mode_updates_toolbar_indicator_and_page_overlay]; platform/windows/plain_open_pdf/domains/document/pages/text/spans.py; platform/windows/plain_open_pdf/application/document/session.py [text_spans]; platform/windows/plain_open_pdf/domains/document/pages/history.py [PageHistory]; platform/windows/plain_open_pdf/domains/document/pages/history.py [ScrollState] -->
