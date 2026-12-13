/// Renders one Markdown table row with `width` cells. Missing cells are empty.
pub(crate) fn render_table_row(cells: &[String], width: usize) -> String {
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
pub(crate) fn render_table_head(header: &[String], width: usize) -> String {
    format!(
        "{}\n|{}",
        render_table_row(header, width),
        " --- |".repeat(width)
    )
}

fn escape_cell(cell: &str) -> String {
    cell.replace('|', "\\|").replace(['\r', '\n'], " ")
}
