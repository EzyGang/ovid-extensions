use std::io::{Cursor, Write};

use zip::CompressionMethod;
use zip::write::{SimpleFileOptions, ZipWriter};

use crate::documents::{CancelToken, DocumentLimits, WindowRequest};

pub(crate) const LIMITS: DocumentLimits = DocumentLimits {
    max_units: 50,
    max_columns: 100,
    max_chars: 1_000_000,
    max_decompressed_bytes: 64 * 1024 * 1024,
};

pub(crate) fn window(offset: usize, limit: Option<usize>) -> WindowRequest {
    WindowRequest { offset, limit }
}

pub(crate) fn cancelled() -> CancelToken {
    let token = CancelToken::default();
    token.cancel();
    token
}

/// Builds a PDF with one Helvetica text line on each page.
pub(crate) fn pdf(pages: &[&str]) -> Vec<u8> {
    build_pdf(pages, false)
}

/// Builds a one-page PDF with a standard security handler that needs a user password.
pub(crate) fn encrypted_pdf() -> Vec<u8> {
    build_pdf(&["Secret"], true)
}

fn build_pdf(pages: &[&str], encrypted: bool) -> Vec<u8> {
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
pub(crate) fn archive(entries: &[(&str, &[u8])]) -> Vec<u8> {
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

/// Builds a DOCX document with the given `w:body` content.
pub(crate) fn docx(body: &str) -> Vec<u8> {
    let document = format!(
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?><w:document \
         xmlns:w=\"http://schemas.openxmlformats.org/wordprocessingml/2006/main\"><w:body>{body}\
         </w:body></w:document>"
    );
    archive(&[
        ("[Content_Types].xml", CONTENT_TYPES.as_bytes()),
        ("word/document.xml", document.as_bytes()),
    ])
}

pub(crate) fn paragraph(style: Option<&str>, text: &str) -> String {
    let properties = style.map_or(String::new(), |style| {
        format!("<w:pPr><w:pStyle w:val=\"{style}\"/></w:pPr>")
    });
    format!("<w:p>{properties}<w:r><w:t>{text}</w:t></w:r></w:p>")
}

/// Builds an XLSX workbook with one sheet of inline string cells.
pub(crate) fn xlsx(sheet: &str, rows: &[&[&str]]) -> Vec<u8> {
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
    archive(&[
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
pub(crate) fn ods(sheet: &str, rows: &[&[&str]]) -> Vec<u8> {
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
    archive(&[
        (
            "mimetype",
            b"application/vnd.oasis.opendocument.spreadsheet",
        ),
        ("META-INF/manifest.xml", ODS_MANIFEST.as_bytes()),
        ("content.xml", content.as_bytes()),
    ])
}

/// Builds a BIFF8 XLS workbook with one sheet of label cells in a version 3 compound file.
pub(crate) fn xls(sheet: &str, rows: &[&[&str]]) -> Vec<u8> {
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

    compound_file(&stream)
}

/// Builds a compound file with one `Workbook` stream of exactly 4096 bytes.
fn compound_file(stream: &[u8]) -> Vec<u8> {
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
        directory_entry("Root Entry", 5, 1, END, 0),
        directory_entry("Workbook", 2, FREE, 2, 4096),
        directory_entry("", 0, FREE, FREE, 0),
        directory_entry("", 0, FREE, FREE, 0),
    ]
    .concat();

    [header, words(&fat), directory, stream.to_vec()].concat()
}

fn directory_entry(name: &str, kind: u8, child: u32, start: u32, size: u32) -> Vec<u8> {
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
