# Changelog

This file records the changes of each release of the repository.
All packages have the same version, and the packages use semantic versioning.

## 0.1.0

### Added

- The umbrella package `ovid-extensions`, without code, with the extra `documents` that installs `ovid-ext-documents` 0.1.0.
- The package `ovid-ext-documents` with the `documents` plugin. Its entry point is `documents = "ovid_ext_documents:plugin"` in the `ovid_core.plugins.v1` group.
- The format handlers `documents.pdf`, `documents.docx`, `documents.spreadsheet`, and `documents.csv` for the Ovid Core `read` tool.
- Rust parsers for PDF, DOCX, XLSX, XLS, ODS, and CSV in one `abi3-py314` extension, without system libraries.
- Content detection for PDF, DOCX, XLSX, XLS, and ODS. DOCX, XLSX, and ODS detection reads the entry names of the ZIP container.
- Page, section, row, column, and output text limits, with `next_offset` for the next window.
- A decompressed size limit for ZIP containers, and the `unsupported`, `damaged`, `encrypted`, `too_large`, and `not_found` error kinds.
- Cooperative cancellation of the parsers.
