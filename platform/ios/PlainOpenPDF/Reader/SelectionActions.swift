import SwiftUI
import UIKit

/// The bar shown while text is selected, to copy it or replace it, and the
/// field where the replacement is typed.
struct SelectionActions: ViewModifier {
    var model: ReaderModel
    @State private var typed = ""

    func body(content: Content) -> some View {
        content
            .safeAreaInset(edge: .bottom, spacing: 0) {
                if model.phase == .ready, let selection = model.selection {
                    HStack(spacing: 12) {
                        Spacer()
                        Button("Cancel") { model.clearSelection() }
                            .buttonStyle(.bordered)
                        Button("Replace Text\u{2026}") {
                            Task { await model.beginReplacingSelection() }
                        }
                        .buttonStyle(.bordered)
                        .accessibilityIdentifier("replaceSelection")
                        Button("Copy") {
                            UIPasteboard.general.string = selection.text
                            model.clearSelection()
                        }
                        .buttonStyle(.borderedProminent)
                        .accessibilityIdentifier("copySelection")
                    }
                    .padding(.horizontal, 16)
                    .padding(.vertical, 8)
                    .background(.bar)
                }
            }
            .alert("Replace Text", isPresented: replacing) {
                TextField("New text", text: $typed)
                    .accessibilityIdentifier("replacementText")
                Button("Replace") {
                    let text = typed
                    if let request = model.replacement {
                        Task { await model.replaceText(request, with: text) }
                    }
                }
                Button("Cancel", role: .cancel) { model.cancelReplacement() }
            } message: {
                Text("The new text stays on one line and is made smaller if it is longer. Leave it empty to remove the text.")
            }
            .onChange(of: model.replacement) { _, request in
                if let request { typed = request.original }
            }
    }

    /// Shown while a replacement is asked for. Closing it any other way
    /// than its buttons cancels the replacement.
    private var replacing: Binding<Bool> {
        Binding(
            get: { model.replacement != nil },
            set: { shown in
                if !shown, model.replacement != nil { model.cancelReplacement() }
            }
        )
    }
}
