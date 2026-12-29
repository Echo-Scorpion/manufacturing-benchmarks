# Build and verify a local candidate

Work from a clean checkout of the intended commit. Verify the version in [pyproject.toml](../pyproject.toml) and [the Python package](../mfgbench/__init__.py). Use Python 3.11 or later with SQLite and Node 22.21.1 or a newer runtime with native TypeScript support. The source checkout contains the build backend. No dependency download or registry login is needed.

## Build twice

Use new output directories. The builder refuses to replace previous observations or packages.

```sh
python tools/ci.py --record work/ci.json
python tools/package.py --out dist/first
python tools/package.py --out dist/second
```

Both builds print two SHA-256 values. Compare like filenames across builds with the same version and source bytes. The two source archives must agree, and the two wheels must agree. Check the same values against `archive_sha256` and `wheel_sha256` in the CI record. A mismatch stops the candidate review.

The source ZIP contains the [allowlisted files](../tools/package.py) and a SHA256SUMS list. The wheel includes its RECORD file, the Apache-2.0 license expression, and unmodified LICENSE and NOTICE files under the distribution's `.dist-info/licenses/` directory. The test suite verifies all wheel entries and the source file list. Keep the ordinary JSON baseline and both language ports in the candidate.

## Check the package as a recipient

Extract the source ZIP into a new directory and run the [five-part example](../README.md#try-five-parts) and `python -m mfgbench check --independent` there. To exercise the installed command, activate a fresh virtual environment. From the original checkout run the following for version 1.0.0.

```sh
python -m pip install --no-index --no-deps dist/first/mfgbench-1.0.0-py3-none-any.whl
python -m pip check
mfgbench check --independent
```

Run the final command again outside the source tree. Check that the reported source fingerprint, six original answers, ten delivery checkpoints and 28 rejected corruptions agree. This fingerprint covers the runtime and fixtures. A documentation or packaging edit can change an archive digest without changing that fingerprint.

## Before any release

1. Inspect the candidate's commit history, tracked paths, distribution contents, license texts, attribution and [data provenance](PROVENANCE.md). Exclude private exports, credentials, machine reports and externally supplied binaries.
2. Check the exact commit's CI status. The repository workflow runs correctness and packaging checks only. On private repositories, a maintainer can dispatch it manually after checking runner availability and cost. Automatic jobs run for public main pushes and pull requests. A skipped or unavailable job supplies no hosted test evidence.
3. If making a performance claim, qualify the exact candidate under the [reproduction plan](REPRODUCE.md). A quick install, hosted CI run or old evidence file cannot support a new speed claim.
4. If a check fails, preserve the failing observation, correct the cause and repeat from a fresh checkout. Keep any previously accepted artifact unchanged.

The build process ends with local files. Repository visibility, release authorization, tagging, signing and any registry upload are separate decisions. The workflow does not publish packages.
