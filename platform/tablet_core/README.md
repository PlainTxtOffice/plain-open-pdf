<!-- last_updated: 2026-12-09 -->
# PlainOpenPDF for Tablets

The iPad app and the Android tablet app, in development. Neither is released
yet. Both are native apps: Swift and SwiftUI in `platform/ios/`, Kotlin and
Jetpack Compose in `platform/android/`. They share this folder's Rust code,
which wraps the project's own PDF and OCR engines in
`platform/windows/plain_open_pdf_engine/` and
`platform/windows/plain_ocr_engine/`.

## What Is Here

| Folder | Contents |
| --- | --- |
| `core/` | Document logic shared by both apps, in safe Rust |
| `ffi_c/` | The C interface the iPad app calls, with its header |
| `ffi_jni/` | The JNI interface the Android app calls |
| `scripts/` | Build scripts for the libraries and the app icons |
| `dev-docs/` | Measurements of the engines in the two apps |

## Build the Android Tablet App

You need the Rust toolchain with the `aarch64-linux-android` and
`x86_64-linux-android` targets, the Android SDK with NDK 28.2.13676358, and
JDK 17. Put the SDK's location in `platform/android/local.properties` as
`sdk.dir`. Then, from `platform/android/` in PowerShell:

```powershell
..\tablet_core\scripts\build-android.ps1
.\gradlew.bat :app:assembleDebug
```

## Build the iPad App

You need a Mac with Xcode 27.2 or later and the Rust toolchain with the
`aarch64-apple-ios` and `aarch64-apple-ios-sim` targets. Then:

```bash
bash platform/tablet_core/scripts/build-ios.sh
open platform/ios/PlainOpenPDF.xcodeproj
```

Choose your own development team in Xcode before running on a device.

## Test

```powershell
cargo test
```

Run it from this folder. The apps have their own tests: `.\gradlew.bat
:app:testDebugUnitTest` on Android, and the test action of the
`PlainOpenPDF` scheme in Xcode.

## Licence

The tablet apps and this code are under the repository's MIT licence. The
core includes the DejaVu Sans font, drawn for PDF text whose own font is not
embedded; its licence is in
[core/assets/DejaVuSans-LICENSE.txt](core/assets/DejaVuSans-LICENSE.txt). The
Android binding uses the `jni` crate (MIT or Apache-2.0).
