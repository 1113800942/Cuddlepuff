# uv (bundled)

Windows releases of Cuddlepuff ship `bin/uv.exe` (uv 0.12.6, https://github.com/astral-sh/uv) so users do not have to install anything:
`Cuddlepuff.bat` uses it to set up the Python environment. uv is dual-licensed under MIT and Apache-2.0 (the two files in this folder).
On macOS, `Cuddlepuff.command` installs uv with the official installer the first time if it is missing.
