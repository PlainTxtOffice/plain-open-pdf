import SwiftUI

/// Save as One Continuous Page: asks whether to trim blank space, then where
/// to put the copy, which then opens in a tab of its own.
struct ContinuousPageSaving: ViewModifier {
    var model: ReaderModel
    @Binding var choosing: Bool

    func body(content: Content) -> some View {
        content
            .fileMover(isPresented: placing, file: model.continuousCopy?.url) { result in
                if case .success(let url) = result {
                    Task { await model.placedContinuousCopy(at: url) }
                } else {
                    model.continuousCopyCancelled()
                }
            } onCancellation: {
                model.continuousCopyCancelled()
            }
            .confirmationDialog("Save as One Continuous Page", isPresented: $choosing, titleVisibility: .visible) {
                Button("Keep Blank Space") {
                    Task { await model.prepareContinuousCopy(trimmingBlankSpace: false) }
                }
                Button("Trim Blank Space") {
                    Task { await model.prepareContinuousCopy(trimmingBlankSpace: true) }
                }
                Button("Cancel", role: .cancel) {}
            } message: {
                Text(
                    "Saves a copy with the pages joined into one tall page. Trimming leaves out the blank space above and below each page, and blank pages. The original is not changed."
                )
            }
    }

    private var placing: Binding<Bool> {
        Binding(
            get: { model.continuousCopy != nil },
            set: { shown in
                if !shown { model.continuousCopyCancelled() }
            }
        )
    }
}
