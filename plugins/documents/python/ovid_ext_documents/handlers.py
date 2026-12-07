from abc import ABC, abstractmethod
from collections.abc import Callable
from functools import partial
from typing import Any, Literal

from ovid_core.read import Resource, ResourceLimits, ResourceRequest, ResourceSource
from ovid_core.tools.base import ToolExecutionContext
from pydantic import JsonValue

from ovid_ext_documents._native import (
    CancelToken,
    DocumentRequest,
    NativeDocumentTable,
    NativeDocumentWindow,
    extract_doc,
    extract_docx,
    extract_pdf,
    read_csv,
    read_spreadsheet,
    sniff_format,
)
from ovid_ext_documents.execution import run_native


MAX_DECOMPRESSED_BYTES = 256 * 1024 * 1024

type NativeParser = Callable[[CancelToken], NativeDocumentWindow | NativeDocumentTable]


class DocumentFormatHandler(ABC):
    """Render one window of a document as Markdown with a Rust parser.

    `offset` and `limit` count pages or sections for the `extract` handlers and data rows for the `table` handlers.
    The text keeps whole units within `limits.output_chars`, and `next_offset` names the first unit after the window.
    `max_decompressed_bytes` bounds the sum of the uncompressed entry sizes of a ZIP container.
    """

    id: str
    media_types: tuple[str, ...]
    extensions: tuple[str, ...]
    operations: tuple[str, ...]
    sniff_bytes: int
    _formats: frozenset[str]
    _unit: Literal['pages', 'rows']

    def __init__(self, *, max_decompressed_bytes: int = MAX_DECOMPRESSED_BYTES) -> None:
        self._max_decompressed_bytes = max_decompressed_bytes

    def matches(self, head: bytes) -> bool:
        return sniff_format(head) in self._formats

    async def render(
        self,
        source: ResourceSource,
        request: ResourceRequest,
        limits: ResourceLimits,
        context: ToolExecutionContext[Any],
    ) -> Resource:
        del context
        document = DocumentRequest(
            await source.read(),
            offset=request.offset or 1,
            limit=request.limit,
            max_units=limits.pages if self._unit == 'pages' else limits.rows,
            max_columns=limits.columns,
            max_chars=limits.output_chars,
            max_decompressed_bytes=self._max_decompressed_bytes,
        )
        result = await run_native(self._parser(document, source, request))

        return Resource(
            text=result.text,
            content_type='text/markdown',
            metadata=_metadata(result),
            offset=result.offset,
            next_offset=result.next_offset,
            total=result.total,
            truncated=result.truncated,
        )

    @abstractmethod
    def _parser(self, document: DocumentRequest, source: ResourceSource, request: ResourceRequest) -> NativeParser: ...


class PdfFormatHandler(DocumentFormatHandler):
    """Render PDF pages as Markdown, one section per page."""

    id = 'documents.pdf'
    media_types = ('application/pdf',)
    extensions = ('.pdf',)
    operations = ('extract',)
    sniff_bytes = 5
    _formats = frozenset({'pdf'})
    _unit = 'pages'

    def _parser(self, document: DocumentRequest, source: ResourceSource, request: ResourceRequest) -> NativeParser:
        return partial(extract_pdf, document)


class DocxFormatHandler(DocumentFormatHandler):
    """Render the headings, paragraphs, lists, and tables of a DOCX document as Markdown in document order.

    Each heading starts a section, and `offset` and `limit` count sections.
    """

    id = 'documents.docx'
    media_types = ('application/vnd.openxmlformats-officedocument.wordprocessingml.document',)
    extensions = ('.docx',)
    operations = ('extract',)
    sniff_bytes = 8192
    _formats = frozenset({'docx'})
    _unit = 'pages'

    def _parser(self, document: DocumentRequest, source: ResourceSource, request: ResourceRequest) -> NativeParser:
        return partial(extract_docx, document)


class DocFormatHandler(DocumentFormatHandler):
    """Render the text of a Word 97-2003 DOC document as Markdown in document order.

    Each heading starts a section, and `offset` and `limit` count sections. A DOC file is not a ZIP container, so
    only the input byte limit of the router bounds it.
    """

    id = 'documents.doc'
    media_types = ('application/msword',)
    extensions = ('.doc',)
    operations = ('extract',)
    sniff_bytes = 8192
    _formats = frozenset({'doc'})
    _unit = 'pages'

    def _parser(self, document: DocumentRequest, source: ResourceSource, request: ResourceRequest) -> NativeParser:
        return partial(extract_doc, document)


class SpreadsheetFormatHandler(DocumentFormatHandler):
    """Render the header row and a window of the data rows of one XLSX, XLS, or ODS sheet as a Markdown table.

    `request.sheet` names the sheet. The default is the first sheet.
    """

    id = 'documents.spreadsheet'
    media_types = (
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'application/vnd.ms-excel',
        'application/vnd.oasis.opendocument.spreadsheet',
    )
    extensions = ('.xlsx', '.xls', '.ods')
    operations = ('table',)
    sniff_bytes = 8192
    _formats = frozenset({'xlsx', 'xls', 'ods'})
    _unit = 'rows'

    def _parser(self, document: DocumentRequest, source: ResourceSource, request: ResourceRequest) -> NativeParser:
        return partial(read_spreadsheet, document, request.sheet)


class CsvFormatHandler(DocumentFormatHandler):
    """Render the header row and a window of the data rows of a CSV or TSV text as a Markdown table.

    The handler detects the text encoding. It does not detect CSV content, so only the media type or the extension
    selects it.
    """

    id = 'documents.csv'
    media_types = ('text/csv', 'text/tab-separated-values')
    extensions = ('.csv', '.tsv')
    operations = ('table',)
    sniff_bytes = 0
    _formats = frozenset()
    _unit = 'rows'

    def _parser(self, document: DocumentRequest, source: ResourceSource, request: ResourceRequest) -> NativeParser:
        tabs = source.media_type == 'text/tab-separated-values' or source.name.lower().endswith('.tsv')
        return partial(read_csv, document, ord('\t' if tabs else ','))


def _metadata(result: NativeDocumentWindow | NativeDocumentTable) -> dict[str, JsonValue]:
    if isinstance(result, NativeDocumentWindow):
        return {}

    return {
        'format': result.format,
        'sheets': list(result.sheets),
        'sheet': result.sheet,
        'encoding': result.encoding,
        'total_columns': result.total_columns,
        'columns_truncated': result.columns_truncated,
    }
