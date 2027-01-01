# Ovid extensions

This repository contains the Ovid plugins that EzyGang supports.
Each plugin is a separate Python package with an entry point in the `ovid_core.plugins.v1` group.
All packages have the same version and one release tag.

| Plugin | Package | Contribution |
| --- | --- | --- |
| `documents` | [`ovid-ext-documents`](plugins/documents/README.md) | Rust format handlers for PDF, DOCX, DOC, XLSX, XLS, ODS, and CSV files in the Ovid Core `read` tool. |
| `github` | [`ovid-ext-github`](plugins/github/README.md) | `pr://` and `issue://` in the Ovid Core `read` tool, for GitHub pull requests and issues. |
| `lsp` | [`ovid-ext-lsp`](plugins/lsp/README.md) | Language server diagnostics after each edit. The model gets only the findings that the edit added. |

The umbrella package `ovid-extensions` contains no code.
It has one extra for each plugin, and each extra pins the plugin package to the same version.

## Install

Install one plugin package:

```bash
uv add ovid-ext-documents
```

Or install it through the umbrella package:

```bash
uv add "ovid-extensions[documents]"
```

The packages need Python 3.14. `ovid-ext-documents` needs `ovid-core` 0.3.0 or later, and `ovid-ext-github` and `ovid-ext-lsp` need `ovid-core` 0.3.1 or later.

## Enable a plugin

Installing a plugin does not change an agent.
The application enables each plugin in `OvidConfig.plugins` and activates the plugins with `PluginHost`:

```python
from ovid_core.agents import AgentFactory
from ovid_core.config import OvidConfig, PluginConfig
from ovid_core.plugins import PluginHost, discover_plugins


config = OvidConfig(plugins={'documents': PluginConfig()})

async with PluginHost.activate(config, discover_plugins()) as plugins:
    factory = AgentFactory(config=config, content_formats=plugins.content_formats)
```

The README of each plugin describes its contributions and its limits.

## Development

See [AGENTS.md](AGENTS.md) for the layout, the repository rules, the commands, and the release flow.
