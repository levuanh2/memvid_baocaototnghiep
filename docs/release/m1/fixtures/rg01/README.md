# RG-01 process-boundary fixture

Run `python3 -m unittest -v` from this directory. Standard library only. The tests launch dummy subprocesses and write markers to temporary directories. The activate, rollback, and restore labels model control flow only; no real release script, application process, database, Docker service, network, workflow, or production configuration is used. This is not release acceptance or an eligible rollback image.
