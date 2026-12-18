use std::io::{Cursor, Write};

use zip::CompressionMethod;
use zip::write::{SimpleFileOptions, ZipWriter};

use crate::{CancelToken, DocumentLimits, WindowRequest};

pub(crate) const LIMITS: DocumentLimits = DocumentLimits {
    max_units: 50,
    max_columns: 100,
    max_chars: 1_000_000,
    max_decompressed_bytes: 64 * 1024 * 1024,
};

pub(crate) fn build_window_request(offset: usize, limit: Option<usize>) -> WindowRequest {
    WindowRequest { offset, limit }
}

pub(crate) fn create_cancelled_token() -> CancelToken {
    let token = CancelToken::default();
    token.cancel();
    token
}

/// Builds a PDF with one Helvetica text line on each page.
pub(crate) fn build_pdf(pages: &[&str]) -> Vec<u8> {
    encode_pdf(pages, false)
}

/// Builds a one-page PDF with a standard security handler that needs a user password.
pub(crate) fn build_encrypted_pdf() -> Vec<u8> {
    encode_pdf(&["Secret"], true)
}

fn encode_pdf(pages: &[&str], encrypted: bool) -> Vec<u8> {
    let kids = (0..pages.len())
        .map(|index| format!("{} 0 R", 4 + index * 2))
        .collect::<Vec<_>>()
        .join(" ");
    let mut objects = vec![
        "<< /Type /Catalog /Pages 2 0 R >>".to_owned(),
        format!("<< /Type /Pages /Kids [{kids}] /Count {} >>", pages.len()),
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>".to_owned(),
    ];
    for (index, text) in pages.iter().enumerate() {
        let stream = format!("BT /F1 12 Tf 72 720 Td ({text}) Tj ET");
        objects.push(format!(
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R \
             >> >> /Contents {} 0 R >>",
            5 + index * 2
        ));
        objects.push(format!(
            "<< /Length {} >>\nstream\n{stream}\nendstream",
            stream.len()
        ));
    }
    let mut trailer = String::new();
    if encrypted {
        objects.push("<< /Filter /Standard /V 1 /R 2 /O <00> /U <00> /P -4 >>".to_owned());
        trailer = format!("/Encrypt {} 0 R /ID [<00> <00>] ", objects.len());
    }

    let mut bytes = b"%PDF-1.4\n".to_vec();
    let mut offsets = Vec::new();
    for (index, object) in objects.iter().enumerate() {
        offsets.push(bytes.len());
        bytes.extend_from_slice(format!("{} 0 obj\n{object}\nendobj\n", index + 1).as_bytes());
    }
    let xref = bytes.len();
    bytes.extend_from_slice(
        format!("xref\n0 {}\n0000000000 65535 f \n", objects.len() + 1).as_bytes(),
    );
    for offset in offsets {
        bytes.extend_from_slice(format!("{offset:010} 00000 n \n").as_bytes());
    }
    bytes.extend_from_slice(
        format!(
            "trailer\n<< /Size {} /Root 1 0 R {trailer}>>\nstartxref\n{xref}\n%%EOF\n",
            objects.len() + 1
        )
        .as_bytes(),
    );
    bytes
}

/// Builds a ZIP container. The `mimetype` entry is stored, and the other entries are deflated.
pub(crate) fn build_archive(entries: &[(&str, &[u8])]) -> Vec<u8> {
    let mut writer = ZipWriter::new(Cursor::new(Vec::new()));
    for (name, contents) in entries {
        let method = if *name == "mimetype" {
            CompressionMethod::Stored
        } else {
            CompressionMethod::Deflated
        };
        let options = SimpleFileOptions::default().compression_method(method);
        writer.start_file(*name, options).expect("start entry");
        writer.write_all(contents).expect("write entry");
    }
    writer.finish().expect("finish archive").into_inner()
}

