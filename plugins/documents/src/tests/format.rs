use super::fixtures::{
    build_archive, build_doc, build_docx, build_ods, build_pdf, build_xls, build_xlsx,
};
use crate::DocumentFormat;

#[test]
fn sniff_detects_formats_from_the_head_and_inside_containers() {
    let head = |bytes: &[u8]| DocumentFormat::sniff(&bytes[..bytes.len().min(8192)]);

    assert_eq!(head(&build_pdf(&["One"])), Some(DocumentFormat::Pdf));
    assert_eq!(head(&build_docx("")), Some(DocumentFormat::Docx));
    assert_eq!(
        head(&build_doc(&[(0, "Text")], false)),
        Some(DocumentFormat::Doc)
    );
    assert_eq!(
        head(&build_xlsx("Sheet", &[&["a"]])),
        Some(DocumentFormat::Xlsx)
    );
    assert_eq!(
        head(&build_ods("Sheet", &[&["a"]])),
        Some(DocumentFormat::Ods)
    );
    assert_eq!(
        head(&build_xls("Sheet", &[&["a"]])),
        Some(DocumentFormat::Xls)
    );
    assert_eq!(
        DocumentFormat::sniff(&build_xlsx("Sheet", &[&["a"]])[..40]),
        None
    );
}

#[test]
fn sniff_rejects_plain_zip_containers_and_other_content() {
    let plain = build_archive(&[("notes/readme.txt", b"text"), ("mimetype", b"text/plain")]);
    let mut other_stream = build_xls("Sheet", &[&["a"]]);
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
    .map(DocumentFormat::get_name);

    assert_eq!(names, ["pdf", "docx", "doc", "xlsx", "xls", "ods"]);
}
