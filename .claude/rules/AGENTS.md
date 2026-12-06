# Mandatory Rule

Before making any code change:

1. Read .playbook/known-issues.md and every file in .playbook/known-issues.d/
2. Read .playbook/lessons-learned.md and every file in .playbook/lessons-learned.d/

After fixing any bug:

1. Update .playbook: add a new file under .playbook/known-issues.d/ (and
   .playbook/lessons-learned.d/). Never append to the two main files in a PR: every open
   PR then conflicts on them (see .playbook/known-issues.d/README.md)
2. Add regression notes
3. Explain root cause
4. Explain prevention