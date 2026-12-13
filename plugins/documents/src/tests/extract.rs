use super::fixtures::{
    LIMITS, build_encrypted_pdf, build_pdf, build_window_request, create_cancelled_token,
};
use crate::{CancelToken, DocumentError, DocumentLimits, Window, extract_pdf};

#[test]
fn pdf_pages_become_markdown_pages_in_a_bounded_window() {
    let bytes = build_pdf(&["Alpha page", "Beta page", "Gamma page"]);
    let limits = DocumentLimits {
        max_units: 2,
        ..LIMITS
    };
    let token = CancelToken::default();

    let first = extract_pdf(&bytes, build_window_request(1, None), &limits, &token).expect("first");
    let last =
        extract_pdf(&bytes, build_window_request(3, Some(10)), &limits, &token).expect("last");
    let past = extract_pdf(&bytes, build_window_request(5, None), &limits, &token).expect("past");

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
    let bytes = build_pdf(&pages.iter().map(String::as_str).collect::<Vec<_>>());
    let token = CancelToken::default();
    let limits = DocumentLimits {
        max_chars: 100,
        ..LIMITS
    };

    let bounded =
        extract_pdf(&bytes, build_window_request(1, None), &limits, &token).expect("bounded");
    let tiny = DocumentLimits {
        max_chars: 10,
        ..LIMITS
    };
    let cut = extract_pdf(&bytes, build_window_request(1, None), &tiny, &token).expect("cut");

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
        build_window_request(1, None),
        &LIMITS,
        &CancelToken::default(),
    );
    let locked = extract_pdf(
        &build_encrypted_pdf(),
        build_window_request(1, None),
        &LIMITS,
        &CancelToken::default(),
    );
    let stopped = extract_pdf(
        &build_pdf(&["One"]),
        build_window_request(1, None),
        &LIMITS,
        &create_cancelled_token(),
    );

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
