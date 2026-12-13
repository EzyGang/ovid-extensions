use crate::pdf::extract_pdf_pages;
use crate::word::{extract_doc_sections, extract_docx_sections};
use crate::{CancelToken, DocumentError, DocumentLimits, Window, WindowRequest};

/// Converts a window of the pages of a PDF to Markdown.
pub(crate) fn extract_pdf(
    bytes: &[u8],
    request: WindowRequest,
    limits: &DocumentLimits,
    cancel: &CancelToken,
) -> Result<Window, DocumentError> {
    let (total, pages) = extract_pdf_pages(
        bytes,
        request.start(),
        request.take(limits.max_units),
        cancel,
    )?;

    Ok(build_units_window(&request, "Page", pages, total, limits))
}

/// Converts a window of the sections of a DOCX document to Markdown.
///
/// Each heading starts a section. The content before the first heading is the first section.
pub(crate) fn extract_docx(
    bytes: &[u8],
    request: WindowRequest,
    limits: &DocumentLimits,
    cancel: &CancelToken,
) -> Result<Window, DocumentError> {
    let sections = extract_docx_sections(bytes, limits.max_decompressed_bytes, cancel)?;

    Ok(build_sections_window(&request, sections, limits))
}

/// Converts a window of the sections of a Word 97-2003 DOC document to Markdown.
///
/// Each heading starts a section. The content before the first heading is the first section.
pub(crate) fn extract_doc(
    bytes: &[u8],
    request: WindowRequest,
    limits: &DocumentLimits,
    cancel: &CancelToken,
) -> Result<Window, DocumentError> {
    let sections = extract_doc_sections(bytes, cancel)?;

    Ok(build_sections_window(&request, sections, limits))
}

fn build_sections_window(
    request: &WindowRequest,
    sections: Vec<String>,
    limits: &DocumentLimits,
) -> Window {
    let total = sections.len();
    let selected = sections
        .into_iter()
        .skip(request.start())
        .take(request.take(limits.max_units))
        .collect();

    build_units_window(request, "Section", selected, total, limits)
}

fn build_units_window(
    request: &WindowRequest,
    unit: &str,
    bodies: Vec<String>,
    total: usize,
    limits: &DocumentLimits,
) -> Window {
    let units = bodies
        .into_iter()
        .enumerate()
        .map(|(index, body)| {
            let number = request.offset + index;
            format!("<!-- {unit} {number} of {total} -->\n\n{body}")
                .trim_end()
                .to_owned()
        })
        .collect::<Vec<_>>();

    request.fit(None, &units, "\n\n", total, limits.max_chars)
}
