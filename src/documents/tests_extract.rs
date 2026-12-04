use crate::documents::test_fixtures::{
    LIMITS, archive, cancelled, docx, encrypted_pdf, paragraph, pdf, window,
};
use crate::documents::{
    CancelToken, DocumentError, DocumentLimits, Window, extract_docx, extract_pdf,
};

#[test]
fn pdf_pages_become_markdown_pages_in_a_bounded_window() {
    let bytes = pdf(&["Alpha page", "Beta page", "Gamma page"]);
    let limits = DocumentLimits {
        max_units: 2,
        ..LIMITS
    };
    let token = CancelToken::default();

    let first = extract_pdf(&bytes, window(1, None), &limits, &token).expect("first");
    let last = extract_pdf(&bytes, window(3, Some(10)), &limits, &token).expect("last");
    let past = extract_pdf(&bytes, window(5, None), &limits, &token).expect("past");

    assert_eq!(
        (
            first.offset,
            first.next_offset,
            first.total,
            first.truncated
        ),
        (1, Some(3), 3, true)
    );
    assert!(
        first
            .text
            .starts_with("<!-- Page 1 of 3 -->\n\n## Alpha page")
    );
    assert!(
        first
            .text
            .contains("\n\n<!-- Page 2 of 3 -->\n\n## Beta page")
    );
    assert!(!first.text.contains("Gamma"));
    assert_eq!((last.next_offset, last.truncated), (None, false));
    assert!(
        last.text
            .starts_with("<!-- Page 3 of 3 -->\n\n## Gamma page")
    );
    assert_eq!(
        past,
        Window {
            offset: 5,
            total: 3,
            ..Window::default()
        }
    );
}

#[test]
fn pdf_text_stays_within_the_character_limit_at_a_page_boundary() {
    let pages = (0..12)
        .map(|page| format!("Page text {page}"))
        .collect::<Vec<_>>();
    let bytes = pdf(&pages.iter().map(String::as_str).collect::<Vec<_>>());
    let token = CancelToken::default();
    let limits = DocumentLimits {
        max_chars: 100,
        ..LIMITS
    };

    let bounded = extract_pdf(&bytes, window(1, None), &limits, &token).expect("bounded");
    let tiny = DocumentLimits {
        max_chars: 10,
        ..LIMITS
    };
    let cut = extract_pdf(&bytes, window(1, None), &tiny, &token).expect("cut");

    assert!(bounded.text.chars().count() <= 100);
    assert_eq!(bounded.text.matches("<!-- Page").count(), 2);
    assert_eq!((bounded.next_offset, bounded.truncated), (Some(3), true));
    assert_eq!(cut.text, "<!-- Page ");
    assert_eq!((cut.next_offset, cut.truncated), (Some(2), true));
}

#[test]
fn pdf_failures_report_damaged_encrypted_and_cancelled() {
    let damaged = extract_pdf(
        b"%PDF-1.4\nbroken",
        window(1, None),
        &LIMITS,
        &CancelToken::default(),
    );
    let locked = extract_pdf(
        &encrypted_pdf(),
        window(1, None),
        &LIMITS,
        &CancelToken::default(),
    );
    let stopped = extract_pdf(&pdf(&["One"]), window(1, None), &LIMITS, &cancelled());

    assert_eq!(
        damaged,
        Err(DocumentError::Damaged(
            "The file is not a readable PDF".to_owned()
        ))
    );
    assert_eq!(
        locked,
        Err(DocumentError::Encrypted("The PDF is encrypted".to_owned()))
    );
    assert_eq!(stopped, Err(DocumentError::Cancelled));
}

#[test]
fn docx_headings_paragraphs_and_tables_keep_document_order() {
    let table = "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Name</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r>\
                 <w:t>Value</w:t></w:r></w:p></w:tc></w:tr><w:tr><w:tc><w:p><w:r><w:t>a|b</w:t>\
                 </w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>1</w:t></w:r></w:p></w:tc></w:tr></w:tbl>";
    let body = [
        paragraph(None, "Preface &amp; scope&#33;"),
        paragraph(Some("Heading1"), "Overview"),
        paragraph(None, "First paragraph"),
        table.to_owned(),
        paragraph(Some("Heading2"), "Details"),
        "<w:p><w:r><w:t>Tab</w:t><w:tab/><w:t>bed</w:t></w:r></w:p>".to_owned(),
        paragraph(Some("Normal"), ""),
    ]
    .concat();

    let extraction = extract_docx(
        &docx(&body),
        window(1, None),
        &LIMITS,
        &CancelToken::default(),
    )
    .expect("docx");
    let second = extract_docx(
        &docx(&body),
        window(2, Some(1)),
        &LIMITS,
        &CancelToken::default(),
    )
    .expect("second");

    assert_eq!(
        extraction,
        Window {
            text: "<!-- Section 1 of 3 -->\n\nPreface & scope!\n\n<!-- Section 2 of 3 -->\n\n# \
                   Overview\n\nFirst paragraph\n\n| Name | Value |\n| --- | --- |\n| a\\|b | 1 \
                   |\n\n<!-- Section 3 of 3 -->\n\n## Details\n\nTab\tbed"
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
fn docx_decompression_cap_rejects_a_zip_bomb() {
    let bomb = docx(&paragraph(None, &" ".repeat(4 * 1024 * 1024)));
    let limits = DocumentLimits {
        max_decompressed_bytes: 1024 * 1024,
        ..LIMITS
    };

    let result = extract_docx(&bomb, window(1, None), &limits, &CancelToken::default());

    assert!(bomb.len() < 64 * 1024);
    assert_eq!(
        result,
        Err(DocumentError::TooLarge(
            "The ZIP container expands beyond the decompressed size limit of 1048576 bytes"
                .to_owned()
        ))
    );
}

#[test]
fn docx_rejects_unsupported_compression_and_damaged_containers() {
    let mut bzip2 = archive(&[("word/document.xml", b"<w:document/>")]);
    for signature in [&b"PK\x03\x04"[..], &b"PK\x01\x02"[..]] {
        let offset = bzip2
            .windows(4)
            .position(|window| window == signature)
            .expect("header");
        let method = offset + if signature[2] == 3 { 8 } else { 10 };
        bzip2[method..method + 2].copy_from_slice(&12_u16.to_le_bytes());
    }
    let read =
        |bytes: &[u8]| extract_docx(bytes, window(1, None), &LIMITS, &CancelToken::default());

    assert_eq!(
        read(&bzip2),
        Err(DocumentError::Unsupported(
            "The ZIP entry word/document.xml uses the unsupported compression method Bzip2"
                .to_owned()
        ))
    );
    assert_eq!(
        read(&archive(&[("word/document.xml", b"<w:document")])),
        Err(DocumentError::Damaged(
            "The DOCX document XML is malformed".to_owned()
        ))
    );
    assert_eq!(
        read(&archive(&[("notes.txt", b"text")])),
        Err(DocumentError::Damaged(
            "The ZIP container has no word/document.xml entry".to_owned()
        ))
    );
    assert_eq!(
        read(b"not a zip"),
        Err(DocumentError::Damaged(
            "The file is not a valid ZIP container".to_owned()
        ))
    );
    assert_eq!(
        extract_docx(&docx(""), window(1, None), &LIMITS, &cancelled()),
        Err(DocumentError::Cancelled)
    );
}
