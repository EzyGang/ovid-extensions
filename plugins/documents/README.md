# ovid-ext-documents

`ovid-ext-documents` is the `documents` plugin for Ovid.
It adds Rust format handlers for PDF, DOCX, DOC, XLSX, XLS, ODS, and CSV files to the Ovid Core `read` tool.

The package needs Python 3.14 and `ovid-core` 0.1.
Wheels contain the native parsers for Linux x86-64 and ARM64, macOS x86-64 and ARM64, and Windows x86-64.
They need no system library.

## Install

```bash
uv add ovid-ext-documents
```

The `documents` extra of `ovid-extensions` installs the same package.
Installing the package does not change an agent.

## Enable the plugin

1. Enable the plugin in `OvidConfig.plugins`.
2. Activate the plugins with `PluginHost`.
3. Give `PluginHost.content_formats` to `AgentFactory`.
4. Give `ReadCapability` to the agent.

```python
from ovid_core.agents import AgentFactory
from ovid_core.config import OvidConfig, PluginConfig
from ovid_core.plugins import PluginHost, discover_plugins


config = OvidConfig(plugins={'documents': PluginConfig()})

async with PluginHost.activate(config, discover_plugins()) as plugins:
    factory = AgentFactory(config=config, content_formats=plugins.content_formats)
```

The `read` tool reads local files only through a `file` scheme handler, for example `WorkspaceFilesCapability` from `ovid-native`.
A scheme handler that returns document bytes, for example a web fetch, also uses the documents handlers.
For the router rules, see the Ovid Core guide [Read resources](https://github.com/EzyGang/ovid-core/blob/main/docs/content/guides/read-resources.md).

## Formats

The plugin registers five format handlers:

| Handler | Formats | Operation | `offset` and `limit` count |
| --- | --- | --- | --- |
| `documents.pdf` | `.pdf`, `application/pdf` | `extract` | Pages |
| `documents.docx` | `.docx` | `extract` | Sections |
| `documents.doc` | `.doc`, `application/msword` (Word 97-2003) | `extract` | Sections |
| `documents.spreadsheet` | `.xlsx`, `.xls`, `.ods` | `table` | Data rows |
| `documents.csv` | `.csv`, `.tsv`, `text/csv`, `text/tab-separated-values` | `table` | Data rows |

Each handler returns Markdown with the `text/markdown` content type:

- A PDF page starts with a `<!-- Page N of M -->` line, followed by the Markdown of the page.
- A DOCX or DOC section starts with a `<!-- Section N of M -->` line. Each heading starts a section. The content before the first heading is the first section. Headings, paragraphs, lists, and tables keep their document order.
- The `undoc` crate reads DOCX and DOC files. A DOCX heading comes from a paragraph style with an outline level, and a DOC heading from a "heading N" style. The result contains no images.
- A spreadsheet or CSV result is a Markdown table. Its first row is the header row of the sheet, and the window counts only the data rows.
- A spreadsheet result starts with a line that names the sheet and all sheets of the workbook. The `sheet` argument of `read` selects a sheet. The default is the first sheet.
- The CSV handler detects the text encoding. A `.tsv` name or the `text/tab-separated-values` media type selects the tab delimiter.

When the result does not contain the last unit, `next_offset` names the first unit of the next window.
The `read` tool then shows the call for the next window.

The handlers also detect their formats from the content when a file has no known extension:

- `%PDF-` at the start of a file selects the PDF handler.
- A ZIP container with a `word/` entry selects the DOCX handler.
- A ZIP container with an `xl/` entry or the ODS `mimetype` entry selects the spreadsheet handler.
- A compound file with a `WordDocument` stream at its root selects the DOC handler. A compound file with a `Workbook` or `Book` stream at its root selects the spreadsheet handler. The first directory sector must be in the first 8 KiB, and the `read` tool gives a handler at most 8 KiB. In many real DOC and XLS files the directory is after the first 8 KiB, so these files need their `.doc` or `.xls` extension.
- A ZIP container with other entries is not a document. The CSV handler does no content detection.

## Limits

The handlers apply the `ResourceLimits` of the `read` tool:

| Limit | Rule |
| --- | --- |
| `pages` | The maximum number of PDF pages or DOCX and DOC sections in one result. |
| `rows` | The maximum number of data rows in one result. |
| `columns` | The maximum number of columns in one table. A line in the result says when columns were cut. |
| `output_chars` | The maximum length of the text. The text keeps whole pages, sections, and rows. Only a first unit that is longer than the limit is cut. |
| `input_bytes` | The router refuses a larger source before the handler reads it. |

The DOCX and spreadsheet handlers check a ZIP container before the parser reads it:

- The sum of the uncompressed entry sizes must be at most 256 MiB.
- Every entry must be stored or deflated.

A DOC file is not a ZIP container, so only the `input_bytes` limit bounds it.
To change the decompressed size limit, give `max_decompressed_bytes` to the handler and register the handler in the application.

An expected failure gives the model a diagnostic text with one of these kinds:

| Kind | Cause |
| --- | --- |
| `unsupported` | The content is not a format of the handler, or a ZIP entry uses an unsupported compression method. |
| `damaged` | The parser cannot read the file. |
| `encrypted` | The PDF, DOC, XLS, or ODS file needs a password. |
| `too_large` | The ZIP container expands beyond the decompressed size limit. |
| `not_found` | The workbook has no sheet with the requested name. |

The parsers run in a worker thread without the Python GIL.
When the `read` call is cancelled, the parser stops at its next check, and the call returns after the parser stops.
The ZIP, spreadsheet row, and CSV parsers check after each bounded step.
The PDF, DOCX, and DOC parsers check before and after the conversion of the document.

## Known limits

The DOCX and DOC handlers use [`undoc`](https://crates.io/crates/undoc) 0.30.0. These upstream limits apply:

- A DOCX paragraph with the built-in style "heading 1" to "heading 9" is a heading only when the style has an outline level. LibreOffice writes "heading 1" without an outline level, so that heading becomes bold text and does not start a section ([iyulab/undoc#16](https://github.com/iyulab/undoc/issues/16)).
- A Word 97-2003 file that macOS writes (TextEdit "Word 97 Format" or `textutil -convert doc`) gives `damaged`, because `undoc` rejects its compound file ([iyulab/undoc#15](https://github.com/iyulab/undoc/issues/15)).
