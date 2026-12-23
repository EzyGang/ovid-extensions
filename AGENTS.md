# Repository Guidelines

## Project

This repository contains the Ovid plugins that EzyGang supports. Each plugin is a separate Python package with one entry point in the `ovid_core.plugins.v1` group. A plugin with Rust code has its own PyO3 extension. Typed Python handlers and plugins connect that code to the `ovid-core` contracts.

All packages have one version and one release tag. The umbrella package `ovid-extensions` contains no code. It has one extra for each plugin, and each extra pins the plugin package to the same version.

Installing a package must not add tools or handlers to an agent. An application enables each plugin in `OvidConfig.plugins`. `ovid-core` never depends on these packages.

## Architecture and dependency rules

Use this dependency direction:

```text
Ovid application
      |
      v
ovid_ext_<plugin> handlers and plugin ------> ovid_core public contracts
      |
      v
private PyO3 module
      |
      v
Rust implementation
```

Place code according to ownership:

- Put parsers, limits, and cancellation checks in Rust.
- Put the `ovid-core` contracts, plugin registration, and error translation in Python.
- Put prompts, permissions, handler selection, and fallback policy in the application.
- Never import `pydantic_ai` or provider SDK runtime types from a plugin.
- A plugin depends on `ovid-core` and on the packages that its own code needs. It declares them in its own `pyproject.toml`, and its Rust crates in its own `Cargo.toml`.
- A plugin never depends on another plugin or on the umbrella package. Code that two plugins need goes to `ovid-core` or to a new shared package.
- Do not depend on `ovid-native` at run time. The handlers receive bytes from a `ResourceSource`. `ovid-native` is in the root `dev` group for end-to-end tests of workspace files.

Keep the PyO3 boundary small. Pass validated scalars, bytes, or purpose-built native values. Return typed native results. Do not send JSON, Pydantic models, agent contexts, or application services through the boundary.

## Folder structure

The repository has this layout. Each plugin is one folder in `plugins/`:

```text
pyproject.toml                        Virtual uv workspace, shared tool settings, and tasks
Cargo.toml                            Cargo workspace with the Rust plugin crates, shared lints
Cargo.lock, uv.lock                   One lock for each workspace
rust-toolchain.toml, rustfmt.toml     Shared Rust toolchain and formatting
scripts/check_versions.py             Version check of CI and the release workflow
extensions/                           Umbrella package `ovid-extensions`, metadata only
plugins/<plugin>/
├── pyproject.toml                    Package `ovid-ext-<plugin>` and its dependencies
├── Cargo.toml                        Rust crate `ovid-ext-<plugin>`, only when the plugin has Rust code
├── src/                              Rust implementation and PyO3 exports, with Rust unit tests in `src/tests/`
├── python/ovid_ext_<plugin>/
│   ├── __init__.py                   The `plugin` entry point object only
│   ├── _native.pyi                   Type declarations for Rust exports
│   └── <module>.py                   Handlers, the plugin class, and the boundary execution
├── tests/                            Python and installed-extension contracts
└── README.md
```

The package of a plugin is `ovid-ext-<plugin>`, the import package is `ovid_ext_<plugin>`, and the private extension is `ovid_ext_<plugin>._native`. The entry point is `<plugin> = "ovid_ext_<plugin>:plugin"`, and the plugin ID is `<plugin>`. Each handler ID starts with `<plugin>.`.

Name the test modules `test_<plugin>_*.py` and the test helpers `<plugin>_*.py`, because pytest imports all test folders into one name space.

Organize code by plugin, not by language-level type. Do not create generic `schemas`, `dto`, `interfaces`, `utils`, or `helpers` packages.

Generated extensions, Python caches, `target/`, `dist/`, and coverage output are build state. Do not edit or commit them.

## Add a plugin