/// Builds a DOCX document with the given `w:body` content, two heading styles and two lists.
///
/// `Heading1` has an outline level and `Heading2` has none, as LibreOffice writes it. Both are
/// headings. List 1 is bulleted and list 2 is numbered.
pub(crate) fn build_docx(body: &str) -> Vec<u8> {
    let document = format!("<w:document xmlns:w=\"{WORD}\"><w:body>{body}</w:body></w:document>");
    let styles = format!(
        "<w:styles xmlns:w=\"{WORD}\"><w:style w:type=\"paragraph\" w:styleId=\"Heading1\"><w:name \
         w:val=\"heading 1\"/><w:pPr><w:outlineLvl w:val=\"0\"/></w:pPr></w:style><w:style \
         w:type=\"paragraph\" w:styleId=\"Heading2\"><w:name w:val=\"heading 2\"/></w:style>\
         </w:styles>"
    );
    let numbering = format!(
        "<w:numbering xmlns:w=\"{WORD}\"><w:abstractNum w:abstractNumId=\"0\"><w:lvl w:ilvl=\"0\">\
         <w:start w:val=\"1\"/><w:numFmt w:val=\"bullet\"/><w:lvlText w:val=\"*\"/></w:lvl>\
         </w:abstractNum><w:abstractNum w:abstractNumId=\"1\"><w:lvl w:ilvl=\"0\"><w:start \
         w:val=\"1\"/><w:numFmt w:val=\"decimal\"/><w:lvlText w:val=\"%1.\"/></w:lvl>\
         </w:abstractNum><w:num w:numId=\"1\"><w:abstractNumId w:val=\"0\"/></w:num><w:num \
         w:numId=\"2\"><w:abstractNumId w:val=\"1\"/></w:num></w:numbering>"
    );
    build_archive(&[
        ("[Content_Types].xml", CONTENT_TYPES.as_bytes()),
        ("word/document.xml", document.as_bytes()),
        ("word/styles.xml", styles.as_bytes()),
        ("word/numbering.xml", numbering.as_bytes()),
    ])
}

pub(crate) fn build_paragraph(style: Option<&str>, text: &str) -> String {
    let properties = style.map_or(String::new(), |style| {
        format!("<w:pPr><w:pStyle w:val=\"{style}\"/></w:pPr>")
    });
    format!("<w:p>{properties}<w:r><w:t>{text}</w:t></w:r></w:p>")
}

/// Builds a paragraph of list `list`, 1 bulleted or 2 numbered, at the first level.
pub(crate) fn build_list_item(list: u8, text: &str) -> String {
    format!(
        "<w:p><w:pPr><w:numPr><w:ilvl w:val=\"0\"/><w:numId w:val=\"{list}\"/></w:numPr></w:pPr>\
         <w:r><w:t>{text}</w:t></w:r></w:p>"
    )
}

