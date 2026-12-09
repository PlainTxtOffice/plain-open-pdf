import Foundation
import PlainOpenPDFBridge

/// Why a call into the PDF and OCR engines failed.
nonisolated enum EngineError: Error, Equatable {
    /// The PDF is encrypted and needs a password.
    case passwordRequired
    /// The PDF is encrypted and the password given is wrong.
    case wrongPassword
    /// The document is no longer open.
    case closed
    /// The engine gave up on the document.
    case engineFault(String)
    /// Any other failure, with the engine's message.
    case failed(String)
}

/// The lowest layer over the Rust engine bridge (`engine_bridge/`): it turns
/// status codes into errors and the bridge's buffers into Swift values. Its
/// calls block, so make them off the main actor.
nonisolated enum EngineBridge {
    /// The bridge's version, such as "0.1.0".
    static var version: String {
        String(cString: pop_bridge_version())
    }

    /// The identifier of the built-in OCR model, such as "english-1".
    static func ocrModelIdentifier() throws -> String {
        try text { out, error in pop_ocr_model_id(out, error) }
    }

    /// Runs a call that reports only a status.
    static func check(_ call: (UnsafeMutablePointer<PopBuffer>) -> Int32) throws {
        var error = PopBuffer(data: nil, length: 0)
        let status = call(&error)
        let message = String(bytes: take(error), encoding: .utf8) ?? ""
        switch status {
        case POP_OK: return
        case POP_PASSWORD_REQUIRED: throw EngineError.passwordRequired
        case POP_WRONG_PASSWORD: throw EngineError.wrongPassword
        case POP_NO_DOCUMENT: throw EngineError.closed
        case POP_PANIC: throw EngineError.engineFault(message)
        default: throw EngineError.failed(message)
        }
    }

    /// Runs a call that hands back bytes.
    static func data(
        _ call: (UnsafeMutablePointer<PopBuffer>, UnsafeMutablePointer<PopBuffer>) -> Int32
    ) throws -> Data {
        var out = PopBuffer(data: nil, length: 0)
        do {
            try check { error in call(&out, error) }
        } catch {
            pop_buffer_free(out)
            throw error
        }
        return take(out)
    }

    /// Runs a call that hands back UTF-8 text.
    static func text(
        _ call: (UnsafeMutablePointer<PopBuffer>, UnsafeMutablePointer<PopBuffer>) -> Int32
    ) throws -> String {
        guard let text = String(bytes: try data(call), encoding: .utf8) else {
            throw EngineError.failed("The engine's answer is not text.")
        }
        return text
    }

    /// Runs a call that hands back JSON and decodes it.
    static func json<Value: Decodable>(
        _ type: Value.Type,
        _ call: (UnsafeMutablePointer<PopBuffer>, UnsafeMutablePointer<PopBuffer>) -> Int32
    ) throws -> Value {
        let bytes = try data(call)
        do {
            return try JSONDecoder().decode(type, from: bytes)
        } catch {
            throw EngineError.failed("The engine's answer could not be read.")
        }
    }

    /// Copies a buffer's bytes and frees it.
    static func take(_ buffer: PopBuffer) -> Data {
        guard let start = buffer.data, buffer.length > 0 else { return Data() }
        defer { pop_buffer_free(buffer) }
        return Data(bytes: start, count: buffer.length)
    }
}
