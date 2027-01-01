# Changelog

## Unreleased

### Added

- Add a Linux service setup script that provisions the `noteingest` account
  and configures pipeline and cleanup jobs in its crontab.
- Add sanitized n8n workflow exports for Google Drive intake and delivery.
- Allow Linux setup to grant a separate n8n SSH login access to existing and
  future projects.
- License Note Ingest under the MIT License.
- Run advisory CI for non-documentation pushes to `main`, including a
  presentation OCR smoke test.

### Fixed

- Give the sudo caller ownership of a root-owned Git checkout during setup.

### Security

- Update certifi, filelock, and Pillow to address published vulnerabilities.

## 0.1.0

### Added

- Process recordings and presentations into Obsidian Markdown notes and package
  project artifacts as `.7z` archives.
- List exports for n8n delivery and clean up delivered projects after 24 hours.
- Document host setup and provide an example environment file for OpenAI,
  Whisper, CUDA, and Hugging Face.
- Record the project version in `VERSION` and expose it through the pipeline
  runner's `--version` option.

### Changed

- Resolve pipeline paths from the checkout and create `logs/` and `projects/`
  on demand.
- Support CPU transcription alongside the existing CUDA default.
- Update the PyAV pin to `18.1.1` to replace the yanked `18.1.0` release.
