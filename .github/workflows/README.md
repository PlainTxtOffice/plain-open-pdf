---
last_updated: 2026-12-22
version: 0.1.3
description: Platform workflow entrypoints, native runners, setup, and build artifacts.
---

# GitHub Workflows

The public repository runs Windows checks on GitHub-hosted machines.
Linux and macOS are in development. Their source and workflow files stay
in the development repository. The descriptions below cover all three
platforms and identify which workflows are public.

| Platform | Workflow | Runner | Checks and output |
| --- | --- | --- | --- |
| Windows | [CI](ci.yml), [build](windows-build.yml) | Windows | Python lint, types, tests, Markdown; Nuitka standalone artifact |
| Linux | `linux-build.yml` (unpublished) | Ubuntu 24.04 x86-64 | Engine module build, Python checks, desktop keyring and GUI tests; Nuitka standalone archive |
| macOS | `macos-build.yml` (unpublished) | `xcode-27` (macOS 27.0, Apple silicon) | Engine bridge Rust checks, Swift format check, app unit tests; a test summary |

There are no Android or iOS workflows in this repository.

## Triggers and artifacts

- Windows CI runs on pushes to `main`, pull requests, manual requests, and
  calls from another workflow. The Windows build runs manually or on `v*`
  tags and requires CI to pass first.
- The unpublished Linux workflow defines triggers for pushes to `main` and
  pull requests affecting its platform, engine crates, workflow, shared
  source icon, or license. It also defines a manual trigger.
- The unpublished macOS workflow defines triggers for pushes to `main`
  and pull requests affecting its platform, engine crates, or workflow.
  It also defines triggers for `v*` tags and manual runs.

Build artifacts are retained for 30 days. These workflows do not create
GitHub releases or submit applications to stores. Windows and macOS build
jobs emit skip notices when their entrypoint scripts are absent; a skipped
build is not evidence that a platform was compiled.

## Windows

CI and the build use the Python version that `requires-python` in
`platform/windows/pyproject.toml` allows; neither workflow names a version. The
build uses free Nuitka to produce a standalone artifact. Use that
unsigned artifact to check builds; produce Commercial distributions locally.
The licensed Advanced Installer build and its persistent project remain local.

See the [Windows build guide](../../platform/windows/scripts/nuitka/README.md).

## Linux

The workflow installs the Python version that `requires-python` in
`platform/linux/pyproject.toml` allows, compiler and desktop libraries, and the
project's development and build dependencies. It then builds the PDF and OCR
engine module from the Rust crates under `platform/windows/` with
`scripts/build_engine.py` and the runner's Rust toolchain. It runs lint, type,
Markdown, desktop-entry, and regression checks, followed by Secret Service
integration and source GUI tests.

It invokes `scripts/build.py` under Xvfb, then checks the extracted standalone
archive with `scripts/smoke_test.py`. The uploaded artifact is
`plain-open-pdf-linux-x86_64`, containing
`plain-open-pdf-*-linux-x86_64.tar.gz`. Linux setup and checks are defined
directly in the workflow; there is no Linux `scripts/ci.sh` entrypoint.

## macOS

The macOS app is a native Swift app. The workflow invokes its script from
`platform/mac_os/`:

```bash
bash -euo pipefail scripts/ci.sh
```

The script needs Xcode 27.2 or later, because the project is in Xcode's text
format, and selects it when the image's default Xcode is older. It builds the
engine bridge, runs the bridge's Rust tests, Clippy and format check, runs the
Swift format check, and runs the app's unit tests signed to run locally. It
does not make a build for distribution.

Its purpose is to test the app on macOS versions the owner's Mac does not
run. When the image's macOS is older than the project's minimum, the script
builds the bridge and the app for the image's version. The app's minimum
macOS is only lowered to a version whose run passed. The job runs once for
each image in the workflow's matrix. On 2026-12-09 only the `xcode-27` image
(macOS 27.0) had Xcode 27.2; the macOS 26 and macOS 15 images stopped at
Xcode 26 and cannot open the project.

The workflow packages `build/ci-artifacts/` as `build/macos-build.tar.gz`. It
holds `macos-test-summary.txt`: the macOS and Xcode versions, the version the
app was built for, and the test counts.

## Publishing and validation

The `github-repo-upload` selection includes the Windows workflows and the
Windows sources, build scripts, and dependency configuration. The Windows
installer project stays local. The current selection excludes Linux and
macOS source files and their workflows. Earlier GitHub commits still
contain the files published at the time.

Validate workflow syntax with `actionlint` and review each platform's commands.
Local checks do not establish native runtime or packaging support; the hosted
runs do. The Linux workflow first passed on GitHub on 2026-12-10, including
the packaged archive's smoke test.

## References

- [GitHub workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax)
- [GitHub-hosted runner images](https://github.com/actions/runner-images)
