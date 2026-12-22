# PC File Search

Offline Windows desktop search for an existing local metadata catalogue. The app does not upload the index, scan for new files automatically, or move source files. Python 3.11 with Tkinter is required. Start with PC-File-Search.bat (or run the Python entry point using a local Python interpreter).

## Data stays local

This repository is a source backup, not an index backup. The app expects Verified.json and its Data/<drive>-<part>.csv files beside the entry point. Use your existing verified index locally; do not commit it. In Verified.json, drives maps drive names to objects with Parts; verified_parts and file_count are totals. Project-Folders.json is a private, optional catalogue created by the app. Project mappings are not preloaded in this repository. Existing mappings can be retained locally.

For a synthetic smoke test from a checkout, run:

    python test_search.py

On a Windows desktop with Tkinter, python PC-File-Search.py --test exercises the GUI using only a temporary synthetic index.
