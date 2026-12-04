/// A document format that the documents handlers read.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum DocumentFormat {
    Pdf,
    Docx,
    Xlsx,
    Xls,
    Ods,
}

impl DocumentFormat {
    /// Detects the format from the first bytes of a file.
    ///
    /// For a ZIP container, the head must contain the local header of a `word/` or `xl/` entry, or
    /// the ODS `mimetype` entry. For an XLS file, the head must contain the first directory sector
    /// of the compound file. A ZIP container or a compound file with other entries has no format.
    pub(crate) fn sniff(head: &[u8]) -> Option<Self> {
        if head.starts_with(b"%PDF-") {
            return Some(Self::Pdf);
        }
        if head.starts_with(ZIP_ENTRY) {
            return sniff_zip(head);
        }
        if head.starts_with(COMPOUND_FILE) && compound_file_has_workbook(head) {
            return Some(Self::Xls);
        }

        None
    }

    pub(crate) fn name(self) -> &'static str {
        match self {
            Self::Pdf => "pdf",
            Self::Docx => "docx",
            Self::Xlsx => "xlsx",
            Self::Xls => "xls",
            Self::Ods => "ods",
        }
    }
}

pub(crate) const ZIP_ENTRY: &[u8] = b"PK\x03\x04";
pub(crate) const COMPOUND_FILE: &[u8] = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1";
pub(crate) const ODS_MIME_TYPE: &[u8] = b"application/vnd.oasis.opendocument.spreadsheet";

/// Reads the names of the local ZIP entry headers in `head`.
fn sniff_zip(head: &[u8]) -> Option<DocumentFormat> {
    let mut position = 0_usize;
    while let Some(found) = find(&head[position..], ZIP_ENTRY) {
        let header = position + found;
        position = header + ZIP_ENTRY.len();
        let Some(fields) = head.get(header..header + 30) else {
            break;
        };
        let name_end = header + 30 + usize::from(u16_at(fields, 26));
        let data = name_end + usize::from(u16_at(fields, 28));
        let Some(name) = head.get(header + 30..name_end) else {
            break;
        };
        if name.starts_with(b"word/") {
            return Some(DocumentFormat::Docx);
        }
        if name.starts_with(b"xl/") {
            return Some(DocumentFormat::Xlsx);
        }
        if name == b"mimetype"
            && head
                .get(data..)
                .is_some_and(|rest| rest.starts_with(ODS_MIME_TYPE))
        {
            return Some(DocumentFormat::Ods);
        }
    }

    None
}

/// Returns `true` when the first directory sector in `head` names a `Workbook` or `Book` stream.
fn compound_file_has_workbook(head: &[u8]) -> bool {
    let sector_size = 1_usize << u16_at(head, 30).min(16);
    let first_directory = u32_at(head, 48) as usize;
    let start = first_directory
        .saturating_add(1)
        .saturating_mul(sector_size);
    let Some(sector) = head.get(start..start.saturating_add(sector_size)) else {
        return false;
    };

    sector.as_chunks::<128>().0.iter().any(|entry| {
        let length = usize::from(u16_at(entry, 64)).min(64);
        let name = entry[..length]
            .as_chunks::<2>()
            .0
            .iter()
            .map(|pair| u16::from_le_bytes(*pair))
            .take_while(|unit| *unit != 0)
            .collect::<Vec<_>>();
        let name = String::from_utf16_lossy(&name);
        entry[66] == 2
            && (name.eq_ignore_ascii_case("Workbook") || name.eq_ignore_ascii_case("Book"))
    })
}

fn find(haystack: &[u8], needle: &[u8]) -> Option<usize> {
    haystack
        .windows(needle.len())
        .position(|window| window == needle)
}

fn u16_at(bytes: &[u8], offset: usize) -> u16 {
    bytes
        .get(offset..offset + 2)
        .and_then(|pair| pair.try_into().ok())
        .map_or(0, u16::from_le_bytes)
}

fn u32_at(bytes: &[u8], offset: usize) -> u32 {
    bytes
        .get(offset..offset + 4)
        .and_then(|quad| quad.try_into().ok())
        .map_or(0, u32::from_le_bytes)
}
