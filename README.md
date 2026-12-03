# Ovid extensions

Ovid extensions that EzyGang publishes. Each folder in `packages/` is one Python package with its own version and its own `ovid_core.plugins.v1` entry point. The packages build on the `ovid-core` plugin and resource contracts and on the published `ovid-native` crates.

The first package is `ovid-ext-documents`, which reads PDF, DOCX, spreadsheet and CSV files through the `ovid-core` `read` tool.
