# Real-device and Word gates (Task 7)

These gates stay **open** until real evidence exists. Browser emulation (Playwright device
profiles, DevTools responsive mode) never counts as real-device evidence.

| Gate | Needed evidence | Status 2026-12-03 |
|---|---|---|
| iOS Safari on a real iPhone | Critical flows (login, upload, Summary, Mind Map select + export, Quiz) recorded on a device, OS and browser version noted | **NOT RUN.** Owner: real phones are optional for this graduation project. Recorded as an owner-accepted gap, not as a pass. |
| Android Chrome on a real phone | Same flows | **NOT RUN**, same owner decision. |
| Screen reader on a device (VoiceOver / TalkBack) | Landing, login, workspace navigation | **NOT RUN.** |
| Microsoft Word opens the DOCX export (#218) | The exported mind-map DOCX opened in Word, layout and Vietnamese text checked, screenshot | **OPEN.** #218 stays Draft until this check is done. |

Emulated runs that do exist (WebKit, Firefox, Chromium mobile profiles in `FE/e2e-fixture`) are
reported separately in the release reports and are not substituted for the rows above.
