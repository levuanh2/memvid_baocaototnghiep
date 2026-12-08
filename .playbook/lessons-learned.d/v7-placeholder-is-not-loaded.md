## A default placeholder is not "loaded"; a write must outrank a pending read (2026-12-08)

When state starts from a default object (`useState(DEFAULTS)`), never test `!state` to mean
"still loading": the default is truthy, so the UI looks loaded and accepts input built on
made-up values. Track loaded-ness separately (a version or flag set only by a real response).

When a component can both read and write the same resource, a successful write must
invalidate any read still in flight (bump the request id the read checks), or the older read
lands last and puts the old value back on screen.

And when tabs unmount their panels, unsaved form input needs an owner that outlives the tab
(a ref or state in the parent).
