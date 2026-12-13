use super::fixtures::{
    LIMITS, build_archive, build_doc, build_docx, build_list_item, build_paragraph,
    build_window_request, build_xls, create_cancelled_token,
};
use crate::{CancelToken, DocumentError, DocumentLimits, Window, extract_doc, extract_docx};

/// Sets the compression method of the ZIP entry `name` to Bzip2 in its local and central headers.
fn set_bzip2_method(mut bytes: Vec<u8>, name: &[u8]) -> Vec<u8> {
    let names = bytes
        .windows(name.len())
        .enumerate()
        .filter(|(_, window)| *window == name)
        .map(|(position, _)| position)
        .collect::<Vec<_>>();
    let local = names.first().expect("local header") - 30 + 8;
    let central = names.get(1).expect("central header") - 46 + 10;
    for method in [local, central] {
        bytes[method..method + 2].copy_from_slice(&12_u16.to_le_bytes());
    }
    bytes
}

#[test]
fn docx_headings_paragraphs_lists_and_tables_keep_document_order() {
    let table = "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Name</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r>\
                 <w:t>Value</w:t></w:r></w:p></w:tc></w:tr><w:tr><w:tc><w:p><w:r><w:t>a|b</w:t>\
                 </w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>1</w:t></w:r></w:p></w:tc></w:tr></w:tbl>";
    let body = [
        build_paragraph(None, "Preface &amp; scope&#33;"),
        build_paragraph(Some("Heading1"), "Overview"),
        build_paragraph(None, "First paragraph"),
        build_list_item(1, "Apples"),
        build_list_item(1, "Pears"),
        build_list_item(2, "One"),
        build_list_item(2, "Two"),
        table.to_owned(),
        build_paragraph(Some("Heading2"), "Details"),
        "<w:p><w:r><w:t>Tab</w:t><w:tab/><w:t>bed</w:t></w:r></w:p>".to_owned(),
        build_paragraph(Some("Normal"), ""),
    ]
    .concat();
    let bytes = build_docx(&body);
    let token = CancelToken::default();

    let extraction =
        extract_docx(&bytes, build_window_request(1, None), &LIMITS, &token).expect("docx");
    let second =
        extract_docx(&bytes, build_window_request(2, Some(1)), &LIMITS, &token).expect("second");

    assert_eq!(
        extraction,
        Window {
            text: "<!-- Section 1 of 3 -->\n\nPreface & scope!\n\n<!-- Section 2 of 3 -->\n\n# \
                   Overview\n\nFirst paragraph\n\n- Apples\n- Pears\n1. One\n2. Two\n\n| Name | \
                   Value |\n| --- | --- |\n| a\\|b | 1 |\n\n<!-- Section 3 of 3 -->\n\n## \
                   Details\n\nTab\tbed"
                .to_owned(),
            offset: 1,
            next_offset: None,
            total: 3,
            truncated: false,
        }
    );
    assert_eq!(
        (second.offset, second.next_offset, second.truncated),
        (2, Some(3), false)
    );
    assert!(
        second
            .text
            .starts_with("<!-- Section 2 of 3 -->\n\n# Overview")
    );
}

#[test]
fn docx_pre_check_rejects_a_zip_bomb_and_unsupported_compression() {
    let bomb = build_docx(&build_paragraph(None, &" ".repeat(4 * 1024 * 1024)));
    let limits = DocumentLimits {
        max_decompressed_bytes: 1024 * 1024,
        ..LIMITS
    };
    let bzip2 = set_bzip2_method(
        build_docx(&build_paragraph(None, "Text")),
        b"word/document.xml",
    );
    let read = |bytes: &[u8], limits: &DocumentLimits| {
        extract_docx(
            bytes,
            build_window_request(1, None),
            limits,
            &CancelToken::default(),
        )
    };

    assert!(bomb.len() < 64 * 1024);
    assert_eq!(
        read(&bomb, &limits),
        Err(DocumentError::TooLarge(
            "The ZIP container expands beyond the decompressed size limit of 1048576 bytes"
                .to_owned()
        ))
    );
    assert_eq!(
        read(&bzip2, &LIMITS),
        Err(DocumentError::Unsupported(
            "The ZIP entry word/document.xml uses the unsupported compression method Bzip2"
                .to_owned()
        ))
    );
}

#[test]
fn docx_failures_report_damaged_and_cancelled() {
    let read = |bytes: &[u8]| {
        extract_docx(
            bytes,
            build_window_request(1, None),
            &LIMITS,
            &CancelToken::default(),
        )
    };
    let damaged = Err(DocumentError::Damaged(
        "The DOCX document is not readable".to_owned(),
    ));

    assert_eq!(
        read(b"not a zip"),
        Err(DocumentError::Damaged(
            "The file is not a valid ZIP container".to_owned()
        ))
    );
    assert_eq!(read(&build_archive(&[("notes.txt", b"text")])), damaged);
    assert_eq!(
        read(&build_archive(&[("word/document.xml", b"<w:document")])),
        damaged
    );
    assert_eq!(
        extract_docx(
            &build_docx(""),
            build_window_request(1, None),
            &LIMITS,
            &create_cancelled_token()
        ),
        Err(DocumentError::Cancelled)
    );
}

#[test]
fn doc_headings_and_paragraphs_become_sections() {
    let bytes = build_doc(
        &[
            (0, "Preface text"),
            (1, "Overview"),
            (0, "First paragraph"),
            (1, "Details"),
            (0, "Last paragraph"),
        ],
        false,
    );
    let token = CancelToken::default();

    let all = extract_doc(&bytes, build_window_request(1, None), &LIMITS, &token).expect("doc");
    let last = extract_doc(&bytes, build_window_request(3, None), &LIMITS, &token).expect("last");

    assert_eq!(
        all.text,
        "<!-- Section 1 of 3 -->\n\nPreface text\n\n<!-- Section 2 of 3 -->\n\n# Overview\n\n\
         First paragraph\n\n<!-- Section 3 of 3 -->\n\n# Details\n\nLast paragraph"
    );
    assert_eq!((last.offset, last.next_offset, last.total), (3, None, 3));
    assert!(
        last.text
            .starts_with("<!-- Section 3 of 3 -->\n\n# Details")
    );
}

#[test]
fn doc_failures_report_encrypted_damaged_and_cancelled() {
    let read = |bytes: &[u8]| {
        extract_doc(
            bytes,
            build_window_request(1, None),
            &LIMITS,
            &CancelToken::default(),
        )
    };
    let damaged = Err(DocumentError::Damaged(
        "The DOC document is not readable".to_owned(),
    ));

    assert_eq!(
        read(&build_doc(&[(0, "Secret")], true)),
        Err(DocumentError::Encrypted(
            "The DOC document is encrypted".to_owned()
        ))
    );
    assert_eq!(read(&build_xls("Sheet", &[&["a"]])), damaged);
    assert_eq!(read(b"not a compound file"), damaged);
    assert_eq!(
        extract_doc(
            &build_doc(&[(0, "Text")], false),
            build_window_request(1, None),
            &LIMITS,
            &create_cancelled_token()
        ),
        Err(DocumentError::Cancelled)
    );
}
