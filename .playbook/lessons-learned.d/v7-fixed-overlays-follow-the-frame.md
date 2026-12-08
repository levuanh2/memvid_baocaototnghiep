# Fixed overlays inside a framed layout must follow the frame, not the viewport

A `position: fixed` panel is placed against the viewport. Once a page moves into a frame with a
sidebar and a title block, every `top-0`/`left-0` overlay inside it needs the frame's offset.
In the V7 workspace, use `--ws-top` / `--ws-left` (set by `MainLayout` from 1024px).

Also: when editing long Tailwind class strings, check the space between classes survived.
`left-[...]h-[...]` is one unknown class, so both rules silently drop, and a fixed element
without `left` can still land in the right place by accident and pass a position test. Assert
size as well as position.
