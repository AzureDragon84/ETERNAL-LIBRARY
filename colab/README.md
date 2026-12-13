# Colab notebook

`Eternal_Library.ipynb` installs and runs the app in Google Colab, and keeps your data in Google Drive.

## How to use it

1. Open the notebook in Colab.
2. Run the cells in order: Cell 2 installs, Cell 3 restores, Cell 4 starts the server, Cell 7 backs up.

All Drive data sits in `My Drive/Eternal Library/`:

| Path | Holds |
| --- | --- |
| `data-<date>-<time>.zip` | Data bundles. Cell 7 keeps the newest 2. |
| `data-latest.json` | Points to the newest verified bundle. |
| `app/` | The repository ZIP for `SOURCE = "drive zip"`. |
| `Books/` | Optional copy of the exported books. |

## The SOURCE switch (Cell 2)

| Value | Use it when | What it does |
| --- | --- | --- |
| `github` | The repository is public. | Runs `git clone`, or keeps an existing clone. |
| `drive zip` | The repository is private, or you use a fixed code copy. | Unpacks the newest readable `.zip` in `My Drive/Eternal Library/app/` and copies the code into the app folder. |

For `drive zip`:

1. On GitHub, choose **Code → Download ZIP**.
2. Save it in `My Drive/Eternal Library/app/`. Any name works.
3. Replace that one file when the code changes. The cell runs at every new session, so you do not upload it again.

The cell keeps `.data`, `backups`, `logs`, `bin` and `.venv` from the current session. Only the code is replaced, so a re-run does not touch your library.

## What a bundle holds

A bundle holds the database, the settings and the chapter text. It leaves out the exported books in `novels/<id>/artifacts/` (epub, txt.zip, json.zip, mp3, srt) because the app can make them again from the chapters. Cell 8 copies those books to `Books/` when you want them in Drive.

Keep the Drive folder private. A bundle holds your settings.
