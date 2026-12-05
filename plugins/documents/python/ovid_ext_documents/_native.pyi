from typing import Literal, final

type NativeDocumentFormat = Literal['pdf', 'docx', 'doc', 'xlsx', 'xls', 'ods']

@final
class CancelToken:
    def __init__(self) -> None: ...
    def cancel(self) -> None: ...

@final
class DocumentRequest:
    def __init__(
        self,
        data: bytes,
        *,
        offset: int,
        limit: int | None,
        max_units: int,
        max_columns: int,
        max_chars: int,
        max_decompressed_bytes: int,
    ) -> None: ...

@final
class NativeDocumentWindow:
    text: str
    offset: int
    next_offset: int | None
    total: int
    truncated: bool

@final
class NativeDocumentTable:
    text: str
    offset: int
    next_offset: int | None
    total: int
    truncated: bool
    format: Literal['csv', 'xlsx', 'xls', 'ods']
    sheets: list[str]
    sheet: str | None
    encoding: str | None
    total_columns: int
    columns_truncated: bool

class NativeDocumentError(Exception): ...

def sniff_format(head: bytes) -> NativeDocumentFormat | None: ...
def extract_pdf(request: DocumentRequest, cancel: CancelToken) -> NativeDocumentWindow: ...
def extract_docx(request: DocumentRequest, cancel: CancelToken) -> NativeDocumentWindow: ...
def extract_doc(request: DocumentRequest, cancel: CancelToken) -> NativeDocumentWindow: ...
def read_spreadsheet(request: DocumentRequest, sheet: str | None, cancel: CancelToken) -> NativeDocumentTable: ...
def read_csv(request: DocumentRequest, delimiter: int, cancel: CancelToken) -> NativeDocumentTable: ...
