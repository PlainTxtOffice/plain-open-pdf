import Foundation
import Testing

@testable import PlainOpenPDF

/// The feedback email draft carries only its subject and the device summary.
struct FeedbackTests {
    private static let summary = "PlainOpenPDF 0.1.0 (1)\niPadOS 18.0\niPad16,6"

    @Test func deviceSummaryHasThreeLines() {
        let summary = Feedback.deviceSummary(
            Feedback.Device(
                version: "0.1.0", build: "1", systemName: "iPadOS", systemVersion: "18.0", model: "iPad16,6"
            ))
        #expect(summary == Self.summary)
    }

    @Test func emailBodyLeavesRoomAboveTheSummary() {
        #expect(Feedback.emailBody(deviceSummary: "S") == "\n\nS")
    }

    @Test func subjectsNameTheAppAndPlatform() {
        #expect(Feedback.subject(for: .bugReport) == "PlainOpenPDF bug report (iPad)")
        #expect(Feedback.subject(for: .featureRequest) == "PlainOpenPDF feature request (iPad)")
    }

    @Test func emailDraftCarriesOnlySubjectAndSummary() throws {
        let url = try #require(Feedback.emailURL(kind: .bugReport, deviceSummary: Self.summary))
        let components = try #require(URLComponents(url: url, resolvingAgainstBaseURL: false))
        #expect(components.scheme == "mailto")
        #expect(components.path == "feedback@plaintxtoffice.com")
        let items = Dictionary(uniqueKeysWithValues: (components.queryItems ?? []).map { ($0.name, $0.value ?? "") })
        #expect(items.count == 2)
        #expect(items["subject"] == "PlainOpenPDF bug report (iPad)")
        #expect(items["body"] == "\n\n" + Self.summary)
    }

    @Test func linksPointAtTheAppsOwnPages() {
        #expect(Feedback.privacyPolicy == "https://plaintxtoffice.com/apps/plain-open-pdf/privacy/")
        #expect(Feedback.terms == "https://plaintxtoffice.com/apps/plain-open-pdf/terms/")
        #expect(Feedback.webForm == "https://plaintxtoffice.com/feedback/")
        #expect(Feedback.website == "https://plaintxtoffice.com/apps/plain-open-pdf/")
        #expect(
            Feedback.userManual
                == "https://github.com/PlainTxtOffice/plain-open-pdf/blob/main/docs/USER_MANUAL.md")
    }

    @Test func everyLinkIsAValidWebAddress() {
        let links = [
            Feedback.webForm, Feedback.website, Feedback.privacyPolicy, Feedback.terms, Feedback.userManual,
        ]
        for link in links {
            #expect(URL(string: link)?.scheme == "https")
        }
    }

    @Test func versionTextShowsVersionAndBuild() {
        #expect(Feedback.versionText(version: "0.1.0", build: "7") == "0.1.0 (7)")
        #expect(Feedback.versionText(version: "0.1.0", build: "") == "0.1.0")
    }

    @Test func noticesAreCutIntoBlocksThatKeepEveryLine() {
        let text = (1...95).map { "line \($0)" }.joined(separator: "\n") + "\n"
        let blocks = Feedback.noticeBlocks(text)
        #expect(blocks.count == 3)
        #expect(blocks.joined(separator: "\n") + "\n" == text)
    }

    @Test func theCoreHandsOutItsLicenceNotices() async {
        let notices = await NativeEngineInfo().notices()
        #expect(notices.hasPrefix("PlainOpenPDF Licence Notices"))
        #expect(notices.contains("DejaVu Sans"))
    }
}
