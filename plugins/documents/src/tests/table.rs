use super::fixtures::{
    LIMITS, build_archive, build_ods, build_window_request, build_xls, build_xlsx,
    create_cancelled_token,
};
use crate::{
    CancelToken, DocumentError, DocumentLimits, Table, Window, read_csv, read_spreadsheet,
};

const STOCK: &[&[&str]] = &[
    &["name", "qty", "note"],
    &["apple", "3", "red"],
    &["pear", "5", "green"],
    &["fig", "7", "dry"],
];

fn to_strings(values: &[&str]) -> Vec<String> {
    values.iter().map(|value| (*value).to_owned()).collect()
}

fn read(bytes: &[u8], sheet: Option<&str>, offset: usize, limits: &DocumentLimits) -> Table {
    read_spreadsheet(
        bytes,
        sheet,
        build_window_request(offset, None),
        limits,
        &CancelToken::default(),
    )
    .expect("table")
}

#[test]
fn workbooks_return_the_header_and_a_row_window() {
    let limits = DocumentLimits {
        max_units: 2,
        max_columns: 2,
        ..LIMITS
    };
    let notes = "<!-- Sheet Stock. The workbook has the sheets Stock. -->\n<!-- The table shows 2 \
                 of 3 columns. -->\n| name | qty |\n| --- | --- |";

    for (format, bytes) in [
        ("xlsx", build_xlsx("Stock", STOCK)),
        ("ods", build_ods("Stock", STOCK)),
        ("xls", build_xls("Stock", STOCK)),
    ] {
        let first = read(&bytes, None, 1, &limits);
        let named = read(&bytes, Some("Stock"), 3, &limits);

        assert_eq!(
            first,
            Table {
                window: Window {
                    text: format!("{notes}\n| apple | 3 |\n| pear | 5 |"),
                    offset: 1,
                    next_offset: Some(3),
                    total: 3,
                    truncated: true,
                },
                format,
                sheets: to_strings(&["Stock"]),
                sheet: Some("Stock".to_owned()),
                encoding: None,
                total_columns: 3,
                columns_truncated: true,
            },
            "{format}"
        );
        assert_eq!(
            named.window.text,
            format!("{notes}\n| fig | 7 |"),
            "{format}"
        );
        assert_eq!(named.window.next_offset, None, "{format}");
    }
}

#[test]
fn workbook_failures_report_their_kind() {
    let mut damaged = build_xlsx("Sheet", &[&["a"]]);
    let entry = damaged
        .windows(4)
        .rposition(|window| window == b"PK\x03\x04")
        .expect("entry");
    damaged.truncate(entry + 40);
    let failure = |bytes: &[u8], sheet: Option<&str>| {
        read_spreadsheet(
            bytes,
            sheet,
            build_window_request(1, None),
            &LIMITS,
            &CancelToken::default(),
        )
        .expect_err("failure")
    };

    assert_eq!(
        failure(&build_xlsx("Stock", STOCK), Some("Other")),
        DocumentError::NotFound("The workbook has no sheet named Other".to_owned())
    );
    assert_eq!(
        failure(b"plain text", None),
        DocumentError::Unsupported("The file is not an XLSX, XLS or ODS workbook".to_owned())
    );
    assert_eq!(
        failure(&build_archive(&[("notes.txt", b"text")]), None),
        DocumentError::Unsupported("The file is not an XLSX, XLS or ODS workbook".to_owned())
    );
    assert_eq!(
        failure(&damaged, None),
        DocumentError::Damaged("The file is not a valid ZIP container".to_owned())
    );
    assert_eq!(
        failure(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1broken", None),
        DocumentError::Damaged("The XLS workbook is not readable".to_owned())
    );
    assert_eq!(
        read_spreadsheet(
            &build_xlsx("Stock", STOCK),
            None,
            build_window_request(1, None),
            &LIMITS,
            &create_cancelled_token()
        ),
        Err(DocumentError::Cancelled)
    );
}

#[test]
fn csv_texts_decode_their_encoding_and_delimiter() {
    let token = CancelToken::default();
    let latin = read_csv(
        b"dish,price\ncaf\xe9 cr\xe8me,4\nbr\xfbl\xe9e,6\n",
        b',',
        build_window_request(1, None),
        &LIMITS,
        &token,
    )
    .expect("latin");
    let utf16 = [
        &[0xff, 0xfe][..],
        &"a\tb\n1\t2\n"
            .encode_utf16()
            .flat_map(u16::to_le_bytes)
            .collect::<Vec<_>>(),
    ]
    .concat();
    let tabbed = read_csv(
        &utf16,
        b'\t',
        build_window_request(1, None),
        &LIMITS,
        &token,
    )
    .expect("tsv");
    let ragged = read_csv(
        b"a\nx,y|z\n",
        b',',
        build_window_request(1, None),
        &LIMITS,
        &token,
    )
    .expect("ragged");

    assert_eq!(
        (latin.format, latin.encoding, latin.window.total),
        ("csv", Some("windows-1252"), 2)
    );
    assert_eq!(
        latin.window.text,
        "| dish | price |\n| --- | --- |\n| café crème | 4 |\n| brûlée | 6 |"
    );
    assert_eq!(tabbed.encoding, Some("UTF-16LE"));
    assert_eq!(tabbed.window.text, "| a | b |\n| --- | --- |\n| 1 | 2 |");
    assert_eq!(ragged.window.text, "| a |  |\n| --- | --- |\n| x | y\\|z |");
}

#[test]
fn table_text_stays_within_the_character_limit() {
    let csv = (0..50)
        .map(|row| format!("{row},value {row}\n"))
        .collect::<String>();
    let token = CancelToken::default();
    let limits = DocumentLimits {
        max_chars: 80,
        ..LIMITS
    };

    let bounded = read_csv(
        csv.as_bytes(),
        b',',
        build_window_request(1, None),
        &limits,
        &token,
    )
    .expect("rows");
    let tiny = DocumentLimits {
        max_chars: 5,
        ..LIMITS
    };
    let header = read_csv(
        csv.as_bytes(),
        b',',
        build_window_request(1, None),
        &tiny,
        &token,
    )
    .expect("header");

    assert!(bounded.window.text.chars().count() <= 80);
    assert_eq!(
        bounded.window.text,
        "| 0 | value 0 |\n| --- | --- |\n| 1 | value 1 |\n| 2 | value 2 |\n| 3 | value 3 |"
    );
    assert_eq!(
        (bounded.window.next_offset, bounded.window.truncated),
        (Some(4), true)
    );
    assert_eq!(
        header.window,
        Window {
            text: "| 0 |".to_owned(),
            offset: 1,
            next_offset: None,
            total: 49,
            truncated: true,
        }
    );
    assert_eq!(
        read_csv(
            b"a\n1\n",
            b',',
            build_window_request(1, None),
            &LIMITS,
            &create_cancelled_token()
        ),
        Err(DocumentError::Cancelled)
    );
}
