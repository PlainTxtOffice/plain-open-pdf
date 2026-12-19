import CryptoKit
import Foundation
import Security

/// Keeps the passwords of protected PDFs the user asked the app to remember.
nonisolated protocol PasswordStore: Sendable {
    func password(for url: URL) -> String?
    /// Returns whether the password was kept.
    @discardableResult func remember(_ password: String, for url: URL) -> Bool
    func forget(_ url: URL)
    /// Forgets every password; returns how many there were.
    @discardableResult func forgetAll() -> Int
}

/// Remembered passwords in the macOS Keychain, and nowhere else: when the
/// Keychain refuses, nothing is kept and the app asks for the password.
nonisolated struct KeychainPasswordStore: PasswordStore {
    /// The service name the app has used since its first port.
    static let service = "Plain Open PDF document passwords"

    private func query(account: String?) -> [String: Any] {
        var query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: Self.service,
        ]
        if let account { query[kSecAttrAccount as String] = account }
        return query
    }

    private func account(for url: URL) -> String {
        url.standardizedFileURL.path
    }

    func password(for url: URL) -> String? {
        var query = query(account: account(for: url))
        query[kSecReturnData as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        var found: CFTypeRef?
        guard SecItemCopyMatching(query as CFDictionary, &found) == errSecSuccess, let data = found as? Data
        else { return nil }
        return String(bytes: data, encoding: .utf8)
    }

    func remember(_ password: String, for url: URL) -> Bool {
        let query = query(account: account(for: url))
        let value = [kSecValueData as String: Data(password.utf8)]
        let updated = SecItemUpdate(query as CFDictionary, value as CFDictionary)
        if updated == errSecSuccess { return true }
        guard updated == errSecItemNotFound else { return false }
        let added = query.merging(value) { _, new in new }
        return SecItemAdd(added as CFDictionary, nil) == errSecSuccess
    }

    func forget(_ url: URL) {
        SecItemDelete(query(account: account(for: url)) as CFDictionary)
    }

    func forgetAll() -> Int {
        var query = query(account: nil)
        query[kSecReturnAttributes as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitAll
        var found: CFTypeRef?
        guard SecItemCopyMatching(query as CFDictionary, &found) == errSecSuccess,
            let items = found as? [[String: Any]]
        else { return 0 }
        var removed = 0
        for item in items {
            guard let account = item[kSecAttrAccount as String] as? String else { continue }
            if SecItemDelete(self.query(account: account) as CFDictionary) == errSecSuccess {
                removed += 1
            }
        }
        return removed
    }
}

/// The app's settings, shared by its windows.
@Observable
final class AppSettings {
    static let rememberPasswordsKey = "rememberPasswords"
    static let appearanceKey = "appearance"

    @ObservationIgnored private let defaults: UserDefaults
    @ObservationIgnored private let apply: @MainActor (AppAppearance) -> Void
    let passwords: any PasswordStore

    private func pageKey(for url: URL) -> String {
        let path = Data(url.standardizedFileURL.path.utf8)
        return "readingPage-" + Data(SHA256.hash(data: path)).base64EncodedString()
    }

    func readingPage(for url: URL) -> Int {
        max(0, defaults.integer(forKey: pageKey(for: url)))
    }

    func rememberPage(_ page: Int, for url: URL) {
        let key = pageKey(for: url)
        if page > 0 {
            defaults.set(page, forKey: key)
        } else {
            defaults.removeObject(forKey: key)
        }
    }

    /// Whether passwords of protected PDFs are kept in the Keychain. Off
    /// until the user turns it on.
    var rememberPasswords: Bool {
        didSet { defaults.set(rememberPasswords, forKey: Self.rememberPasswordsKey) }
    }

    /// How the app is colored: System, Light or Dark. Applied at start-up
    /// and the moment it changes.
    var appearance: AppAppearance {
        didSet {
            defaults.set(appearance.rawValue, forKey: Self.appearanceKey)
            apply(appearance)
        }
    }

    /// - `apply` recolors the app; tests pass one that only records.
    init(
        defaults: UserDefaults = .standard, passwords: any PasswordStore = KeychainPasswordStore(),
        apply: @escaping @MainActor (AppAppearance) -> Void = applyAppearance
    ) {
        self.defaults = defaults
        self.passwords = passwords
        self.apply = apply
        rememberPasswords = defaults.bool(forKey: Self.rememberPasswordsKey)
        appearance = AppAppearance(saved: defaults.string(forKey: Self.appearanceKey))
        apply(appearance)
    }
}
