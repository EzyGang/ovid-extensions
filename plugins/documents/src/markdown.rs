/// Renders one Markdown table row with `width` cells. Missing cells are empty.
pub(crate) fn table_row(cells: &[String], width: usize) -> String {
    let cells = (0..width)
        .map(|index| {
            cells
                .get(index)
                .map_or(String::new(), |cell| escape_cell(cell))
        })
        .collect::<Vec<_>>();

    format!("| {} |", cells.join(" | "))
}

/// Renders the header row and the delimiter row of a Markdown table.
pub(crate) fn table_head(header: &[String], width: usize) -> String {
    format!("{}\n|{}", table_row(header, width), " --- |".repeat(width))
}

/// Renders a complete Markdown table. The first row is the header.
pub(crate) fn table(rows: &[Vec<String>]) -> String {
    let width = rows.iter().map(Vec::len).max().unwrap_or_default().max(1);
    let Some((header, body)) = rows.split_first() else {
        return String::new();
    };
    let mut lines = vec![table_head(header, width)];
    lines.extend(body.iter().map(|row| table_row(row, width)));

    lines.join("\n")
}

fn escape_cell(cell: &str) -> String {
    cell.replace('|', "\\|").replace(['\r', '\n'], " ")
}
