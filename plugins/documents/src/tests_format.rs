use crate::DocumentFormat;
use crate::test_fixtures::{archive, doc, docx, ods, pdf, xls, xlsx};

#[test]
fn sniff_detects_formats_from_the_head_and_inside_containers() {
    let head = |bytes: &[u8]| DocumentFormat::sniff(&bytes[..bytes.len().min(8192)]);

    assert_eq!(head(&pdf(&["One"])), Some(DocumentFormat::Pdf));
    assert_eq!(head(&docx("")), Some(DocumentFormat::Docx));
    assert_eq!(head(&doc(&[(0, "Text")], false)), Some(DocumentFormat::Doc));
    assert_eq!(head(&xlsx("Sheet", &[&["a"]])), Some(DocumentFormat::Xlsx));
    assert_eq!(head(&ods("Sheet", &[&["a"]])), Some(DocumentFormat::Ods));
    assert_eq!(head(&xls("Sheet", &[&["a"]])), Some(DocumentFormat::Xls));
    assert_eq!(DocumentFormat::sniff(&xlsx("Sheet", &[&["a"]])[..40]), None);
}

#[test]
fn sniff_rejects_plain_zip_containers_and_other_content() {
    let plain = archive(&[("notes/readme.txt", b"text"), ("mimetype", b"text/plain")]);
    let mut other_stream = xls("Sheet", &[&["a"]]);
    let name = other_stream
        .windows(16)
        .position(|window| {
            window
                == "Workbook"
                    .encode_utf16()
                    .flat_map(u16::to_le_bytes)
                    .collect::<Vec<_>>()
        })
        .expect("stream name");
    other_stream[name] = b'X';

    assert_eq!(DocumentFormat::sniff(&plain), None);
    assert_eq!(DocumentFormat::sniff(&other_stream), None);
    assert_eq!(DocumentFormat::sniff(&other_stream[..600]), None);
    assert_eq!(DocumentFormat::sniff(b"plain text"), None);
    assert_eq!(DocumentFormat::sniff(b""), None);
}

#[test]
fn format_names_are_lowercase_extensions() {
    let names = [
        DocumentFormat::Pdf,
        DocumentFormat::Docx,
        DocumentFormat::Doc,
        DocumentFormat::Xlsx,
        DocumentFormat::Xls,
        DocumentFormat::Ods,
    ]
    .map(DocumentFormat::name);

    assert_eq!(names, ["pdf", "docx", "doc", "xlsx", "xls", "ods"]);
}
