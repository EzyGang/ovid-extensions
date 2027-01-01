# Changelog

This file records the changes of each release of the repository.
All packages have the same version, and the packages use semantic versioning.

## 0.4.0

### Added

- The package `ovid-ext-github` with the `github` plugin. Its entry point is `github = "ovid_ext_github:plugin"` in the `ovid_core.plugins.v1` group.
- The schemes `pr://` and `issue://` in the Ovid Core `read` tool. A pull request has its description, reviews, comments, and comments on the code. `pr://12/diff` gives its diff.
- A URL with only a number uses the `default_repo` setting, or the GitHub remote of the workspace.
- The secret `token` setting for private repositories.
- The extra `github` of the umbrella package `ovid-extensions`, which installs `ovid-ext-github` 0.4.0.

### Changed

- The extras `documents` and `lsp` of the umbrella package `ovid-extensions` install `ovid-ext-documents` 0.4.0 and `ovid-ext-lsp` 0.4.0. These two packages have no other change.

## 0.3.1

### Fixed

- `ovid-ext-documents` reads a Word 97-2003 file that macOS writes. Before, the file gave `damaged` ([iyulab/undoc#15](https://github.com/iyulab/undoc/issues/15)).
- A DOCX paragraph with the built-in style "heading 1" to "heading 6" and no outline level, as LibreOffice writes it, is a heading and starts a section ([iyulab/undoc#16](https://github.com/iyulab/undoc/issues/16)).

### Changed

- `ovid-ext-documents` uses `undoc` 0.31.1.
- `ovid-ext-documents` requires `ovid-core` 0.3.0 or later, and `ovid-ext-lsp` requires `ovid-core` 0.3.1 or later. The maximum version is gone. Before, both worked only with `ovid-core` 0.3.
- `ovid-ext-lsp` uses the service `ovid_core.workspace_root` instead of the complete workspace session of `ovid-native`. An application must bind this service.
- The extras of the umbrella package `ovid-extensions` install `ovid-ext-documents` 0.3.1 and `ovid-ext-lsp` 0.3.1.

## 0.3.0

### Added

- The package `ovid-ext-lsp` with the `lsp` plugin. Its entry point is `lsp = "ovid_ext_lsp:plugin"` in the `ovid_core.plugins.v1` group.
- The capability `lsp.diagnostics`. Its agent hook gets the diagnostics of each edited file from a language server and adds the new findings to the edit result. A late verdict goes to the run as a new message. All agents of one workspace root share the state of the files.
- A server registry with 18 servers for Python, TypeScript and JavaScript, Rust, Go, C and C++, Java, C#, Kotlin, Ruby, PHP, Lua, shell scripts, YAML, Zig, Swift, Elixir and Terraform. Each server has an install command. `ty`, `pyright`, `typescript-language-server` and `rust-analyzer` also have a supported version range.
- The `servers` setting. It adds a server with a full definition, changes the fields of a built-in server, or turns a server off.
- The `trusted_roots` setting. Servers that run project code and project-local binaries are used only in a trusted root.
- The extra `lsp` of the umbrella package `ovid-extensions`, which installs `ovid-ext-lsp` 0.3.0.
- A Ruff check that stops a plugin from importing `ovid_native` or `pydantic_ai`.

### Changed

- `ovid-ext-documents` and `ovid-ext-lsp` require `ovid-core` 0.3. Earlier versions of `ovid-ext-documents` work only with `ovid-core` 0.2 or 0.1.
- The extra `documents` of the umbrella package `ovid-extensions` installs `ovid-ext-documents` 0.3.0.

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
