## Backend export typography: Be Vietnam Pro for "sans" (V9.3 Task 4, 2026-11-26)

Owner decision: document exports follow the app font. PDF "sans" now embeds the official OFL TTF
(google/fonts ofl/bevietnampro, BeVietnamPro-Regular v1.002, sha256 cd1ef6e9...; fsType 0, every
Vietnamese diacritic present; licence in assets/fonts/OFL_BEVIETNAMPRO.txt). DOCX/XLSX "sans" name
"Be Vietnam Pro" (not embedded: Office/LibreOffice substitute their default sans when it is not
installed; the text is real UTF-8 either way). "serif" is unchanged (DejaVu Serif / Times New Roman).
DejaVuSans.ttf stays: two benchmark scripts still load it.
Measured (200-node outline): PDF sans 446 KiB / 1030 ms -> 107 KiB / 726 ms, same 5 pages, Vietnamese
text extractable; DOCX unchanged (37 KiB). Regression: tests/test_mindmap_export_fonts_v93.py (red
3/4 before: font file, PDF embedding + extraction, DOCX/XLSX name); export test set 353/353.
Gotcha: PyMuPDF reports the embedded basefont with spaces ("DejaVu Serif Book"), compare without them.
Follow-up (owner decision 2026-11-28, after a side-agent note that a named-only font is substituted on
most recipients' machines): DOCX now EMBEDS Be Vietnam Pro (ECMA-376 obfuscated TrueType:
word/fonts/font1.odttf, fontTable <w:embedRegular r:id w:fontKey>, settings <w:embedTrueTypeFonts/>
after <w:zoom>; fixed uuid5 key for reproducible output). XLSX goes back to Calibri: Excel cannot embed
fonts. DOCX sans 36 -> 87 KiB. Tests: the embedded part de-obfuscates to the exact bundled TTF; serif
embeds nothing; XLSX sans is Calibri (red before). Export set 354/354. Opening in Word/LibreOffice is
NOT RUN (not installed here).
agy review of #218 (P2): DOCX headings never used the chosen font. Only Normal/Heading 1/Title were set,
and python-docx's Font.name sets w:ascii/w:hAnsi but leaves the template's w:asciiTheme/w:hAnsiTheme
(majorHAnsi), which take precedence; Heading 2-9 were untouched. (Pre-existing: with Calibri the
headings were Calibri Light from the theme.) Fix: set Normal, Title and Heading 1-9 and drop the *Theme
attributes. Regression: test_docx_every_heading_and_title_style_resolves_to_the_chosen_font (red
before, sans and serif). Prevention: assert the resolved style XML, not just style.font.name.
