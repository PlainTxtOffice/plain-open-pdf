# Third-party dependencies

PlainOpenPDF's MIT license covers its original code, including its PDF and OCR
engines and the OCR model, not the dependencies bundled with a compiled
distribution. Review the applicable dependency licenses before distributing a
build.

- [PySide6 and Qt](https://doc.qt.io/qtforpython-6/licenses.html) are available
  under LGPL/GPL or commercial terms, depending on the components used.
- [Keyring](https://github.com/jaraco/keyring) and
  [SecretStorage](https://github.com/mitya57/secretstorage) retain their own
  licenses.
- [DejaVu Sans](https://dejavu-fonts.github.io/License.html), copied into the
  archive from the build machine's `fonts-dejavu-core` package, is under the
  Bitstream Vera and Arev font licenses.
- The engine's Python module is built with [PyO3](https://pyo3.rs/), under the
  MIT or Apache 2.0 license.

The archive's `build-info.json` records the main dependency versions used for
that build.
