# ovid-extensions

`ovid-extensions` installs the Ovid plugins that EzyGang supports.
It contains no code. Each extra installs one plugin package with the same version.

| Extra | Package | Plugin ID |
| --- | --- | --- |
| `documents` | `ovid-ext-documents` | `documents` |
| `github` | `ovid-ext-github` | `github` |
| `lsp` | `ovid-ext-lsp` | `github` | `ovid-ext-github` | `github` |
| `lsp` |

```bash
uv add "ovid-extensions[documents]"
```

Installing a plugin does not change an agent.
The application enables each plugin in `OvidConfig.plugins`.
For the plugins and their setup, see the [repository README](https://github.com/EzyGang/ovid-extensions).
