use std::io::{Cursor, Read};

use calamine::{Ods, OdsError, Reader, Sheets, Xls, XlsError, Xlsx, open_workbook_from_rs};

use crate::archive::open_archive;
use crate::encoding::decode_text;
use crate::format::{COMPOUND_FILE, ODS_MIME_TYPE, ZIP_ENTRY};
use crate::markdown;
use crate::{CancelToken, DocumentError, DocumentFormat, DocumentLimits, Window, WindowRequest};

/// A Markdown table of the header row and a bounded window of the data rows of one sheet or
/// CSV text.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub(crate) struct Table {
    /// The window counts data rows. The header row is not a data row.
    pub window: Window,
    pub format: &'static str,
    pub sheets: Vec<String>,
    pub sheet: Option<String>,
    pub encoding: Option<&'static str>,
    pub total_columns: usize,
    pub columns_truncated: bool,
}

/// Reads a CSV text with `delimiter`. The text encoding is detected.
pub(crate) fn read_csv(
    bytes: &[u8],
    delimiter: u8,
    request: WindowRequest,
    limits: &DocumentLimits,
    cancel: &CancelToken,
) -> Result<Table, DocumentError> {
    let (text, encoding) = decode_text(bytes, cancel)?;
    let mut rows = RowCollector::new(&request, limits);
    let mut reader = csv::ReaderBuilder::new()
        .has_headers(false)
        .flexible(true)
        .delimiter(delimiter)
        .from_reader(text.as_bytes());
    let mut record = csv::StringRecord::new();
    loop {
        cancel.check_cancelled()?;
        let more = reader.read_record(&mut record).map_err(|_| {
            DocumentError::Damaged(format!(
                "The CSV text is malformed at row {}",
                rows.count_seen_rows() + 1
            ))
        })?;
        if !more {
            break;
        }
        rows.push(record.iter());
    }

    let table = Table {
        format: "csv",
        encoding: Some(encoding),
        ..Table::default()
    };
    Ok(rows.finish(table, &request, limits))
}

/// Reads the named sheet, or the first sheet, of an XLSX, XLS or ODS workbook.
pub(crate) fn read_spreadsheet(
    bytes: &[u8],
    sheet: Option<&str>,
    request: WindowRequest,
    limits: &DocumentLimits,
    cancel: &CancelToken,
) -> Result<Table, DocumentError> {
    let format = detect_workbook_format(bytes, limits.max_decompressed_bytes)?;
    let mut workbook = open_workbook(bytes, format)?;
    cancel.check_cancelled()?;
    let sheets = workbook.sheet_names();
    let name = match sheet {
        Some(name) => sheets.iter().find(|candidate| *candidate == name),
        None => sheets.first(),
    }
    .cloned()
    .ok_or_else(|| {
        let name = sheet.unwrap_or("(first sheet)");
        DocumentError::NotFound(format!("The workbook has no sheet named {name}"))
    })?;
    let range = workbook
        .worksheet_range(&name)
        .map_err(|_| DocumentError::Damaged(format!("The sheet {name} is not readable")))?;
    let mut rows = RowCollector::new(&request, limits);
    for row in range.rows() {
        cancel.check_cancelled()?;
        rows.push(row.iter());
    }

    let table = Table {
        format: format.get_name(),
        sheets,
        sheet: Some(name),
        ..Table::default()
    };
    Ok(rows.finish(table, &request, limits))
}

struct RowCollector {
    start: usize,
    end: usize,
    max_columns: usize,
    header: Option<Vec<String>>,
    rows: Vec<Vec<String>>,
    data_rows: usize,
    total_columns: usize,
}

/// Detects the workbook format from the content, and checks the ZIP container of XLSX and ODS.
fn detect_workbook_format(
    bytes: &[u8],
    max_decompressed_bytes: u64,
) -> Result<DocumentFormat, DocumentError> {
    if bytes.starts_with(COMPOUND_FILE) {
        return Ok(DocumentFormat::Xls);
    }
    let unsupported =
        || DocumentError::Unsupported("The file is not an XLSX, XLS or ODS workbook".to_owned());
    if !bytes.starts_with(ZIP_ENTRY) {
        return Err(unsupported());
    }

    let mut archive = open_archive(bytes, max_decompressed_bytes)?;
    if archive.index_for_name("xl/workbook.xml").is_some() {
        return Ok(DocumentFormat::Xlsx);
    }
    let mut mime_type = Vec::new();
    let read = archive.by_name("mimetype").is_ok_and(|entry| {
        entry
            .take(ODS_MIME_TYPE.len() as u64 + 1)
            .read_to_end(&mut mime_type)
            .is_ok()
    });
    if read && mime_type == ODS_MIME_TYPE {
        return Ok(DocumentFormat::Ods);
    }

    Err(unsupported())
}

