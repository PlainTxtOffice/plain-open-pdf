//! The recognizer model: its file format, its arithmetic, the network
//! built from them, and reading characters from the network's scores.

pub(crate) mod decode;
pub(crate) mod format;
pub(crate) mod network;
pub(crate) mod ops;

#[cfg(test)]
mod tests;
