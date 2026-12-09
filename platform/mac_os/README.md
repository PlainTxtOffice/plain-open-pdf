# PlainOpenPDF for macOS

The macOS app is a native Swift app, in development and not released. It reads,
draws, changes, and recognizes PDFs with the project's own engines, the same
ones the Windows app uses, through a small Rust bridge. It does not use
PyMuPDF, MuPDF, Tesseract, or PDFKit.

It replaces the earlier Python and Qt port, which was never released. The
version stays 0.x.y while it is tested. It has the features of the Windows
app's 1.3.0: viewing, search, text
selection, built-in text recognition, page editing, removing content for good,
text replacement, bookmarks, properties, notes, saving, and printing. The
[user manual](../../docs/USER_MANUAL.md#macos-in-development) describes its
menus and how it differs from the Windows app.

## Build From Source

On an Apple silicon Mac with Xcode 27.2 or later and rustup
(`brew install rustup`), from `platform/mac_os/`:

```sh
bash scripts/build_bridge.sh
open PlainOpenPDF.xcodeproj
```

`build_bridge.sh` compiles the Rust bridge in `engine_bridge/` and writes
`Frameworks/PlainOpenPDFBridge.xcframework`, which the app links. Run it again
after changing the bridge or the engines under `platform/windows/`. Then build
and run the `PlainOpenPDF` scheme in Xcode. The minimum system is macOS 27.2,
the only version the app has been tested on so far.

## Checks

```sh
(cd engine_bridge && cargo test && cargo clippy --all-targets && cargo fmt --check)
xcodebuild test -project PlainOpenPDF.xcodeproj -scheme PlainOpenPDF \
  -destination 'platform=macOS,arch=arm64' -skipPackagePluginValidation
```

## License

The app, the bridge, and both engines are MIT licensed; see the repository's
[LICENSE](../../LICENSE). The app has no third-party runtime dependency. The
SwiftLint build tool plug-in is used only while building and is not part of
the app.
