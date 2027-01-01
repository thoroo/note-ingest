# Note Ingest

[![CI](https://github.com/thoroo/note-ingest/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/thoroo/note-ingest/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python)](https://www.python.org/downloads/)
[![MIT License](https://img.shields.io/badge/License-MIT-blue)](LICENSE)

Note Ingest is a Linux pipeline that processes recordings and presentations
into Obsidian Markdown notes. It can also package project artifacts as a
`.7z` archive.

## Set up a Linux host

The installer targets Debian and Ubuntu with Bash and Python 3.12 or newer.
For a scheduled installation, clone into a path the service account can
traverse, such as `/opt/note-ingest`.

```bash
sudo git clone https://github.com/thoroo/note-ingest.git /opt/note-ingest
cd /opt/note-ingest
bash install_dependencies.sh
sudo bash scripts/setup_service.sh
sudoedit /opt/note-ingest/.env
sudo systemctl enable --now cron
```

The setup script creates the `noteingest` system account if needed, prepares
the virtual environment, and adds missing jobs to that account's crontab.
The pipeline runs every five minutes and cleanup runs daily at 03:00 in the
host's local time. Re-running setup keeps existing jobs for the same checkout
and preserves unrelated crontab entries. Use `sudo crontab -u noteingest -l`
to check the installed schedule.

For the installation above, root owns the checkout and its code.
`noteingest` owns the generated `.env`, `.venv/`, `logs/`, and `projects/`.

On an existing host, run setup from the installed checkout. The account needs
read access to the code and `.env`, and write access to `logs/` and
`projects/`. If you move a scheduled checkout, update the existing crontab
paths. A host that already has a Note Ingest systemd timer should keep that
timer disabled when using cron.

### Set up for manual runs

To run under your own Linux account, use these commands from your checkout.

```bash
bash install_dependencies.sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
```

Set `OPENAI_API_KEY` in `.env` for summarization. The summarizer sends
transcript and presentation text to the OpenAI API. You can also export the
settings from your shell or service environment. If present, `.env` is sourced
as Bash and its assignments override inherited settings. For scheduled runs,
put settings in the installed checkout's `.env` file.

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

The deployment uses two scheduled n8n workflows. Intake moves files from a
Google Drive inbox to the Linux host. Cron runs Note Ingest as
`noteingest`. Delivery sends the resulting Markdown notes and archives to
Google Drive and acknowledges each successful upload. Both workflows can
send Discord notifications.

### Configure the workflows

1. Complete [Linux setup](#set-up-a-linux-host). Import
   [Drive Intake](n8n/workflows/intake.json) and
   [Drive Delivery](n8n/workflows/delivery.json) into n8n. The workflows are
   supplied inactive. Select credentials for the Google Drive, SSH, and
   Discord nodes in your instance.
   [n8n workflow import and export](https://docs.n8n.io/build/manage-workflows/export-and-import/).

2. Replace the three Google Drive folder ID placeholders as shown below.
   Grant the Drive credential permission to list,
   download, and delete files in the inbox and create files in both
   destinations. Create source-type subfolders under the inbox root. Use
   names that match the stems of the JSON files in `instructions/`, such as
   `lecture` or `higher_seminar`.

   | Workflow | Node | Folder ID placeholder |
   | --- | --- | --- |
   | Drive Intake | Search input folder | `REPLACE_WITH_INBOX_FOLDER_ID` |
   | Drive Delivery | Create file from text | `REPLACE_WITH_MARKDOWN_FOLDER_ID` |
   | Drive Delivery | Upload file | `REPLACE_WITH_ARCHIVE_FOLDER_ID` |

3. Configure the [n8n SSH credential](https://docs.n8n.io/integrations/builtin/credentials/ssh/)
   with the Linux host and a non-root SSH login. Give that login permission to
   create projects and upload files under `projects/`, read `instructions/`
   and the exports, run `scripts/find_ready_artifacts.sh`, and write to each
   project's `state/` directory. The account created by the setup script is
   assigned a non-login shell, so use a separate login when starting from a
   fresh installation. Both the SSH login and `noteingest` need access to
   project files created by the other account. Run setup with the existing
   SSH username to grant both accounts access to existing projects and set
   default ACLs for new files and directories.
   [Linux ACL inheritance](https://manpages.debian.org/trixie/acl/acl.5.en.html#OBJECT_CREATION_AND_DEFAULT_ACLs).

   ```bash
   cd /opt/note-ingest
   sudo apt-get install acl
   sudo bash scripts/setup_service.sh --n8n-user YOUR_SSH_LOGIN
   ```

   If your checkout is outside `/opt/note-ingest`, update the paths in the
   SSH nodes in both workflows.

4. Choose the [Schedule Trigger](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.scheduletrigger/)
   interval for each workflow. Attach a Discord webhook credential for the
   channel you want to notify, or disable the Discord nodes. Run the test
   below before publishing the schedules.

### Intake from Google Drive

The intake workflow lists inbox subfolders and only processes folders that
match a source type on the host. It normalizes filenames into project names
and uploads files to `projects/<source-type>/<project>/source/`, preserving
the original filename. It deletes the Drive inbox file after the SSH upload
succeeds. The intake notification reports that a file was handed to the
pipeline. The next cron run picks it up for processing.

Use distinct filenames for different projects within a source type. The
workflow derives the project folder from the filename without its
extension, so names that normalize to the same value share a project.

### Deliver summaries and archives

1. The delivery workflow uses
   [SSH Execute Command](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.ssh/)
   to run the discovery command on the ingest host.

   ```bash
   bash /opt/note-ingest/scripts/find_ready_artifacts.sh
   ```

2. Read standard output as tab-separated rows with no header. The four columns
   are `project_dir`, `type`, `artifact_path`, and `filename`. Empty output
   means the workflow has no exports to deliver. Split on tabs so spaces in
   names stay intact. Keep tabs and line breaks out of project and file names.
   Both paths refer to the Linux host. Use the same host to fetch the files,
   or map the paths to a shared mount in the n8n worker.

3. The workflow branches on `type`. For a summary, it reads the Markdown text
   over SSH and creates a file in the Markdown destination on Drive. For an
   archive, it downloads the binary over SSH and uploads it to the archive
   destination on Drive. After Drive confirms the upload, an SSH node creates
   the corresponding empty marker under `<project_dir>/state/`.

   | Type | Available when | Destination | Delivery marker |
   | --- | --- | --- | --- |
   | `summary` | `summary_done` exists and the Markdown note is present | Google Drive Markdown folder | `n8n_summary_done` |
   | `archive` | `archive_expected` and `finalized` exist and the `.7z` file is present | Google Drive archive folder | `n8n_archive_done` |

   Treat paths from the listing as data when passing them to shell commands.
   A failed delivery leaves its marker absent so the next poll can retry it.
   If Drive accepted the upload but the marker write failed, check the
   destination before retrying to avoid duplicate Drive files.

### Test before enabling schedules

1. Put a disposable PDF containing selectable text, such as `demo.pdf`, in the
   Drive inbox's `lecture` folder. Run the intake workflow manually. On the
   host, confirm that `projects/lecture/demo/source/demo.pdf` exists and that
   the inbox copy was removed after transfer.
2. Wait for cron or run
   `sudo -u noteingest bash /opt/note-ingest/scripts/run_pipeline.sh`. Confirm
   that a Markdown note appears under `projects/lecture/demo/export/notes/`.
   Check `logs/` if the pipeline reports an error.
3. Run the delivery workflow manually. Confirm that the Markdown file appears
   in the configured Drive folder and that
   `projects/lecture/demo/state/n8n_summary_done` exists. Run discovery again
   and confirm the summary is no longer listed. To test the archive branch,
   repeat with a short video with audio and verify the Drive archive and
   `n8n_archive_done` marker.

### Cleanup and workflow exports

Cleanup requires a delivered summary and, if `archive_expected` exists, a
delivered archive. At its next scheduled run, cleanup removes eligible
projects whose delivery marker is at least 24 hours old. It uses the archive
marker when present and the summary marker otherwise. The deletion includes
source files and local exports. Create `state/cleanup_locked` to hold a project
for troubleshooting.

When updating the workflow exports in `n8n/workflows/`, remove credential and
webhook references, instance metadata, and pinned or sample data. Replace
private hostnames, destination paths, and folder IDs with placeholders, and
remove any embedded authentication headers before committing.
[n8n workflow export guidance](https://docs.n8n.io/build/manage-workflows/export-and-import/).

## License

Note Ingest is licensed under the [MIT License](LICENSE).
