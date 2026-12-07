use undoc::doc::DocParser;
use undoc::docx::DocxParser;
use undoc::render::{RenderOptions, to_markdown};
use undoc::{Document, ErrorKind};

use crate::archive::open_archive;
use crate::{CancelToken, DocumentError};

/// Converts a DOCX document to Markdown sections in document order.
///
/// The ZIP container must pass the size and compression pre-check before the parser reads it.
pub(crate) fn docx_sections(
    bytes: &[u8],
    max_decompressed_bytes: u64,
    cancel: &CancelToken,
) -> Result<Vec<String>, DocumentError> {
    cancel.checkpoint()?;
    open_archive(bytes, max_decompressed_bytes)?;
    let parsed = DocxParser::from_bytes(bytes.to_vec()).and_then(|mut parser| parser.parse());

    markdown_sections("DOCX", parsed, cancel)
}

/// Converts a Word 97-2003 DOC document to Markdown sections in document order.
pub(crate) fn doc_sections(
    bytes: &[u8],
    cancel: &CancelToken,
) -> Result<Vec<String>, DocumentError> {
    cancel.checkpoint()?;
    let parsed = DocParser::from_bytes(bytes.to_vec()).and_then(|mut parser| parser.parse());

    markdown_sections("DOC", parsed, cancel)
}

/// Renders a parsed document to Markdown and splits it before each heading. The content before
/// the first heading is the first section.
fn markdown_sections(
    name: &str,
    parsed: undoc::Result<Document>,
    cancel: &CancelToken,
) -> Result<Vec<String>, DocumentError> {
    let failure = |error: undoc::Error| match error.kind() {
        ErrorKind::Encrypted => {
            DocumentError::Encrypted(format!("The {name} document is encrypted"))
        }
        ErrorKind::UnknownFormat | ErrorKind::UnsupportedFormat => DocumentError::Unsupported(
            format!("The {name} document uses a variant that the parser does not support"),
        ),
        _ => DocumentError::Damaged(format!("The {name} document is not readable")),
    };
    let document = parsed.map_err(failure)?;
    cancel.checkpoint()?;
    let markdown =
        to_markdown(&document, &RenderOptions::default().with_images(false)).map_err(failure)?;
    cancel.checkpoint()?;

    let mut sections = Vec::new();
    let mut section = String::new();
    let mut fenced = false;
    for line in markdown.lines() {
        if line.starts_with("```") {
            fenced = !fenced;
        }
        if !fenced && is_heading(line) && !section.trim().is_empty() {
            sections.push(section.trim().to_owned());
            section.clear();
        }
        section.push_str(line);
        section.push('\n');
    }
    if !section.trim().is_empty() {
        sections.push(section.trim().to_owned());
    }

    Ok(sections)
}

fn is_heading(line: &str) -> bool {
    let level = line.bytes().take_while(|byte| *byte == b'#').count();
    (1..=6).contains(&level) && line[level..].starts_with(' ')
}