/// Builds a Word 97 DOC document with compressed text in one piece.
///
/// Each paragraph has a style: 0 is "Normal" and 1 is "heading 1". `encrypted` sets the
/// encryption flag of the File Information Block.
pub(crate) fn build_doc(paragraphs: &[(u16, &str)], encrypted: bool) -> Vec<u8> {
    let mut text = Vec::new();
    let mut starts = Vec::new();
    for (_, paragraph) in paragraphs {
        starts.push(text.len());
        text.extend(paragraph.bytes());
        text.push(b'\r');
    }
    let fc = |cp: usize| u32::try_from(DOC_TEXT_AT + cp).expect("file offset");
    let fkp_at = (DOC_TEXT_AT + text.len()).div_ceil(512) * 512;

    // One page of paragraph properties: the paragraph bounds, then each paragraph's style.
    let mut page = vec![0_u8; 512];
    let count = paragraphs.len();
    for (index, start) in starts.iter().chain([&text.len()]).enumerate() {
        page[index * 4..index * 4 + 4].copy_from_slice(&fc(*start).to_le_bytes());
    }
    for (index, (style, _)) in paragraphs.iter().enumerate() {
        let at = 504 - index * 4;
        page[at..at + 4].copy_from_slice(&[[0, 1], style.to_le_bytes()].concat());
        page[4 * (count + 1) + index * 13] = u8::try_from(at / 2).expect("page offset");
    }
    page[511] = u8::try_from(count).expect("paragraph count");

    // The table stream: one piece of compressed text, the paragraph property index, the styles.
    let piece = (DOC_TEXT_AT as u32 * 2) | 0x4000_0000;
    let words = |values: &[u32]| {
        values
            .iter()
            .flat_map(|value| value.to_le_bytes())
            .collect::<Vec<_>>()
    };
    let mut table = [&[0x02][..], &words(&[16, 0, text.len() as u32]), &[0, 0]].concat();
    table.extend(words(&[piece]));
    table.extend([0, 0]);
    let papx_at = table.len();
    table.extend(words(&[fc(0), fc(text.len()), (fkp_at / 512) as u32]));
    let styles_at = table.len();
    table.extend(build_doc_styles());

    // The File Information Block: identifier, version, flags, text length and table positions.
    let mut word = vec![0_u8; fkp_at + 512];
    word[0..4].copy_from_slice(&[0xec, 0xa5, 0xc1, 0x00]);
    let flags: u16 = 0x0200 | if encrypted { 0x0100 } else { 0 };
    word[0x0a..0x0c].copy_from_slice(&flags.to_le_bytes());
    word[32..34].copy_from_slice(&14_u16.to_le_bytes());
    word[62..64].copy_from_slice(&22_u16.to_le_bytes());
    word[76..80].copy_from_slice(&(text.len() as u32).to_le_bytes());
    word[152..154].copy_from_slice(&93_u16.to_le_bytes());
    for (index, at, length) in [
        (1, styles_at, table.len() - styles_at),
        (13, papx_at, 12),
        (33, 0, papx_at),
    ] {
        let pair = 154 + index * 8;
        word[pair..pair + 8].copy_from_slice(&words(&[at as u32, length as u32]));
    }
    word[DOC_TEXT_AT..DOC_TEXT_AT + text.len()].copy_from_slice(&text);
    word[fkp_at..].copy_from_slice(&page);

    let mut container =
        cfb::CompoundFile::create_with_version(cfb::Version::V3, Cursor::new(Vec::new()))
            .expect("container");
    for (name, data) in [("/WordDocument", word), ("/1Table", table)] {
        let mut stream = container.create_stream(name).expect("stream");
        stream.write_all(&data).expect("stream data");
    }
    container.flush().expect("flush container");
    container.into_inner().into_inner()
}

/// The style sheet of a DOC document: "Normal" and "heading 1".
fn build_doc_styles() -> Vec<u8> {
    let mut styles = [&18_u16.to_le_bytes()[..], &[2, 0, 10, 0], &[0; 14]].concat();
    for (identifier, name) in [(0_u16, "Normal"), (1, "heading 1")] {
        let mut style = [&identifier.to_le_bytes()[..], &[0; 8]].concat();
        style.extend((name.len() as u16).to_le_bytes());
        style.extend(name.encode_utf16().flat_map(u16::to_le_bytes));
        style.extend([0, 0]);
        styles.extend((style.len() as u16).to_le_bytes());
        styles.extend(style);
    }
    styles
}

