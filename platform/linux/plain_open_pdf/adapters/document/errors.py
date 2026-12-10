"""Collect exceptions raised at PDF integration boundaries."""

import plain_open_pdf_engine

from plain_open_pdf.domains.document.errors import PasswordRequiredError

#: Exceptions raised when a PDF cannot be opened, parsed, rendered, or written.
#: Caught uniformly so every PDF I/O site reports the same failure surface.
#:
#: - `PanicException` is what a fault inside the engine is raised as. It is
#:   not an `Exception`, so without it here a PDF the engine cannot cope
#:   with would end the app instead of showing an error for that file.
PDF_IO_ERRORS = (
    RuntimeError,
    ValueError,
    OSError,
    plain_open_pdf_engine.PdfError,
    plain_open_pdf_engine.PanicException,
    PasswordRequiredError,
)
