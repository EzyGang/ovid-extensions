import asyncio
import time

import pytest
from documents_fixtures import archive, doc, docx, ods, paragraph, pdf, xls, xlsx
from ovid_core.read import Resource, ResourceLimits, ResourceReadError, ResourceRequest, ResourceSource
from ovid_core.runtime.context import RunContext
from ovid_core.runtime.identifiers import ConversationId, RunId
from ovid_core.tools.base import ToolExecutionContext

from ovid_ext_documents.handlers import (
    CsvFormatHandler,
    DocFormatHandler,
    DocumentFormatHandler,
    DocxFormatHandler,
    PdfFormatHandler,
    SpreadsheetFormatHandler,
)


def render(
    handler: DocumentFormatHandler,
    data: bytes,
    *,
    name: str = 'document',
    media_type: str | None = None,
    request: ResourceRequest = ResourceRequest(),
    limits: ResourceLimits = ResourceLimits(),
) -> Resource:
    source = ResourceSource(name=name, size=len(data), data=data, media_type=media_type)
    run = RunContext(deps=None, run_id=RunId.new(), conversation_id=ConversationId.new())
    context = ToolExecutionContext(run=run, tool_call_id='read-1')
    return asyncio.run(handler.render(source, request, limits, context))


def failure(handler: DocumentFormatHandler, data: bytes) -> tuple[str, str]:
    with pytest.raises(ResourceReadError) as error:
        render(handler, data)
    return error.value.kind, str(error.value)


def test_handlers_declare_formats_operations_and_content_detection() -> None:
    handlers = (
        PdfFormatHandler(),
        DocxFormatHandler(),
        DocFormatHandler(),
        SpreadsheetFormatHandler(),
        CsvFormatHandler(),
    )
    heads = {
        'pdf': pdf(['One']),
        'docx': docx(paragraph('Text')),
        'doc': doc([(0, 'Text')]),
        'xlsx': xlsx('Sheet', [['a']]),
        'xls': xls('Sheet', [['a']]),
        'ods': ods('Sheet', [['a']]),
        'zip': archive({'notes/readme.txt': 'text', 'mimetype': 'text/plain'}),
        'text': b'name,qty\napple,3\n',
    }

    matched = {
        name: [handler.id for handler in handlers if handler.sniff_bytes and handler.matches(head[:8192])]
        for name, head in heads.items()
    }

    assert [(handler.id, handler.operations, handler.extensions) for handler in handlers] == [
        ('documents.pdf', ('extract',), ('.pdf',)),
        ('documents.docx', ('extract',), ('.docx',)),
        ('documents.doc', ('extract',), ('.doc',)),
        ('documents.spreadsheet', ('table',), ('.xlsx', '.xls', '.ods')),
        ('documents.csv', ('table',), ('.csv', '.tsv')),
    ]
    assert matched == {
        'pdf': ['documents.pdf'],
        'docx': ['documents.docx'],
        'doc': ['documents.doc'],
        'xlsx': ['documents.spreadsheet'],
        'xls': ['documents.spreadsheet'],
        'ods': ['documents.spreadsheet'],
        'zip': [],
        'text': [],
    }
    assert not CsvFormatHandler().matches(heads['text'])


def test_pdf_docx_and_doc_render_markdown_windows() -> None:
    pages = render(PdfFormatHandler(), pdf(['Alpha', 'Beta', 'Gamma']), request=ResourceRequest(offset=2, limit=1))
    sections = render(DocxFormatHandler(), docx(paragraph('Intro', 'Heading1') + paragraph('Body')))
    word = render(
        DocFormatHandler(), doc([(0, 'Preface'), (1, 'Overview'), (0, 'Body')]), request=ResourceRequest(offset=2)
    )

    assert pages.model_dump(include={'text', 'content_type', 'offset', 'next_offset', 'total', 'truncated'}) == {
        'text': '<!-- Page 2 of 3 -->\n\nBeta',
        'content_type': 'text/markdown',
        'offset': 2,
        'next_offset': 3,
        'total': 3,
        'truncated': False,
    }
    assert pages.metadata == {}
    assert sections.text == '<!-- Section 1 of 1 -->\n\n# Intro\n\nBody'
    assert (word.text, word.offset, word.total) == ('<!-- Section 2 of 2 -->\n\n# Overview\n\nBody', 2, 2)