1. Make the folder `plugins/<plugin>/` with `pyproject.toml`, `python/ovid_ext_<plugin>/`, `tests/`, `README.md`, and a copy of `LICENSE`. Use the version of the other packages.
2. For Rust code, add `Cargo.toml` with `version.workspace = true` and `[lints] workspace = true`, and add the folder to the members of the root `Cargo.toml`.
3. The uv workspace finds the folder through `plugins/*`. Add `ovid-ext-<plugin> = { workspace = true }` to `[tool.uv.sources]` of the root `pyproject.toml`.
4. Add the extra `<plugin> = ["ovid-ext-<plugin>==<version>"]` to `extensions/pyproject.toml`, and add it to `ovid-extensions[...]` in the root `dev` group.
5. Add the import package to `known-first-party`, `source_pkgs`, and the ty `root` list. For Rust code, add `maturin develop` for the plugin to the `develop` and `build` tasks.
6. Add the plugin to the `plugin` matrix of `ci.yml`. The release workflow finds Rust plugins and pure Python plugins in `plugins/` without a change. The owner adds the three `Tests and build (<plugin>, <os>)` checks to the required checks of the `Protect main` ruleset.
7. Make a pending publisher on PyPI for `ovid-ext-<plugin>` with this repository, the `build-and-publish.yml` workflow, and the `release` environment. PyPI keeps only one pending publisher for this configuration, so make it only after every earlier package exists on PyPI.
8. Add the plugin to the root README and to `CHANGELOG.md`.

`uv run task versions` fails when a plugin has no umbrella extra or another version.

## Package and version rules

