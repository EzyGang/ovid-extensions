# ovid-ext-lsp

`ovid-ext-lsp` is the `lsp` plugin for Ovid.
After each edit, it gets the diagnostics of the edited files from a language server.
It gives the model only the findings that the edit added.

The package needs Python 3.14 and `ovid-core` 0.3.
It is pure Python.
It does not install a language server.

## Install

```bash
uv add ovid-ext-lsp
```

The `lsp` extra of `ovid-extensions` installs the same package.
Installing the package does not change an agent.

## Use with ovid-code

1. Install the plugin:

   ```bash
   ovid-code plugins install ovid-ext-lsp
   ```

2. Install a language server. The [Servers](#servers) table gives the install commands.
3. Optional: set the plugin in `~/.ovid/settings.toml`.

This example lets servers that run project code start under `~/Projects`.
It also gives `pyright` the path of its binary:

```toml
[plugins.entries.lsp.config]
trusted_roots = ["~/Projects"]
grace_ms = 800

[plugins.entries.lsp.config.servers.pyright]
command = "/opt/homebrew/bin/pyright-langserver"
args = ["--stdio"]
```

To stop the plugin, run `ovid-code plugins disable lsp`.

For other hosts, install the umbrella extra:

```bash
pip install "ovid-extensions[lsp]"
```

## Enable the plugin

1. Enable the plugin in `OvidConfig.plugins`.
2. Activate the plugins with `PluginHost`.
3. Bind the `ovid_native.workspace` service, API version 10, and build the plugin capabilities with `PluginHost.build_capabilities`.

```python
from ovid_core.config import OvidConfig, PluginConfig
from ovid_core.plugins import PluginHost, discover_plugins
from ovid_core.services import AgentServices
from ovid_native.workspace.service import NativeWorkspaceSession, create_workspace_binding


config = OvidConfig(plugins={'lsp': PluginConfig(config={'trusted_roots': ['~/Projects']})})
workspace = NativeWorkspaceSession(root=project_root)

async with PluginHost.activate(config, discover_plugins()) as plugins:
    capabilities = plugins.build_capabilities(services=AgentServices((create_workspace_binding(workspace),)))
```

The capability `lsp.diagnostics` adds one agent hook. The hook sees the tool calls of all capabilities of the agent.
All agents of one workspace root share the kept texts, the baselines, and the pending checks.
The plugin reads only the `root` of the workspace service.
A workspace without a root gets no hook.

## Settings

| Setting | Default | Rule |
| --- | --- | --- |
| `servers` | `{}` | An override for each server ID, with `command`, `args`, and `disabled`. |
| `trusted_roots` | `()` | The folders in which servers can run project code and project-local binaries. |
| `grace_ms` | `500` | The time that an edit result waits for the diagnostics. |
| `max_diagnostics_per_file` | `20` | The maximum number of findings for one file. A last line gives the count of the other findings. |
| `min_severity` | `error` | The lowest severity that the plugin reports: `error` or `warning`. |
| `idle_stop_seconds` | `600` | The idle time after which a server process stops. |

## Servers

The package contains one registry of servers.
For each file extension, the plugin tries the servers in this order:

| Server ID | Files | Command | Runs project code | Supported versions | Install |
| --- | --- | --- | --- | --- | --- |
| `ty` | `.py`, `.pyi` | `ty server` | No | `>=1.4.0,<2.0.0` | `uv tool install ty@1.4.0` |
| `pyright` | `.py`, `.pyi` | `pyright-langserver --stdio` | No | `>=1.1.414,<2.0.0` | `npm install --global pyright@1.1.414` |
| `typescript-language-server` | `.ts`, `.mts`, `.cts`, `.tsx`, `.js`, `.mjs`, `.cjs`, `.jsx` | `typescript-language-server --stdio` | Yes | `>=6.0.0,<7.0.0` | `npm install --global typescript-language-server@6.1.0 typescript` |
| `rust-analyzer` | `.rs` | `rust-analyzer` | Yes | `>=1.97.0,<2.0.0` | `rustup component add rust-analyzer` |

When a server is not installed, the plugin gives one notice with the install command.
Then the next server of the file gets the file.
When the version of a server is not in the supported range, the plugin gives one notice and uses the server.

The plugin starts one process for each server and root.
The root is the nearest folder above the file, in the workspace, that contains a root marker of the server.
When no folder contains a marker, the root is the workspace root.

## Trust

Language servers can run code of the project:

- `typescript-language-server` loads TypeScript and its plugins from `node_modules`.
- `rust-analyzer` runs build scripts and procedural macros.

The plugin applies these rules:

- A server command comes only from the registry or from the `servers` setting.
- A server that runs project code starts only in a root in `trusted_roots`.
- The plugin finds project-local binaries in `node_modules/.bin`, `.venv/bin`, and `.venv/Scripts` only in a root in `trusted_roots`. In other roots, it uses only `PATH` and the `servers` setting.

ovid-code applies the project settings only in a trusted project.
A plugin entry in the user settings applies in all folders.
Thus, keep `trusted_roots` in the user settings small.

## Diagnostics after an edit

Before a tool call with a `path` argument, the plugin keeps the text of that file, when the file has a server.
After the call, the plugin reads the `changes` list in the metadata of the result:

- It skips a `delete` change, and tells the servers that the file is closed.
- It uses the `destination` of a `move` change.
- Paths are relative to the workspace root.

The baseline of a file is the last verdict of the same server for that file.
At the first edit of a file with kept text, the server first checks the kept text.
A file without kept text, for example a new file, has an empty baseline.

A finding is new when the baseline does not have it.
The plugin compares the severity, the code, and the message, with counts.
Thus, a finding that only moved to another line is not new, and a fixed error is not reported.

When the verdict arrives in `grace_ms`, the plugin adds a `Diagnostics:` block to the text of the result.
Each finding has one line, sorted by line:

```text
src/app.py:12:5: error[invalid-assignment] Object of type `str` is not assignable to `int` (ty)
```

When the verdict is late, the result gets one line that tells that the diagnostics are pending.
When the verdict arrives, the plugin sends its new findings to the run as a new message.
The message gives the file and the tool call ID of the edit.
A newer edit of the same file cancels the older pending verdict.
The newer verdict then compares with the baseline of the older edit.

## Limits

- A server request times out after 30 seconds. After one restart, a server that fails again is broken for its root, and the next server gets the files.
- The plugin keeps each edited file open in its server. When another tool, for example `bash`, changes the file, the server keeps the text of the last edit until the next edit of the file.
- The plugin reports only files that an edit tool changed. It does not report the diagnostics of the workspace.
- A result with content that is not text gets no block. A late verdict of that edit still arrives as a message.
- In ovid-code, the project settings of a folder that the user trusted can replace the plugin settings, also `servers` and `trusted_roots`.
