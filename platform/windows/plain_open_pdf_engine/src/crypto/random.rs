//! Unpredictable bytes for encryption keys, salts, and initialization
//! vectors.
//!
//! The bytes come from the operating system's random source, through the
//! `getrandom` crate: the standard library has no stable interface to that
//! source, and calling it directly needs `unsafe`, which this crate forbids.

/// `count` unpredictable bytes.
///
/// # Panics
///
/// Panics when the operating system's random source fails. Carrying on
/// would protect a document with a key an attacker could guess.
pub(crate) fn random_bytes(count: usize) -> Vec<u8> {
    let mut bytes = vec![0; count];
    if let Err(error) = getrandom::fill(&mut bytes) {
        panic!("the operating system's random source failed: {error}");
    }
    bytes
}
