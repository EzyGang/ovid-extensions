# ovid-ext-github

`ovid-ext-github` is the `github` plugin for Ovid.
It lets the Ovid Core `read` tool read GitHub pull requests and issues.
It only reads, and it does not need the `gh` command.

The package needs Python 3.14 and `ovid-core` 0.3.1 or later.
It is pure Python.

## Install

```bash
uv add ovid-ext-github
```

The `github` extra of `ovid-extensions` installs the same package.
Installing the package does not change an agent.

## Use with ovid-code

1. Install the plugin:

   ```bash
   ovid-code plugins install ovid-ext-github
   ```

2. For private repositories, give the plugin a token:

   ```bash
   ovid-code plugins secret github token
   ```

ovid-code keeps the token in its encrypted secret store.
A fine-grained token needs the read permissions "Pull requests", "Issues", and "Contents" for the repositories.

Without a token, the plugin reads public repositories, and GitHub allows 60 requests in one hour.
One read uses one to four requests. A long thread needs one more request for each 100 comments.

To stop the plugin, run `ovid-code plugins disable github`.

## URLs

| URL | Content |
| --- | --- |
| `pr://12` | The pull request with its reviews and comments |
| `pr://12/diff` | The diff of the pull request |
| `issue://12` | The issue with its comments |
| `pr://<owner>/<repo>/12` | An item of another repository |
| `pr://https://github.com/<owner>/<repo>/pull/12` | The item of a link from the browser |

The last two forms also work with `issue://`, and a pull request in these forms can also end with `/diff`.

A URL with only a number uses the first repository that exists in this list:

1. The `default_repo` setting.
2. The Git remote `upstream` of the workspace, then `origin`, then any other remote on github.com.

The text has lines. Select a part with `offset` and `limit`, or with a suffix such as `pr://12/diff:200-400`.
A result that is too long names the call for the next part.

## Approval

The schemes have the `remote` backing, so the `read` tool asks for approval before it calls GitHub.
In ovid-code, an approval for the conversation covers one scheme.
An approval of `pr://` does not cover `issue://`.

Other people write the text of pull requests and issues.
The text can contain instructions that try to control the agent.

## Settings

| Setting | Default | Rule |
| --- | --- | --- |
| `token` | none | A secret. The GitHub token for private repositories and a higher rate limit. |
| `default_repo` | none | The repository of a URL with only a number, for example `EzyGang/ovid-core`. |

## Enable the plugin in another application

1. Enable the plugin in `OvidConfig.plugins`.
2. Activate the plugins with `PluginHost`.
3. Bind the `ovid_core.workspace_root` service, and build the plugin capabilities with `PluginHost.build_capabilities`.

The capability `github.read` adds the scheme handlers `github.pr` and `github.issue`.
The plugin reads the root folder of the workspace only to find its Git remotes.

## Limits

- The plugin reads only github.com.
- It does not search, and it does not list pull requests or issues.
- It does not show if a thread of code comments is resolved, and it does not show the state of the checks.
- It reads at most 1,000 comments of each kind. The heading then tells how many exist.
- GitHub gives no diff for a very large pull request. The read then tells to use `git diff`.
- Each read gets the current text from GitHub. When the text changes between two reads, the line numbers can move.
