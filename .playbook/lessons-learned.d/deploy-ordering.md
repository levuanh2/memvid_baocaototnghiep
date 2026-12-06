## New shell scripts must be committed executable (V9.6 #262)

`scripts/deploy_frontend.sh` was committed as 100644 from Windows. `test_deploy_pinning.sh`
builds a fixture server repo and marks scripts executable, so git saw a mode change, `deploy.sh`
refused the "uncommitted changes" and the superseded-deploy case exited 1 instead of 75.
**Prevention:** `git update-index --chmod=+x` every new `scripts/**/*.sh`; check with
`git ls-files -s scripts | grep -v 100755`.