def test_page_and_row_caps_come_from_the_limits() -> None:
    rows = b'n\n' + b''.join(f'{row}\n'.encode() for row in range(10))
    limits = ResourceLimits(pages=1, rows=2)

    pages = render(PdfFormatHandler(), pdf(['Alpha', 'Beta']), limits=limits)
    table = render(CsvFormatHandler(), rows, name='rows.csv', limits=limits)

    assert (pages.next_offset, pages.truncated, pages.text.count('<!-- Page')) == (2, True, 1)
    assert (table.next_offset, table.truncated, table.text) == (3, True, '| n |\n| --- |\n| 0 |\n| 1 |')


def test_tables_report_sheets_encoding_and_columns() -> None:
    sheet = render(
        SpreadsheetFormatHandler(),
        xlsx('Stock', [['name', 'qty', 'note'], ['apple', '3', 'red']]),
        request=ResourceRequest(sheet='Stock'),
        limits=ResourceLimits(columns=2),
    )
    tabs = render(CsvFormatHandler(), b'a\tb\n1\t2\n', name='data.tsv')
    typed = render(CsvFormatHandler(), b'a\tb\n1\t2\n', name='remote://data', media_type='text/tab-separated-values')
    commas = render(CsvFormatHandler(), b'a\tb,c\n', name='data.csv')

    assert sheet.text == (
        '<!-- Sheet Stock. The workbook has the sheets Stock. -->\n<!-- The table shows 2 of 3 columns. -->\n'
        '| name | qty |\n| --- | --- |\n| apple | 3 |'
    )
    assert sheet.metadata == {
        'format': 'xlsx',
        'sheets': ['Stock'],
        'sheet': 'Stock',
        'encoding': None,
        'total_columns': 3,
        'columns_truncated': True,
    }
    assert tabs.text == typed.text == '| a | b |\n| --- | --- |\n| 1 | 2 |'
    assert tabs.metadata['encoding'] == 'UTF-8'
    assert commas.text == '| a\tb | c |\n| --- | --- |'


def test_expected_failures_become_read_errors() -> None:
    bzip2 = bytearray(archive({'word/document.xml': '<w:document/>'}))
    for signature, field in ((b'PK\x03\x04', 8), (b'PK\x01\x02', 10)):
        method = bzip2.index(signature) + field
        bzip2[method : method + 2] = (12).to_bytes(2, 'little')

    assert failure(PdfFormatHandler(), pdf(['Secret'], encrypted=True)) == ('encrypted', 'The PDF is encrypted')
    assert failure(PdfFormatHandler(), b'%PDF-1.4\nbroken') == ('damaged', 'The file is not a readable PDF')
    assert failure(DocxFormatHandler(), bytes(bzip2)) == (
        'unsupported',
        'The ZIP entry word/document.xml uses the unsupported compression method Bzip2',
    )
    assert failure(SpreadsheetFormatHandler(), b'plain text') == (
        'unsupported',
        'The file is not an XLSX, XLS or ODS workbook',
    )
    assert failure(DocFormatHandler(), doc([(0, 'Secret')], encrypted=True)) == (
        'encrypted',
        'The DOC document is encrypted',
    )
    assert failure(DocFormatHandler(), xls('Sheet', [['a']])) == ('damaged', 'The DOC document is not readable')


def test_docx_zip_bomb_is_rejected_by_the_decompressed_size_cap() -> None:
    bomb = docx(paragraph(' ' * (4 * 1024 * 1024)))
    handler = DocxFormatHandler(max_decompressed_bytes=1024 * 1024)

    assert len(bomb) < 20 * 1024
    assert failure(handler, bomb) == (
        'too_large',
        'The ZIP container expands beyond the decompressed size limit of 1048576 bytes',
    )


def test_cancellation_during_a_large_file_stops_the_parser_within_100_ms(caplog: pytest.LogCaptureFixture) -> None:
    data = b'name,value\n' + b'apple,1234567890\n' * (50 * 1024 * 1024 // 17)
    source = ResourceSource(name='large.csv', size=len(data), data=data)
    run = RunContext(deps=None, run_id=RunId.new(), conversation_id=ConversationId.new())
    context = ToolExecutionContext(run=run, tool_call_id='read-1')
    limits = ResourceLimits(input_bytes=len(data))

    async def cancel_during_parse() -> float:
        task = asyncio.create_task(CsvFormatHandler().render(source, ResourceRequest(), limits, context))
        await asyncio.sleep(0.05)
        task.cancel()
        cancelled = time.perf_counter()
        with pytest.raises(asyncio.CancelledError):
            await task
        return time.perf_counter() - cancelled

    assert len(data) >= 50 * 1024 * 1024 - 17
    assert asyncio.run(cancel_during_parse()) < 0.1
    assert [record.getMessage() for record in caplog.records if record.name == 'asyncio'] == []
