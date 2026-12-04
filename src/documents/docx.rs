use quick_xml::escape::resolve_predefined_entity;
use quick_xml::events::{BytesStart, Event};
use quick_xml::{Reader, XmlVersion};

use crate::documents::archive::{open_archive, read_entry};
use crate::documents::markdown;
use crate::documents::{CancelToken, DocumentError};

/// Converts the body of a DOCX document to Markdown sections in document order.
///
/// Each heading paragraph starts a new section. Content before the first heading forms the first
/// section.
pub(crate) fn docx_sections(
    bytes: &[u8],
    max_decompressed_bytes: u64,
    cancel: &CancelToken,
) -> Result<Vec<String>, DocumentError> {
    let mut archive = open_archive(bytes, max_decompressed_bytes)?;
    let xml = read_entry(
        &mut archive,
        "word/document.xml",
        max_decompressed_bytes,
        cancel,
    )?;
    let malformed = || DocumentError::Damaged("The DOCX document XML is malformed".to_owned());
    let xml = std::str::from_utf8(&xml).map_err(|_| malformed())?;
    let mut reader = Reader::from_str(xml);
    let mut builder = DocxBuilder::default();
    loop {
        cancel.checkpoint()?;
        match reader.read_event().map_err(|_| malformed())? {
            Event::Start(element) => builder.start(&element, false),
            Event::Empty(element) => builder.start(&element, true),
            Event::End(element) => builder.end(element.local_name().as_ref()),
            Event::Text(text) => builder.text(&text),
            Event::GeneralRef(reference) => {
                let resolved = match reference.resolve_char_ref().map_err(|_| malformed())? {
                    Some(character) => character.to_string(),
                    None => resolve_predefined_entity(&reference)
                        .ok_or_else(malformed)?
                        .to_owned(),
                };
                builder.text(&resolved);
            }
            Event::Eof => return Ok(builder.finish()),
            _ => (),
        }
    }
}

#[derive(Default)]
struct DocxBuilder {
    sections: Vec<String>,
    blocks: Vec<String>,
    paragraph: String,
    style: Option<String>,
    in_text: bool,
    table_depth: usize,
    table: Vec<Vec<String>>,
}

impl DocxBuilder {
    fn start(&mut self, element: &BytesStart<'_>, empty: bool) {
        match element.local_name().as_ref() {
            "p" if !empty => {
                self.paragraph.clear();
                self.style = None;
            }
            "pStyle" => self.style = attribute(element, "val"),
            "t" => self.in_text = !empty,
            "tab" => self.paragraph.push('\t'),
            "br" | "cr" => self.paragraph.push(' '),
            "tbl" if !empty => {
                self.table_depth += 1;
                if self.table_depth == 1 {
                    self.table.clear();
                }
            }
            "tr" if self.table_depth == 1 => self.table.push(Vec::new()),
            "tc" if self.table_depth == 1 => {
                if let Some(row) = self.table.last_mut() {
                    row.push(String::new());
                }
            }
            _ => (),
        }
    }

    fn end(&mut self, name: &str) {
        match name {
            "t" => self.in_text = false,
            "p" => self.finish_paragraph(),
            "tbl" => {
                self.table_depth = self.table_depth.saturating_sub(1);
                if self.table_depth == 0 && !self.table.is_empty() {
                    self.blocks.push(markdown::table(&self.table));
                }
            }
            _ => (),
        }
    }

    fn text(&mut self, text: &str) {
        if self.in_text {
            self.paragraph.push_str(text);
        }
    }

    fn finish_paragraph(&mut self) {
        let text = self.paragraph.trim().to_owned();
        if self.table_depth > 0 {
            if let Some(cell) = self.table.last_mut().and_then(|row| row.last_mut()) {
                if !cell.is_empty() && !text.is_empty() {
                    cell.push(' ');
                }
                cell.push_str(&text);
            }
            return;
        }
        if text.is_empty() {
            return;
        }
        match self.style.as_deref().and_then(heading_level) {
            Some(level) => {
                self.push_section();
                self.blocks.push(format!("{} {text}", "#".repeat(level)));
            }
            None => self.blocks.push(text),
        }
    }

    fn push_section(&mut self) {
        if self.blocks.is_empty() {
            return;
        }
        self.sections
            .push(std::mem::take(&mut self.blocks).join("\n\n"));
    }

    fn finish(mut self) -> Vec<String> {
        self.push_section();
        self.sections
    }
}

fn attribute(element: &BytesStart<'_>, name: &str) -> Option<String> {
    element
        .attributes()
        .flatten()
        .find(|attribute| attribute.key.local_name().as_ref() == name)
        .and_then(|attribute| attribute.normalized_value(XmlVersion::Implicit1_0).ok())
        .map(|value| value.into_owned())
}

fn heading_level(style: &str) -> Option<usize> {
    let lower = style.to_ascii_lowercase();
    if lower == "title" {
        return Some(1);
    }
    let level = lower
        .strip_prefix("heading")?
        .trim()
        .parse::<usize>()
        .ok()?;

    (1..=6).contains(&level).then_some(level)
}
