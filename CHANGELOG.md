# Changelog

This file records the changes of each release of the repository.
All packages have the same version, and the packages use semantic versioning.

## 0.2.0

### Changed

- `ovid-ext-documents` requires `ovid-core` 0.2. Version 0.1.0 works only with `ovid-core` 0.1.
- The extra `documents` of the umbrella package `ovid-extensions` installs `ovid-ext-documents` 0.2.0.

## 0.1.0

### Added

- The umbrella package `ovid-extensions`, without code, with the extra `documents` that installs `ovid-ext-documents` 0.1.0.
- The package `ovid-ext-documents` with the `documents` plugin. Its entry point is `documents = "ovid_ext_documents:plugin"` in the `ovid_core.plugins.v1` group.
- The format handlers `documents.pdf`, `documents.docx`, `documents.doc`, `documents.spreadsheet`, and `documents.csv` for the Ovid Core `read` tool.
- Rust parsers for PDF, DOCX, DOC (Word 97-2003), XLSX, XLS, ODS, and CSV in one `abi3-py314` extension, without system libraries. The `undoc` crate reads DOCX and DOC, with headings, paragraphs, lists, and tables.
- Content detection for PDF, DOCX, DOC, XLSX, XLS, and ODS. DOCX, XLSX, and ODS detection reads the entry names of the ZIP container. DOC and XLS detection reads the root streams of the compound file.
- Page, section, row, column, and output text limits, with `next_offset` for the next window.
- A ZIP pre-check before the DOCX and spreadsheet parsers: a decompressed size limit, and only stored or deflated entries. The `unsupported`, `damaged`, `encrypted`, `too_large`, and `not_found` error kinds.
- Cooperative cancellation of the parsers.