/// Builds an XLSX workbook with one sheet of inline string cells.
pub(crate) fn build_xlsx(sheet: &str, rows: &[&[&str]]) -> Vec<u8> {
    let rows = rows
        .iter()
        .enumerate()
        .map(|(row, cells)| {
            let cells = cells
                .iter()
                .enumerate()
                .map(|(column, value)| {
                    let reference = format!("{}{}", char::from(b'A' + column as u8), row + 1);
                    format!("<c r=\"{reference}\" t=\"inlineStr\"><is><t>{value}</t></is></c>")
                })
                .collect::<String>();
            format!("<row r=\"{}\">{cells}</row>", row + 1)
        })
        .collect::<String>();
    let workbook = format!(
        "<workbook xmlns=\"{MAIN}\" xmlns:r=\"{RELATIONSHIPS}\"><sheets><sheet name=\"{sheet}\" \
         sheetId=\"1\" r:id=\"rId1\"/></sheets></workbook>"
    );
    let worksheet =
        format!("<worksheet xmlns=\"{MAIN}\"><sheetData>{rows}</sheetData></worksheet>");
    build_archive(&[
        ("[Content_Types].xml", CONTENT_TYPES.as_bytes()),
        ("_rels/.rels", ROOT_RELATIONSHIPS.as_bytes()),
        ("xl/workbook.xml", workbook.as_bytes()),
        (
            "xl/_rels/workbook.xml.rels",
            WORKBOOK_RELATIONSHIPS.as_bytes(),
        ),
        ("xl/worksheets/sheet1.xml", worksheet.as_bytes()),
    ])
}

/// Builds an ODS workbook with one sheet of string cells.
pub(crate) fn build_ods(sheet: &str, rows: &[&[&str]]) -> Vec<u8> {
    let rows = rows
        .iter()
        .map(|cells| {
            let cells = cells
                .iter()
                .map(|value| {
                    format!(
                        "<table:table-cell office:value-type=\"string\"><text:p>{value}</text:p>\
                         </table:table-cell>"
                    )
                })
                .collect::<String>();
            format!("<table:table-row>{cells}</table:table-row>")
        })
        .collect::<String>();
    let content = format!(
        "<office:document-content xmlns:office=\"{ODS_OFFICE}\" xmlns:table=\"{ODS_TABLE}\" \
         xmlns:text=\"{ODS_TEXT}\"><office:body><office:spreadsheet><table:table \
         table:name=\"{sheet}\">{rows}</table:table></office:spreadsheet></office:body>\
         </office:document-content>"
    );
    build_archive(&[
        (
            "mimetype",
            b"application/vnd.oasis.opendocument.spreadsheet",
        ),
        ("META-INF/manifest.xml", ODS_MANIFEST.as_bytes()),
        ("content.xml", content.as_bytes()),
    ])
}

/// Builds a BIFF8 XLS workbook with one sheet of label cells in a version 3 compound file.
pub(crate) fn build_xls(sheet: &str, rows: &[&[&str]]) -> Vec<u8> {
    let record = |kind: u16, data: &[u8]| {
        let length = u16::try_from(data.len()).expect("record length");
        [&kind.to_le_bytes()[..], &length.to_le_bytes(), data].concat()
    };
    let bof = |kind: u16| {
        record(
            0x0809,
            &[&[0x00, 0x06], &kind.to_le_bytes()[..], &[0; 12]].concat(),
        )
    };
    let text = |value: &str| {
        let length = u8::try_from(value.len()).expect("text length");
        [&[length, 0][..], value.as_bytes()].concat()
    };
    let globals_length = 20 + 4 + 6 + 2 + sheet.len() + 4;
    let position = u32::try_from(globals_length).expect("sheet position");
    let mut stream = [
        bof(0x0005),
        record(
            0x0085,
            &[&position.to_le_bytes()[..], &[0, 0], &text(sheet)].concat(),
        ),
        record(0x000A, &[]),
        bof(0x0010),
    ]
    .concat();
    for (row, cells) in rows.iter().enumerate() {
        for (column, value) in cells.iter().enumerate() {
            let cell = [row as u16, column as u16, 0, value.len() as u16]
                .iter()
                .flat_map(|field| field.to_le_bytes())
                .chain(std::iter::once(0))
                .chain(value.bytes())
                .collect::<Vec<_>>();
            stream.extend(record(0x0204, &cell));
        }
    }
    stream.extend(record(0x000A, &[]));
    stream.resize(4096, 0);

    build_compound_file(&stream)
}

