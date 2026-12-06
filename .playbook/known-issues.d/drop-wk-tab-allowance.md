## WK-TAB was never a CI failure; its allowance is removed (V9.5)

`xb-known-failures.json` allowed WebKit to fail `landing-v6.spec.js › keyboard order is header,
then the hero actions` ("Safari's Tab skips links"). On the Linux WebKit of CI the test passed in
every run checked (9 runs, 2026-12-02 to 12-05: the verdict printed "FIXED? WK-TAB passed"). It
fails only on desktop WebKit for Windows (checked locally 2026-12-05), where Tab skips links like
Safari's default ("Press Tab to highlight each item" off). That is a browser setting, not a page
defect: links stay reachable with Option+Tab in Safari.

**Why removed:** an allowance that never fires on CI can only hide a real Linux regression.
**Regression watch:** CI WebKit now fails if this test fails. Safari keyboard order with the
setting on and off stays a manual check on a Mac (NOT TESTED: no Mac in this project).
