# Repository Guidelines

## Project

`ovid-extensions` contains the Ovid plugins that EzyGang supports. Each plugin is an entry point in the `ovid_core.plugins.v1` group. One PyO3 extension contains the Rust code of all plugins. Typed Python handlers and plugins connect that code to the `ovid-core` contracts.

Keep this as one distribution with one version and one release tag. Do not split a plugin into a separate Python package. Every wheel must expose the same native surface.

Installing this package must not add tools or handlers to an agent. An application enables each plugin in `OvidConfig.plugins`. `ovid-core` never depends on this package.

## Architecture and dependency rules

Use this dependency direction:

```text
Ovid application
      |
      v
ovid_extensions plugins and handlers ------> ovid_core public contracts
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
- Never import `pydantic_ai` or provider SDK runtime types from `ovid-extensions`.
- Do not depend on `ovid-native` at run time. The handlers receive bytes from a `ResourceSource`. `ovid-native` is a development dependency for end-to-end tests of workspace files.

Keep the PyO3 boundary small. Pass validated scalars, bytes, or purpose-built native values. Return typed native results. Do not send JSON, Pydantic models, agent contexts, or application services through the boundary.

## Folder structure

Mirror each plugin across Rust, Python, and tests:

```text
src/
├── <plugin>/                         Rust implementation and PyO3 exports
└── lib.rs                            Private extension module
python/ovid_extensions/
├── <plugin>/                         Handlers, the plugin, and the entry point object
├── _native.pyi                       Type declarations for Rust exports
└── __init__.py                       Empty by design
tests/
└── test_<plugin>_*.py                Python and installed-extension contracts
```

The entry point of a plugin is `ovid_extensions.<plugin>:plugin`, and the plugin ID is `<plugin>`. Each handler ID starts with `<plugin>.`.

Organize code by plugin, not by language-level type. Do not create generic `schemas`, `dto`, `interfaces`, `utils`, or `helpers` packages. Add shared code only after more than one plugin needs it.

Generated extensions, Python caches, `target/`, `dist/`, and coverage output are build state. Do not edit or commit them.

## Package and version rules

- The distribution is `ovid-extensions`.
- The import package is `ovid_extensions`.
- The private extension is `ovid_extensions._native`.
- Keep the versions in `pyproject.toml` and `Cargo.toml` equal.
- Cargo generates and commits `Cargo.lock`, and uv generates and commits `uv.lock`. Never edit them by hand.
- Declare the supported `ovid-core` range in `pyproject.toml`. Dependencies resolve from PyPI. Do not add git or path sources.
- Pin each direct Rust dependency with `=`. Check the license of each new crate in `cargo tree -e normal`. Report to the owner a crate that is not available under MIT or Apache-2.0.
- A Rust dependency must not build C code on the five wheel targets.
- Follow semantic versioning independently from `ovid-core`.

## Release flow

1. Put the release changes on an `rc/<version>` branch, including the `version` change in `pyproject.toml` and `Cargo.toml` and the `CHANGELOG.md` entry.
2. The owner tags `v<version>` on that branch.
3. The owner runs the manual "Build and Publish" workflow on the tag.
4. The workflow checks the tag with `uv version --short`, builds five `abi3` wheels and one source distribution, and checks the six files.
5. The workflow publishes to PyPI with Trusted Publishing, signs the files with Sigstore, and attaches them to the GitHub release of the tag.
6. The `rc/<version>` branch merges into `main`.

When a plugin needs a new `ovid-core` version, release `ovid-core` first.

## Development commands

Run commands from the repository root:

```bash
uv sync
uv run maturin develop
uv run task ruff
uv run task ty-lint
uv run task rust-lint
uv run task rust-tests
uv run task tests
uv run task checks
uv run task build
```

Run `uv run maturin develop` after changing Rust exports and before Python tests that import `_native`.

Each source distribution must contain all Rust source required for its build.

## Python rules

- Target Python 3.14. Use current generic syntax instead of `TypeVar` or `ParamSpec` declarations.
- Annotate every parameter and return value. Parameterize every collection.
- Use a precise type when possible. Use `Any` when the value is truly dynamic. Do not use `object` as a substitute.
- Do not silence ty. Fix the type model or report the blocker.
- Ruff controls formatting: 120-column lines, four spaces, single quotes, and sorted imports.
- Use keyword arguments when a call passes several values.
- Avoid local imports. Break import cycles by changing module boundaries first.
- Keep `python/ovid_extensions/__init__.py` empty. A plugin package `__init__.py` contains only the entry point object.
- Do not define `__all__` or add other package-level re-exports.
- Imports may load the extension but must not start threads, read files, read credentials, or activate tools.
- Run native parsers off the event loop. A cancelled call must stop the parser through its cancel token.
- Raise `ResourceReadError` for expected read failures. Never include file content in errors.
- Keep functions within 40 lines and files within 250 lines unless the behavior cannot be split cleanly.
- Do not create a module-level constant, adapter, helper, or alias with exactly one consumer. Inline it at the use site.
- Add comments or docstrings only when a critical rule is not clear from names and types.

## Rust rules

Target stable Rust with edition 2024. `rustfmt` and Clippy control formatting and linting. The crate forbids unsafe Rust.

- Put trait bounds in `where` clauses.
- Return narrow errors for expected failures. Do not panic for input, cancellation, or parse errors.
- Never use `unwrap`, `expect`, `todo!`, `unimplemented!`, or placeholder success values in runtime code.
- Check the cancel token between bounded steps of a long operation.
- Use `.to_owned()` to convert `&str` to `String`.
- Use early returns for failure or absence. Use `match` when both variants have behavior.
- Do not create a `const`, `static`, helper, type alias, or wrapper with exactly one consumer. Inline it at the use site.
- Keep Rust test bodies out of production modules. Declare focused sibling test modules from the owning `mod.rs`.

Order imports in separate groups: `std`, external crates, `crate`, then local modules. Use one `use` declaration per crate.

Order file contents for a first-time reader:

1. public types
2. public functions
3. private types
4. implementations and private helpers in call order

## PyO3 boundary rules

- Use maturin as the only Python build backend.
- Keep the extension private as `ovid_extensions._native`.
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
uv run maturin develop
uv run task tests
uv run task build
```

The Python layer requires 100% branch coverage. For release changes, also build the source distribution and a wheel from it in isolation.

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
