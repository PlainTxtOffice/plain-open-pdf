import SwiftUI

@main
struct PlainOpenPDFApp: App {
    var body: some Scene {
        WindowGroup {
            ReaderView(model: ReaderModel(engine: NativePDFEngine(), passwords: KeychainPasswordStore()))
        }
    }
}
