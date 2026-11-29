# Pipeline findings from the documentation pass

Date: 2026-11-29
Status: open

Found while writing the docstrings of `.pipeline/`. Nothing was fixed in that pass, the code is unchanged.

## Likely bugs

1. `sync_icons.py` calls `rec.reconcile_items(..., dry_run=args.dry_run, ...)`, but `reconcile.reconcile_items` has no `dry_run` parameter. This raises a `TypeError` as soon as step 1.5 runs. `stage_delta.py` calls the same function without it. Either add the parameter (and pass it on to `apply`, which already has it) or drop it from the call.
2. `sync_all.py`: `cmd.append("--mode", "overwrite")` passes two arguments to `list.append`, a `TypeError` for `--overwrite`. It should be `cmd.extend(["--mode", "overwrite"])`.

## Documentation does not match

3. `.pipeline/README.md` and `steam_fetch.py` point to `SETUP.md` at the repository root. The file does not exist.
4. `steam_guard.py` says the source order of the maFile is `STEAM_MAFILE_B64`, then `STEAM_MAFILE`, then `--maFile`. In `load()` the explicit `--maFile` argument wins over `STEAM_MAFILE`.
5. Until 2026-11-29 the comment lines of most `.pipeline` scripts were empty (only spaces). The docstrings were rewritten from the code, the original wording is not recoverable from the repository history.
