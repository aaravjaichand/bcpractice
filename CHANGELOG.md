# Changelog

All notable changes to this project are documented in this file. The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.3.0] - 2026-07-21

### Added

- `bcpractice update` command. It checks PyPI for a newer release and upgrades the installation using whichever installer was used (pipx or pip). Source checkouts are pointed at `git pull` instead.
- One-command installer for macOS and Linux: `curl -fsSL https://raw.githubusercontent.com/aaravjaichand/bcpractice/main/install.sh | bash`. It finds Python 3.10+, installs pipx if needed, and installs bcpractice; re-running it updates an existing install.

### Changed

- Generated PDFs are restyled as an AP exam booklet: a cover page with AP-style directions, Times-like `newtx` fonts, one question per page with workspace distributed to fill the page, and running headers with the course and unit. This replaces the colored problem boxes, point values, and scoring table.
- Graphs are restyled to match: black curves on a light gray grid with axis lines through the origin.
- The generation prompt now asks for AP-exam-quality FRQs: parts (a)-(d) that escalate in difficulty, AP command language ("Justify your answer"), clean no-calculator numbers, and theorem citations on table and graph questions.
- If the `newtx` fonts are not installed, bcpractice falls back to the standard LaTeX fonts instead of failing to compile.

## [0.2.0] - 2026-07-21

### Added

- Claude account authentication. A new "Claude account" provider runs generation through the Claude Agent SDK using your existing Claude Code sign-in (`claude /login`), so no API key is required and usage counts against your Claude plan.
- Model selection in `bcpractice setup`, with a curated list per provider and a free-text option for any model ID. A `--model` flag on `generate` overrides the configured model for one run.
- `bcpractice status` command showing the provider, authentication source, model, pdflatex availability, and config location. For the Claude account provider it also verifies authentication live.
- `bcpractice --version` flag.
- Credential validation during setup. API keys are checked with a free API call before being saved; the Claude account option is verified with a minimal test request.
- Environment-variable-only operation now works as documented: exporting `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` is enough to run `generate` without ever running `setup`.

### Changed

- The default Anthropic model is now `claude-sonnet-5`. The previous hardcoded model, `claude-sonnet-4-20250514`, was retired by Anthropic in June 2026 and no longer works.
- Python 3.10 or newer is now required (previously 3.9).
- The pdflatex check now runs before any AI generation. If pdflatex is missing, bcpractice shows install instructions and asks whether to continue with a `.tex` file instead of failing after the problems were already generated.
- `--length` values are validated up front instead of silently falling back to medium.
- Error messages for authentication, rate limit, and billing failures are now specific and actionable instead of a generic error line.
- Config files with unrecognized keys are loaded instead of being silently discarded, so configs written by newer versions remain usable.
- The package version is defined once in `bcpractice/__init__.py` instead of being duplicated in `pyproject.toml`.

### Fixed

- Section titles containing an ampersand (for example "Riemann Sums & Approximations") broke the score table layout in the generated PDF.
- Curly quotes in AI-generated problem text were not converted to LaTeX quoting, due to malformed entries in the character replacement table.
- A missing-output-directory crash in the LaTeX fallback path of `generate`.
- Corrected the author email in the package metadata.

### Removed

- Unused jinja2 dependency.

## [0.1.1] - 2025

- Improved installation documentation and added `python -m bcpractice` support.

## [0.1.0] - 2025

- Initial release: interactive topic selection, OpenAI and Anthropic API key support, LaTeX and PDF output.
