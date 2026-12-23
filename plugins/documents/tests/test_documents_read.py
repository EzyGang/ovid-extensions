import asyncio
from pathlib import Path

import pytest
from documents_fixtures import (
    build_archive,
    build_doc,
    build_docx,
    build_list_item,
    build_ods,
    build_paragraph,
    build_pdf,
    build_table,
    build_xls,
    build_xlsx,
)
from documents_read_support import RemoteScheme, open_documents_read
from ovid_core.errors import ToolExecutionError
from ovid_core.read import ResourceLimits, SchemeHandler
from ovid_core.tools.models import ToolResult


STOCK = [['name', 'qty'], ['apple', '3'], ['pear', '5'], ['fig', '7']]


def read(
    root: Path,
    path: str,
    *,
    operation: str | None = None,
    limit: int | None = None,
    schemes: tuple[SchemeHandler, ...] = (),
    limits: ResourceLimits = ResourceLimits(),
) -> ToolResult:
    async def run() -> ToolResult:
        async with open_documents_read(root, schemes=schemes, limits=limits) as tool:
            return await tool(path, operation=operation, limit=limit)

    return asyncio.run(run())


def test_read_returns_one_markdown_page_for_each_pdf_page(tmp_path: Path) -> None:
    (tmp_path / 'report.pdf').write_bytes(build_pdf(['Alpha text', 'Beta text', 'Gamma text']))

    result = read(tmp_path, 'report.pdf')

    assert str(result.content) == (
        'URL: report.pdf\nContent type: text/markdown\nWindow: from 1 of 3\n\n'
        '<!-- Page 1 of 3 -->\n\n## Alpha text\n\n<!-- Page 2 of 3 -->\n\n## Beta text\n\n'
        '<!-- Page 3 of 3 -->\n\n## Gamma text'
    )


def test_read_returns_docx_headings_paragraphs_lists_and_tables_in_order(tmp_path: Path) -> None:
    body = (
        build_paragraph('Overview', 'Heading1')
        + build_paragraph('First paragraph')
        + build_list_item('Apples')
        + build_list_item('Pears')
        + build_table([['Name', 'Value'], ['a', '1']])
        + build_paragraph('Details', 'Heading2')
        + build_paragraph('Last paragraph')
    )
    (tmp_path / 'guide.docx').write_bytes(build_docx(body))

    result = read(tmp_path, 'guide.docx', operation='extract')

    assert str(result.content).endswith(
        '<!-- Section 1 of 2 -->\n\n# Overview\n\nFirst paragraph\n\n- Apples\n- Pears\n\n'
        '| Name | Value |\n| --- | --- |\n| a | 1 |\n\n<!-- Section 2 of 2 -->\n\n## Details\n\nLast paragraph'
    )


def test_read_returns_doc_sections_by_extension_and_by_content(tmp_path: Path) -> None:
    data = build_doc([(1, 'Overview'), (0, 'First paragraph')])
    (tmp_path / 'notes.doc').write_bytes(data)
    (tmp_path / 'notes').write_bytes(data)
    (tmp_path / 'stock').write_bytes(build_xls('Stock', STOCK))

    named = read(tmp_path, 'notes.doc')
    detected = read(tmp_path, 'notes')
    workbook = read(tmp_path, 'stock')

    assert str(named.content) == (
        'URL: notes.doc\nContent type: text/markdown\nWindow: from 1 of 1\n\n'
        '<!-- Section 1 of 1 -->\n\n# Overview\n\nFirst paragraph'
    )
    assert str(detected.content).endswith('<!-- Section 1 of 1 -->\n\n# Overview\n\nFirst paragraph')
    assert str(workbook.content).endswith('| name | qty |\n| --- | --- |\n| apple | 3 |\n| pear | 5 |\n| fig | 7 |')


@pytest.mark.parametrize(
    ('name', 'data', 'note'),
    [
        ('stock.xlsx', build_xlsx('Stock', STOCK), '<!-- Sheet Stock. The workbook has the sheets Stock. -->\n'),
        ('stock.xls', build_xls('Stock', STOCK), '<!-- Sheet Stock. The workbook has the sheets Stock. -->\n'),
        ('stock.ods', build_ods('Stock', STOCK), '<!-- Sheet Stock. The workbook has the sheets Stock. -->\n'),
        ('stock.csv', b'name,qty\napple,3\npear,5\nfig,7\n', ''),
    ],
)
def test_table_returns_the_header_the_first_rows_and_the_next_row_offset(
    tmp_path: Path, name: str, data: bytes, note: str
) -> None:
    (tmp_path / name).write_bytes(data)

    result = read(tmp_path, name, operation='table', limit=2)

    assert str(result.content) == (
        f'URL: {name}\nContent type: text/markdown\nWindow: from 1 of 3\n\n{note}'
        '| name | qty |\n| --- | --- |\n| apple | 3 |\n| pear | 5 |\n'
        f"Read the next window with read(path='{name}', offset=3, limit=2)."
    )
    assert result.metadata['next_offset'] == 3


def test_a_pdf_from_a_remote_scheme_renders_through_the_same_handler(tmp_path: Path) -> None:
    remote = RemoteScheme(build_pdf(['Remote text']), 'application/pdf')

    result = read(tmp_path, 'remote://reports/1', schemes=(remote,))

    assert str(result.content) == (
        'URL: remote://reports/1\nContent type: text/markdown\nWindow: from 1 of 1\n\n'
        '<!-- Page 1 of 1 -->\n\n## Remote text'
    )


def test_content_detection_takes_a_docx_without_extension_but_not_a_plain_zip(tmp_path: Path) -> None:
    (tmp_path / 'guide').write_bytes(build_docx(build_paragraph('Detected')))
    (tmp_path / 'bundle').write_bytes(build_archive({'notes/readme.txt': 'text'}))

    detected = read(tmp_path, 'guide')

    assert str(detected.content).endswith('<!-- Section 1 of 1 -->\n\nDetected')
    with pytest.raises(ToolExecutionError, match=r'^\[Could not read bundle: workspace file contains binary content'):
        read(tmp_path, 'bundle')


def test_a_long_pdf_stays_within_output_chars_without_the_safety_cut(tmp_path: Path) -> None:
    (tmp_path / 'long.pdf').write_bytes(build_pdf([f'Page text {number} ' + 'x' * 60 for number in range(40)]))

    result = read(tmp_path, 'long.pdf', limits=ResourceLimits(output_chars=1_000, pages=40))
    text = str(result.content).split('\n\n', 1)[1].rsplit('\nA read limit', 1)[0]

    assert len(text) <= 1_000
    assert result.metadata['truncated'] is True
    assert isinstance(result.metadata['next_offset'], int)
    assert "Read the next window with read(path='long.pdf', offset=" in str(result.content)
    assert 'the text was cut' not in str(result.content)


def test_encrypted_and_damaged_files_give_their_error_kind(tmp_path: Path) -> None:
    (tmp_path / 'locked.pdf').write_bytes(build_pdf(['Secret'], encrypted=True))
    (tmp_path / 'broken.xlsx').write_bytes(build_xlsx('Sheet', [['a']])[:60])

    locked = read(tmp_path, 'locked.pdf')
    broken = read(tmp_path, 'broken.xlsx')

    assert locked.content == 'Cannot read `locked.pdf` (encrypted): The PDF is encrypted'
    assert broken.content == 'Cannot read `broken.xlsx` (damaged): The file is not a valid ZIP container'
