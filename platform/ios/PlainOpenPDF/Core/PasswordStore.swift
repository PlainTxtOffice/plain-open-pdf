import Foundation
import Security

/// The passwords of protected PDFs the user asked the app to remember.
/// Nothing is kept unless the user turns remembering on.
nonisolated protocol PasswordStore: Sendable {
    /// Whether the user turned remembering on. Off until they do.
    func remembering() -> Bool
    /// Turns remembering on or off. Turning it off keeps what is saved but stops using it.
    func setRemembering(_ isOn: Bool)
    /// The password saved for the file at `address`, if any.
    func password(for address: String) -> String?
    /// Saves the password that opened the file at `address`.
    func save(_ password: String, for address: String)
    /// Deletes the password saved for the file at `address`.
    func forget(_ address: String)
    /// Deletes every saved password.
    func forgetAll()
}

/// `PasswordStore` that keeps passwords in the Keychain, readable only on
/// this iPad while it is unlocked and never copied to another device. The
/// on-off setting is a plain preference. Passwords are kept by the file's
/// address; the same file reached another way asks again.
nonisolated struct KeychainPasswordStore: PasswordStore {
    private static let service = "com.plaintxtoffice.plainopenpdf.pdf-passwords"
    private static let setting = "remember_passwords"

    func remembering() -> Bool {
        UserDefaults.standard.bool(forKey: Self.setting)
    }

    func setRemembering(_ isOn: Bool) {
        UserDefaults.standard.set(isOn, forKey: Self.setting)
    }

    func password(for address: String) -> String? {
        var query = entry(address)
        query[kSecReturnData as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        var found: CFTypeRef?
        guard SecItemCopyMatching(query as CFDictionary, &found) == errSecSuccess, let data = found as? Data
        else { return nil }
        return String(data: data, encoding: .utf8)
    }

    func save(_ password: String, for address: String) {
        forget(address)
        var item = entry(address)
        item[kSecValueData as String] = Data(password.utf8)
        item[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        // Without the Keychain nothing is saved; the app asks again next time.
        SecItemAdd(item as CFDictionary, nil)
    }

    func forget(_ address: String) {
        SecItemDelete(entry(address) as CFDictionary)
    }

    func forgetAll() {
        let all: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: Self.service,
        ]
        SecItemDelete(all as CFDictionary)
    }

    private func entry(_ address: String) -> [String: Any] {
        [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: Self.service,
            kSecAttrAccount as String: address,
        ]
    }
}
