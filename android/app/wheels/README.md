# pydantic-core for Android

Pydantic 2 is mostly pydantic-core, a Rust extension. Nobody publishes it for
Android (not PyPI, not Chaquopy), so the two files here are compiled by
`.github/workflows/android-wheels.yml`. It uses pydantic-core's own source from
PyPI, GitHub's Rust and Android NDK, and the Python 3.13 that Chaquopy puts in
the app (all three checked against pinned SHA-256 fingerprints). One file is
for phones (`arm64-v8a`), the other for the emulator (`x86_64`).
`build.gradle.kts` points pip here with `--find-links`.

| File | SHA-256 |
|---|---|
| `pydantic_core-2.50.5-cp313-cp313-android_24_arm64_v8a.whl` | `fb04d647a0245b9e12d76ca2536d1ce1506fef381308e4f506a385187f48fa06` |
| `pydantic_core-2.50.5-cp313-cp313-android_24_x86_64.whl` | `fb9d3c7eacf1b95a270fe54899752ebebaf4b7a939473dd184657a4b11f1beec` |

The workflow prints the same fingerprints at the end of its log.

## When pydantic is updated

pydantic pins the exact pydantic-core it needs, and the phone build fails if
this folder doesn't have it. To update:

1. In `android-wheels.yml`, set `PYDANTIC_CORE` and `PYDANTIC_CORE_SHA256`.
   The fingerprint is on the release's PyPI page, under the `.tar.gz` file's
   hashes. Also set the source URL, which PyPI gives on the same page.
2. Run the workflow from the Actions tab, or open a pull request that changes
   it, and download its two `pydantic-core-*` artifacts.
3. Replace the files here, update the table above, and set the same versions
   in `../requirements.txt`.

If Chaquopy moves to a newer Python, update `CHAQUOPY_PYTHON` and its
fingerprints the same way.
