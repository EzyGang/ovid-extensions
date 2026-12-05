use pyo3::create_exception;
use pyo3::exceptions::PyException;
use pyo3::prelude::*;
use pyo3::pybacked::PyBackedBytes;

use crate::{
    CancelToken, DocumentError, DocumentFormat, DocumentLimits, Table, Window, WindowRequest,
    read_csv, read_spreadsheet,
};

create_exception!(
    _native,
    NativeDocumentError,
    PyException,
    "An expected documents failure. The arguments are the kind and the message."
);

#[pyclass(frozen, name = "CancelToken")]
struct NativeCancelToken {
    inner: CancelToken,
}

/// The bytes of one document, the window that one read selects, and the limits.
#[pyclass(frozen, skip_from_py_object, name = "DocumentRequest")]
struct NativeDocumentRequest {
    data: PyBackedBytes,
    window: WindowRequest,
    limits: DocumentLimits,
}

#[pyclass(frozen, skip_from_py_object, get_all)]
struct NativeDocumentWindow {
    text: String,
    offset: usize,
    next_offset: Option<usize>,
    total: usize,
    truncated: bool,
}

#[pyclass(frozen, skip_from_py_object, get_all)]
struct NativeDocumentTable {
    text: String,
    offset: usize,
    next_offset: Option<usize>,
    total: usize,
    truncated: bool,
    format: &'static str,
    sheets: Vec<String>,
    sheet: Option<String>,
    encoding: Option<&'static str>,
    total_columns: usize,
    columns_truncated: bool,
}

#[pymethods]
impl NativeCancelToken {
    #[new]
    fn new() -> Self {
        Self {
            inner: CancelToken::default(),
        }
    }

    fn cancel(&self) {
        self.inner.cancel();
    }
}

#[pymethods]
impl NativeDocumentRequest {
    #[new]
    #[pyo3(signature = (data, *, offset, limit, max_units, max_columns, max_chars, max_decompressed_bytes))]
    fn new(
        data: PyBackedBytes,
        offset: usize,
        limit: Option<usize>,
        max_units: usize,
        max_columns: usize,
        max_chars: usize,
        max_decompressed_bytes: u64,
    ) -> Self {
        Self {
            data,
            window: WindowRequest { offset, limit },
            limits: DocumentLimits {
                max_units,
                max_columns,
                max_chars,
                max_decompressed_bytes,
            },
        }
    }
}

#[pyfunction]
fn sniff_format(head: &[u8]) -> Option<&'static str> {
    DocumentFormat::sniff(head).map(DocumentFormat::name)
}

/// Declares a PyO3 function with the same name that renders a window of pages or sections with
/// the documents function `$operation`.
macro_rules! window_function {
    ($name:ident, $operation:path) => {
        #[pyfunction]
        fn $name(
            py: Python<'_>,
            request: PyRef<'_, NativeDocumentRequest>,
            cancel: PyRef<'_, NativeCancelToken>,
        ) -> PyResult<NativeDocumentWindow> {
            request.run(py, &cancel, $operation)
        }
    };
}

window_function!(extract_pdf, crate::extract_pdf);
window_function!(extract_docx, crate::extract_docx);
window_function!(extract_doc, crate::extract_doc);

#[pyfunction(name = "read_spreadsheet")]
#[pyo3(signature = (request, sheet, cancel))]
fn py_read_spreadsheet(
    py: Python<'_>,
    request: PyRef<'_, NativeDocumentRequest>,
    sheet: Option<String>,
    cancel: PyRef<'_, NativeCancelToken>,
) -> PyResult<NativeDocumentTable> {
    request.run(py, &cancel, |bytes, window, limits, token| {
        read_spreadsheet(bytes, sheet.as_deref(), window, limits, token)
    })
}

#[pyfunction(name = "read_csv")]
fn py_read_csv(
    py: Python<'_>,
    request: PyRef<'_, NativeDocumentRequest>,
    delimiter: u8,
    cancel: PyRef<'_, NativeCancelToken>,
) -> PyResult<NativeDocumentTable> {
    request.run(py, &cancel, |bytes, window, limits, token| {
        read_csv(bytes, delimiter, window, limits, token)
    })
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<NativeCancelToken>()?;
    module.add_class::<NativeDocumentRequest>()?;
    module.add_class::<NativeDocumentWindow>()?;
    module.add_class::<NativeDocumentTable>()?;
    module.add_function(wrap_pyfunction!(sniff_format, module)?)?;
    module.add_function(wrap_pyfunction!(extract_pdf, module)?)?;
    module.add_function(wrap_pyfunction!(extract_docx, module)?)?;
    module.add_function(wrap_pyfunction!(extract_doc, module)?)?;
    module.add_function(wrap_pyfunction!(py_read_spreadsheet, module)?)?;
    module.add_function(wrap_pyfunction!(py_read_csv, module)?)?;
    module.add(
        "NativeDocumentError",
        module.py().get_type::<NativeDocumentError>(),
    )
}

impl NativeDocumentRequest {
    /// Runs `operation` without the GIL and converts an expected failure to
    /// `NativeDocumentError`.
    fn run<T, U, F>(&self, py: Python<'_>, cancel: &NativeCancelToken, operation: F) -> PyResult<U>
    where
        F: FnOnce(&[u8], WindowRequest, &DocumentLimits, &CancelToken) -> Result<T, DocumentError>
            + Send,
        T: Send,
        U: From<T>,
    {
        let (bytes, window, limits) = (&*self.data, self.window, self.limits);
        let token = cancel.inner.clone();
        py.detach(move || operation(bytes, window, &limits, &token))
            .map(U::from)
            .map_err(|error| {
                NativeDocumentError::new_err((error.kind(), error.message().to_owned()))
            })
    }
}

impl From<Window> for NativeDocumentWindow {
    fn from(window: Window) -> Self {
        Self {
            text: window.text,
            offset: window.offset,
            next_offset: window.next_offset,
            total: window.total,
            truncated: window.truncated,
        }
    }
}

impl From<Table> for NativeDocumentTable {
    fn from(table: Table) -> Self {
        Self {
            text: table.window.text,
            offset: table.window.offset,
            next_offset: table.window.next_offset,
            total: table.window.total,
            truncated: table.window.truncated,
            format: table.format,
            sheets: table.sheets,
            sheet: table.sheet,
            encoding: table.encoding,
            total_columns: table.total_columns,
            columns_truncated: table.columns_truncated,
        }
    }
}
