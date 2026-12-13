from importlib.metadata import version
from typing import Literal

from ovid_core.models import BaseModel
from ovid_core.plugins import ScopedPluginRegistrar

from ovid_ext_documents.handlers import (
    CsvFormatHandler,
    DocFormatHandler,
    DocxFormatHandler,
    PdfFormatHandler,
    SpreadsheetFormatHandler,
)


class DocumentsPlugin:
    """Register the PDF, DOCX, DOC, spreadsheet, and CSV format handlers for the `read` tool."""

    id = 'documents'
    api_version: Literal[1] = 1
    config_model: type[BaseModel] | None = None

    @property
    def version(self) -> str:
        return version('ovid-ext-documents')

    def register(self, registrar: ScopedPluginRegistrar) -> None:
        handlers = (
            PdfFormatHandler(),
            DocxFormatHandler(),
            DocFormatHandler(),
            SpreadsheetFormatHandler(),
            CsvFormatHandler(),
        )
        for handler in handlers:
            registrar.register_content_format(handler)
