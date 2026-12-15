import Foundation
import PlainOpenPDFCore

/// What the tablet core reports about itself.
nonisolated struct EngineStatus: Equatable, Sendable {
    var version: String?
    var ready: Bool
}

/// Reports whether the PDF and OCR engines work in this build.
nonisolated protocol EngineInfo: Sendable {
    /// Asks the tablet core to check itself.
    func status() async -> EngineStatus

    /// The licence notices of what is built into the core, as plain text.
    func notices() async -> String
}

/// `EngineInfo` backed by the Rust tablet core (`platform/tablet_core`), the
/// library shared with the Android tablet app. Its C functions are declared
/// in `ffi_c/include/plain_open_pdf_core.h`.
nonisolated struct NativeEngineInfo: EngineInfo {
    @concurrent
    func status() async -> EngineStatus {
        EngineStatus(
            version: String(cString: pop_core_version()),
            ready: pop_core_self_check() == 1
        )
    }

    @concurrent
    func notices() async -> String {
        String(cString: pop_core_notices())
    }
}
