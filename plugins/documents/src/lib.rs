mod archive;
mod encoding;
mod extract;
mod format;
mod markdown;
mod pdf;
mod python;
mod table;
#[cfg(test)]
mod test_fixtures;
#[cfg(test)]
mod tests_extract;
#[cfg(test)]
mod tests_format;
#[cfg(test)]
mod tests_table;
#[cfg(test)]
mod tests_word;
mod window;
mod word;

use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};

use pyo3::prelude::*;

pub(crate) use extract::{extract_doc, extract_docx, extract_pdf};
pub(crate) use format::DocumentFormat;
pub(crate) use table::{Table, read_csv, read_spreadsheet};
pub(crate) use window::{Window, WindowRequest};

/// The bounds of one documents operation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct DocumentLimits {
    /// The maximum number of pages, sections or rows in one window.
    pub max_units: usize,
    pub max_columns: usize,
    /// The maximum number of characters in the text of one window.
    pub max_chars: usize,
    /// The maximum sum of the uncompressed sizes in a ZIP container.
    pub max_decompressed_bytes: u64,
}

/// An expected failure of a documents operation. Messages never contain document content.
#[derive(Debug, Eq, PartialEq)]
pub(crate) enum DocumentError {
    Unsupported(String),
    Damaged(String),
    Encrypted(String),
    TooLarge(String),
    NotFound(String),
    Cancelled,
}

/// A cooperative cancellation flag that the parsers check between bounded steps.
#[derive(Clone, Debug, Default)]
pub(crate) struct CancelToken(Arc<AtomicBool>);

#[pymodule(gil_used = true)]
fn _native(module: &Bound<'_, PyModule>) -> PyResult<()> {
    python::register(module)
}

impl DocumentError {
    /// Returns the `ResourceReadError` kind of the failure, or `cancelled`.
    pub(crate) fn kind(&self) -> &'static str {
        match self {
            Self::Unsupported(_) => "unsupported",
            Self::Damaged(_) => "damaged",
            Self::Encrypted(_) => "encrypted",
            Self::TooLarge(_) => "too_large",
            Self::NotFound(_) => "not_found",
            Self::Cancelled => "cancelled",
        }
    }

    pub(crate) fn message(&self) -> &str {
        match self {
            Self::Unsupported(message)
            | Self::Damaged(message)
            | Self::Encrypted(message)
            | Self::TooLarge(message)
            | Self::NotFound(message) => message,
            Self::Cancelled => "The documents operation was cancelled",
        }
    }
}

impl CancelToken {
    pub(crate) fn cancel(&self) {
        self.0.store(true, Ordering::Relaxed);
    }

    pub(crate) fn checkpoint(&self) -> Result<(), DocumentError> {
        if self.0.load(Ordering::Relaxed) {
            return Err(DocumentError::Cancelled);
        }

        Ok(())
    }
}
