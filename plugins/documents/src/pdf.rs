use pdf_inspector::PdfError;

use crate::{CancelToken, DocumentError};

/// Converts `count` pages from the zero-based page `start` of a PDF to Markdown.
///
/// Returns the page count of the document and the Markdown of each selected page.
pub(crate) fn extract_pdf_pages(
    bytes: &[u8],
    start: usize,
    count: usize,
    cancel: &CancelToken,
) -> Result<(usize, Vec<String>), DocumentError> {
    let map_error = |error: PdfError| match error {
        PdfError::Encrypted => DocumentError::Encrypted("The PDF is encrypted".to_owned()),
        _ => DocumentError::Damaged("The file is not a readable PDF".to_owned()),
    };
    cancel.check_cancelled()?;
    let total = pdf_inspector::detect_pdf_mem(bytes)
        .map_err(map_error)?
        .page_count as usize;
    cancel.check_cancelled()?;
    let pages = (start.min(total)..start.saturating_add(count).min(total))
        .filter_map(|page| u32::try_from(page).ok())
        .collect::<Vec<_>>();
    if pages.is_empty() {
        return Ok((total, Vec::new()));
    }

    let extraction =
        pdf_inspector::extract_pages_markdown_mem(bytes, Some(&pages)).map_err(map_error)?;
    cancel.check_cancelled()?;

    Ok((
        total,
        extraction
            .pages
            .into_iter()
            .map(|page| page.markdown.trim().to_owned())
            .collect(),
    ))
}