- Every package and the Cargo workspace have the same version. `scripts/check_versions.py` checks the plugin packages, their crates, the umbrella package, and the umbrella pins. In a release run, it also checks that the tag is `v<version>`.
- Cargo generates and commits `Cargo.lock`, and uv generates and commits `uv.lock`. Never edit them by hand.
- Declare the minimum `ovid-core` version in the `pyproject.toml` of each plugin, and no maximum version. The [plugin API v1](https://github.com/EzyGang/ovid-core/blob/main/docs/content/api/plugins.md#plugin-api-v1) stays compatible, and the entry-point group gives the API version of the plugin. Import only names of that API in runtime code. Dependencies resolve from PyPI. Do not add git or path sources outside the workspace sources.
- Pin each direct Rust dependency with `=`. Check the license of each new crate in `cargo tree -e normal`. Report to the owner a crate that is not available under MIT or Apache-2.0.
- A Rust dependency must not build C code on the five wheel targets.
- Follow semantic versioning independently from `ovid-core`.

## Release flow

1. Put the release changes on an `rc/<version>` branch, including the `version` change in every `pyproject.toml`, the umbrella pins, the root `Cargo.toml`, and the `CHANGELOG.md` entry.
2. The owner tags `v<version>` on that branch.
3. The owner runs the manual "Build and Publish" workflow on the tag.
4. The workflow runs the version check with the tag. It builds each pure Python package with `uv build --package`, and five `abi3` wheels and one source distribution for each Rust plugin. Then it checks the exact set of files.
5. One Trusted Publishing upload publishes all files to PyPI. The workflow signs the files with Sigstore and attaches them to the GitHub release of the tag. If a new project has no publisher yet because of the one-pending-publisher limit, its upload fails: add its pending publisher and re-run the failed job. The upload skips the files that already exist.
6. The `rc/<version>` branch merges into `main`.

When a plugin needs a new `ovid-core` version, release `ovid-core` first.

## Development commands

Run commands from the repository root:

```bash
uv sync
uv run task develop
uv run task ruff
uv run task checks
uv run task rust-tests
uv run task tests
uv run task build
```

`uv sync` installs every workspace member through the umbrella extras in the `dev` group. Run `uv run task develop` after changing Rust code and before Python tests that import `_native`.

Each source distribution must contain all Rust source required for its build.

## Python rules

- Target Python 3.14. Use current generic syntax instead of `TypeVar` or `ParamSpec` declarations.
- Annotate every parameter and return value. Parameterize every collection.
- Use a precise type when possible. Use `Any` when the value is truly dynamic. Do not use `object` as a substitute.
- Do not silence ty. Fix the type model or report the blocker.
- Ruff controls formatting: 120-column lines, four spaces, single quotes, and sorted imports.
- Use keyword arguments when a call passes several values.
- Avoid local imports. Break import cycles by changing module boundaries first.
- A plugin package `__init__.py` contains only the `plugin` entry point object.
- Do not define `__all__` or add other package-level re-exports.
- Imports may load the extension but must not start threads, read files, read credentials, or activate tools.
- Run native parsers off the event loop. A cancelled call must stop the parser through its cancel token.
- Raise `ResourceReadError` for expected read failures. Never include file content in errors.
- Keep functions within 40 lines and files within 250 lines unless the behavior cannot be split cleanly.
- Do not create a module-level constant, adapter, helper, or alias with exactly one consumer. Inline it at the use site.
- Add comments or docstrings only when a critical rule is not clear from names and types.

## Naming rules

Start each function and method name with a verb that tells what the function does.

- Use verbs such as `get_`, `build_`, `create_`, `read_`, `parse_`, `render_`, `extract_`, `find_`, `check_`, and `run_`.
- Start a boolean query with `is_`, `has_`, `can_`, or `should_`.
- Rename a hook method `before_*`, `after_*`, or `on_*` to `handle_*`. An example is `handle_before_tool`.
- This rule applies to the public API, private functions, and test helpers.
- These names are exceptions:
  - Python dunder methods, `@property` members, `new`, `from_*`, and `with_*` constructors, pytest fixtures, and `test_*` functions.
  - Rust `new`, `with_*`, `from_*`, `as_*`, `to_*`, and `into_*` functions, simple field getters, PyO3 `#[new]`, and `#[test]` functions.
  - Methods with a name that a third-party base class, protocol, or trait sets, such as `fmt`, `from`, or `default`.

## Rust rules

Target stable Rust with edition 2024. `rustfmt` and Clippy control formatting and linting. The Cargo workspace forbids unsafe Rust.

- Put trait bounds in `where` clauses.
- Return narrow errors for expected failures. Do not panic for input, cancellation, or parse errors.
- Never use `unwrap`, `expect`, `todo!`, `unimplemented!`, or placeholder success values in runtime code.
- Check the cancel token between bounded steps of a long operation.
- Use `.to_owned()` to convert `&str` to `String`.
- Use early returns for failure or absence. Use `match` when both variants have behavior.
- Do not create a `const`, `static`, helper, type alias, or wrapper with exactly one consumer. Inline it at the use site.
- Keep Rust test code out of production modules. The crate root declares only `#[cfg(test)] mod tests;`. Put the tests and test fixtures in `src/tests/`.

Order imports in separate groups: `std`, external crates, `crate`, then local modules. Use one `use` declaration per crate.

Order file contents for a first-time reader:

1. public types
2. public functions
3. private types
4. implementations and private helpers in call order

## PyO3 boundary rules

- Use maturin for a plugin with Rust code, and hatchling for the metadata-only umbrella package.
- Keep each extension private as `ovid_ext_<plugin>._native`.
- Update `_native.pyi` with every Rust export change.
- Keep the wheel compatible with `abi3-py314`.
- Release the GIL for blocking or CPU-bound work.
- Cross the boundary once per result, not once per page, row, or cell.
- Native code is trusted in-process code, not a sandbox.

Declare the module with `#[pymodule(gil_used = true)]` until every export is thread-safe and tested on Python 3.14t.

Supported wheel families are Windows x86-64, Linux manylinux x86-64 and ARM64, and macOS x86-64 and ARM64. Prefer pure-Rust dependencies. A system-library dependency needs a wheel portability plan before it lands.

## Documentation rules

- Use ASD-STE100 Issue 9 as the writing guide.
- Use one term for one meaning. Keep API names and necessary technical nouns exact.
- Use active voice unless the actor is unknown.
- Limit descriptive sentences to 25 words and procedural sentences to 20 words.
- Do not use contractions or semicolons.
- Use a vertical list when a sentence contains several items or actions.
- Record each user-visible change in `CHANGELOG.md`.

## Testing and validation

For each plugin, test:

- Rust success and failure behavior
- each handler against the installed extension
- cancellation of long work
- plugin discovery through the entry point and one read through the Ovid Core `read` tool

Generate fixtures in the tests, or keep each fixture file under 20 KB.

Before completion, run:

```bash
uv run task ruff
uv run task checks
uv run task rust-tests
uv run task develop
uv run task tests
uv run task build
```

The Python layer requires 100% branch coverage over all plugin packages. For release changes, also build each source distribution and a wheel from it in isolation.

Do not weaken checks or thresholds. If a repository problem blocks a check, report the exact blocker.

`uv run task checks` runs the static quality gates, including the Aposlop check.
The check runs `uvx aposlop@latest`, so local runs and CI always use the newest Aposlop release.
Inspect Aposlop findings with `uvx aposlop@latest . --format json`.
Keep production duplicate, complexity, and file-length findings at zero without adding unreviewed ignores or weakening the policy.

# Output guidance

Write for an audience that has no knowledge of this conversation, meaning:

- No leaking of intermediate steps.
- No breadcrumbs.
- Final code, comments, and output should present final data and content with no indication of intermediate steps.
