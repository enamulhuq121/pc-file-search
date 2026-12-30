# PC File Search

Offline Windows desktop search for an existing local metadata catalogue. The app does not upload the index or move, rename or delete source files. Python 3 with Tkinter is required (3.11 preferred). Start with PC-File-Search.bat (or run the Python entry point using a local Python interpreter). The .bat files find Python in the usual 3.11 install folder, through the `py` launcher (`py -3.11`, then `py -3`), or on PATH.

## Data stays local

This repository is a source backup, not an index backup. The app expects Verified.json and its Data/<drive>-<part>.csv files beside the entry point. Use your existing verified index locally; do not commit it. In Verified.json, drives maps drive names to objects with Parts; verified_parts and file_count are totals. An optional verified_at (ISO date) is shown as the index date; without it the app shows Verified.json's own file date. Project-Folders.json is a private, optional catalogue created by the app. Project mappings are not preloaded in this repository. Existing mappings can be retained locally.

## Faster search

On the first search the CSV parts are read once into Index-cache.sqlite beside the app. Later searches use that cache, and it is rebuilt by itself whenever Verified.json or a CSV part changes. If the folder is not writable, the cache is kept in memory for that session. Deleting Index-cache.sqlite is always safe.

## Adding new files to the index

Close the app, run Update-Index.bat and type the drive letters to rescan (for example `D E`). It only lists names, sizes and dates; it never opens, moves or deletes your files, does not follow links or junctions, and skips cloud-only folders, $Recycle.Bin and System Volume Information. Drives you don't name keep their current CSV parts. The new index is written to Index-new/, checked, then swapped in; the previous Data and Verified.json are kept in Index-backup-<date-time>/ for you to delete when you are happy.

## Code layout

- index_core.py: index loading, SQLite cache, shared CSV columns and text normalising, search (no Tkinter)
- advisor_core.py, folder_compare.py, catalog.py: logic behind the advisor, folder comparison and project catalogue (no Tkinter)
- PC-File-Search.py, folder_advisor.py, folder_map.py, project_view.py: windows only
- index_refresh.py: rescans drives into a new index (Update-Index.bat)

## Tests

For a synthetic test from a checkout (no Tkinter needed):

    python test_search.py

On a Windows desktop with Tkinter, python PC-File-Search.py --test and python folder_advisor.py exercise the windows using only temporary synthetic data.
