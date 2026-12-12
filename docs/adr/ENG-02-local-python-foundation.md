# ENG-02 — Standard-library local verification

**Status.** Implemented for S02.01 within the authorized engineering scope. This decision changes no product policy or repository license.

## Layout and checks

Keep the established `scripts/` CLI entry points and imports, with tests under `tests/`. Put verification tooling under `tools/`. Run from a checkout using CPython's virtual environment. `requirements.txt` locks the empty set of third-party runtime and development packages. The offline install command verifies that manifest without consulting a package index.

The local CI entry point compiles Python sources in memory and checks indentation and whitespace. It runs the full unit suite under an explicit environment without inherited credentials, user site packages, or proxies. A Python audit hook rejects socket connection, DNS, and other common network operations. A startup probe checks that this hook is active. Python subprocesses launched by the current tests inherit the guard. The hook supplements the execution sandbox for these tests. It offers no OS-level confinement for arbitrary processes.

The synthetic fixtures create their own temporary cache database and local inputs. The normalization CLI smoke test runs twice against the fixture, checks a known possession estimate, and verifies bundle reuse. The existing reference CLI fixture checks that the independently built synthetic output is repeatable and readable by the checker. The production cache and held-out records are outside the suite.

## Dependencies and licenses

| Component | Use and license |
| --- | --- |
| CPython and standard library | Runtime, checks, and test framework. The host distribution provides CPython under the PSF license and includes notices for bundled components. |
| SQLite | System library used by Python's `sqlite3`. SQLite core is public domain. The host distributor provides separate packaging notices. |
| pip | Environment bootstrap and manifest verification only. The host or virtual environment provides it under the MIT license and includes its bundled notices. |
| Third-party project packages | None. |

The verified POSIX environment used CPython 3.10.12. The CPython and SQLite notices were reviewed in the host's `/usr/share/doc/python3.10/copyright` and `/usr/share/doc/libsqlite3-0/copyright`, and pip's license was checked against its installed package metadata.

The S07.P02 offline role test also uses Linux Landlock and the host `libseccomp.so.2` through the standard library's `ctypes`. The checked System76 package is libseccomp 2.5.3. Its distribution copyright file identifies LGPL-2.1 for the runtime library. The project uses the installed system library and carries no vendored library code. This is an OS prerequisite for the prospective role test. [Offline verification](../../README.md#s07p02-offline-prospective-foundations)

## Alternatives and trade-offs

A `src/` package with a packaging backend would require a migration of imports and CLI entry points. A separate linter, static type checker, or hosted CI would introduce tools and installation or service requirements. The present standard-library tools cover syntax, whitespace, and behavioral regression checks for the current scripts. No static type checker is configured. Revisit packaging, analysis tooling, and hosted checks when project interfaces or dependencies require them. [Local verification commands](../../README.md#local-verification)