/// Builds a compound file with one `Workbook` stream of exactly 4096 bytes.
fn build_compound_file(stream: &[u8]) -> Vec<u8> {
    let words = |values: &[u32]| {
        values
            .iter()
            .flat_map(|value| value.to_le_bytes())
            .collect::<Vec<_>>()
    };
    let mut header = [
        &b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"[..],
        &[0; 16],
        &[0x3e, 0x00, 0x03, 0x00, 0xfe, 0xff, 0x09, 0x00, 0x06, 0x00],
        &[0; 6],
        &words(&[0, 1, 1, 0, 4096, END, 0, END, 0, 0]),
    ]
    .concat();
    header.extend(words(&[FREE; 108]));
    let mut fat = vec![0xffff_fffd, END];
    fat.extend(3..10);
    fat.push(END);
    fat.resize(128, FREE);
    let directory = [
        build_directory_entry("Root Entry", 5, 1, END, 0),
        build_directory_entry("Workbook", 2, FREE, 2, 4096),
        build_directory_entry("", 0, FREE, FREE, 0),
        build_directory_entry("", 0, FREE, FREE, 0),
    ]
    .concat();

    [header, words(&fat), directory, stream.to_vec()].concat()
}

fn build_directory_entry(name: &str, kind: u8, child: u32, start: u32, size: u32) -> Vec<u8> {
    let mut entry = name
        .encode_utf16()
        .flat_map(u16::to_le_bytes)
        .collect::<Vec<_>>();
    let length = if name.is_empty() {
        0
    } else {
        entry.len() as u16 + 2
    };
    entry.resize(64, 0);
    entry.extend(length.to_le_bytes());
    entry.extend([kind, 1]);
    for link in [FREE, FREE, child] {
        entry.extend(link.to_le_bytes());
    }
    entry.resize(116, 0);
    entry.extend(start.to_le_bytes());
    entry.extend(size.to_le_bytes());
    entry.extend([0; 4]);
    entry
}

const WORD: &str = "http://schemas.openxmlformats.org/wordprocessingml/2006/main";
const DOC_TEXT_AT: usize = 1024;
const END: u32 = 0xffff_fffe;
const FREE: u32 = 0xffff_ffff;
const MAIN: &str = "http://schemas.openxmlformats.org/spreadsheetml/2006/main";
const RELATIONSHIPS: &str = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
const CONTENT_TYPES: &str = "<?xml version=\"1.0\" encoding=\"UTF-8\"?><Types \
    xmlns=\"http://schemas.openxmlformats.org/package/2006/content-types\"><Default \
    Extension=\"xml\" ContentType=\"application/xml\"/></Types>";
const ROOT_RELATIONSHIPS: &str = "<Relationships \
    xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\"><Relationship Id=\"rId1\" \
    Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument\" \
    Target=\"xl/workbook.xml\"/></Relationships>";
const WORKBOOK_RELATIONSHIPS: &str = "<Relationships \
    xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\"><Relationship Id=\"rId1\" \
    Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet\" \
    Target=\"worksheets/sheet1.xml\"/></Relationships>";
const ODS_OFFICE: &str = "urn:oasis:names:tc:opendocument:xmlns:office:1.0";
const ODS_TABLE: &str = "urn:oasis:names:tc:opendocument:xmlns:table:1.0";
const ODS_TEXT: &str = "urn:oasis:names:tc:opendocument:xmlns:text:1.0";
const ODS_MANIFEST: &str = "<manifest:manifest \
    xmlns:manifest=\"urn:oasis:names:tc:opendocument:xmlns:manifest:1.0\"><manifest:file-entry \
    manifest:full-path=\"/\" manifest:media-type=\"application/vnd.oasis.opendocument.spreadsheet\"/>\
    </manifest:manifest>";