fn open_workbook(
    bytes: &[u8],
    format: DocumentFormat,
) -> Result<Sheets<Cursor<&[u8]>>, DocumentError> {
    let name = format.get_name().to_ascii_uppercase();
    let failure = |encrypted: bool| {
        if encrypted {
            DocumentError::Encrypted(format!("The {name} workbook is encrypted"))
        } else {
            DocumentError::Damaged(format!("The {name} workbook is not readable"))
        }
    };
    let cursor = Cursor::new(bytes);

    match format {
        DocumentFormat::Xls => open_workbook_from_rs::<Xls<_>, _>(cursor)
            .map(Sheets::Xls)
            .map_err(|error| failure(matches!(error, XlsError::Password))),
        DocumentFormat::Ods => open_workbook_from_rs::<Ods<_>, _>(cursor)
            .map(Sheets::Ods)
            .map_err(|error| failure(matches!(error, OdsError::Password))),
        _ => open_workbook_from_rs::<Xlsx<_>, _>(cursor)
            .map(Sheets::Xlsx)
            .map_err(|_| failure(false)),
    }
}

impl RowCollector {
    fn new(request: &WindowRequest, limits: &DocumentLimits) -> Self {
        let start = request.start();
        Self {
            start,
            end: start.saturating_add(request.take(limits.max_units)),
            max_columns: limits.max_columns,
            header: None,
            rows: Vec::new(),
            data_rows: 0,
            total_columns: 0,
        }
    }

    /// Returns the number of rows so far, with the header row.
    fn count_seen_rows(&self) -> usize {
        self.data_rows + usize::from(self.header.is_some())
    }

    /// Keeps the header and the rows inside the window. Counts every row and column.
    fn push<I, S>(&mut self, cells: I)
    where
        I: Iterator<Item = S>,
        S: ToString,
    {
        let is_header = self.header.is_none();
        let keep = is_header || (self.start..self.end).contains(&self.data_rows);
        let mut values = Vec::new();
        let mut width = 0_usize;
        for cell in cells {
            if keep && width < self.max_columns {
                values.push(cell.to_string());
            }
            width += 1;
        }
        self.total_columns = self.total_columns.max(width);

        if is_header {
            self.header = Some(values);
            return;
        }
        if keep {
            self.rows.push(values);
        }
        self.data_rows += 1;
    }

    fn finish(self, table: Table, request: &WindowRequest, limits: &DocumentLimits) -> Table {
        let width = self
            .rows
            .iter()
            .chain(self.header.as_slice())
            .map(Vec::len)
            .max()
            .unwrap_or_default();
        let columns_truncated = self.total_columns > self.max_columns;
        let mut head = Vec::new();
        if let Some(sheet) = &table.sheet {
            let sheets = table.sheets.join(", ");
            head.push(format!(
                "<!-- Sheet {sheet}. The workbook has the sheets {sheets}. -->"
            ));
        }
        if columns_truncated {
            head.push(format!(
                "<!-- The table shows {width} of {} columns. -->",
                self.total_columns
            ));
        }
        head.extend(
            self.header
                .as_ref()
                .map(|header| markdown::render_table_head(header, width)),
        );
        let head = (!head.is_empty()).then(|| head.join("\n"));
        let rows = self
            .rows
            .iter()
            .map(|row| markdown::render_table_row(row, width))
            .collect::<Vec<_>>();
        let mut window = request.fit(
            head.as_deref(),
            &rows,
            "\n",
            self.data_rows,
            limits.max_chars,
        );
        window.truncated |= columns_truncated;

        Table {
            window,
            total_columns: self.total_columns,
            columns_truncated,
            ..table
        }
    }
}
