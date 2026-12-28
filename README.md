# Note Ingest

Note Ingest processes recordings and presentations into Obsidian Markdown notes.
It can also package project artifacts as a `.7z` archive.

## Set up a host

Use Debian or Ubuntu with Bash and Python 3.12. Run these commands from the
repository root after cloning it.

```bash
bash install_dependencies.sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
```

Set `OPENAI_API_KEY` in `.env` for summarization. The summarizer sends
transcript and presentation text to the OpenAI API. You can also export the
settings from your shell or service environment. If present, `.env` is sourced
as Bash and its assignments override inherited settings.

Transcription defaults to the `large-v3` Whisper model on CUDA and requires a
compatible NVIDIA driver and CUDA libraries for CTranslate2. Set
`WHISPER_DEVICE=cpu` in `.env` on a CPU-only host. Set
`WHISPER_MODEL_NAME=small` if you want to use less memory and trade some
transcription accuracy for speed. The first transcription downloads the
selected model from Hugging Face.

## Run the pipeline

Place a recording, presentation, or archive in
`projects/<type>/<project>/source/`. Choose one of the source types defined in
`instructions/`: `defense`, `higher_seminar`, `lecture`, `podcast`, `seminar`,
or `talk`. For example:

```bash
mkdir -p projects/lecture/example/source
cp /path/to/recording.mp3 projects/lecture/example/source/
bash scripts/run_pipeline.sh
```

The runner creates `logs/` and `projects/` if needed and processes up to one
eligible project per stage each time it runs. The stages create project
subdirectories as needed. Look under the project's `export/notes/` for the
Markdown note and `export/` for the archive. Stage logs are written to
`logs/`.

The shell scripts resolve paths from the checkout, so schedulers can invoke
them by absolute path from any working directory.

## Integrate with n8n

`bash scripts/find_ready_artifacts.sh` lists ready exports as tab-separated
rows containing the project directory, artifact type, artifact path, and
filename. The external workflow records successful delivery by creating
`state/n8n_summary_done` and, for projects marked `state/archive_expected`,
`state/n8n_archive_done`.

`bash scripts/cleanup_projects.sh` removes eligible project directories
24 hours after delivery, including their input files. A
`state/cleanup_locked` file protects a project from scheduled cleanup. Set
up the n8n workflow separately and point it at the paths on the new host.

## Versioning

Run `bash scripts/run_pipeline.sh --version` to print the version recorded in
`VERSION`. Project changes are recorded in [CHANGELOG.md](CHANGELOG.md).

Use Semantic Versioning and collect upcoming changes under **Unreleased**.
When preparing a release, update `VERSION`, move the pending entries into a
section for that version, and tag the release commit with the matching
`vMAJOR.MINOR.PATCH` Git tag.
