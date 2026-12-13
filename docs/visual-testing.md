# Visual checks

The optional visual module uses Playwright Chromium to load a URL, resize the viewport, collect browser metrics, and save full-page screenshots under `.fiola/visual/<run-id>/`. Install it with `python -m pip install -e ".[visual]"` and `playwright install chromium`.

```powershell
fiola visual capture http://127.0.0.1:3000
fiola visual capture https://example.com --allow-remote --widths 390 768 1280
```

Default viewport widths are 320, 360, 390, 768, 1024, 1280, and 1440 pixels. Reports include same-origin anchor discovery/navigation (up to 20 pages by default), horizontal overflow, overlapping visible interactive controls, controls without a detectable accessible name, broken images, console/page errors, failed requests, screenshots, and HTTP status. Set `--max-pages` to change the cap. Fiola inventories buttons without activating them. It samples native form constraint validity by filling a cloned form in memory, without submitting the form or sending its data. It does not start the application, compare design references, or run a fix-and-recapture loop.

The capture report's `visual_ai_review` is `NOT_PERFORMED` until a separate review is requested. Private, loopback (except the requested localhost target), link-local, reserved, multicast, and unspecified addresses are blocked for remote inspection; route requests are checked too. Remote access is off by default. Only inspect sites you are authorized to access.

To request a separate model-backed review from an installed host CLI, call the MCP `visual_review` tool with the relative `.fiola/visual/<run-id>/report.json` path and a provider. It attaches saved screenshot bytes, records their hashes, and validates image-specific observations and screenshot references in `visual-review.json`. If the provider cannot view the local images or is unavailable, the review is recorded as blocked; layout automation and model review remain separate results.

Alternatively, `visual_review_handoff` returns the screenshot images to the current vision-capable host. The host must inspect the actual image blocks and can submit findings using `visual_review_submit`, which saves observations and creates repair-task artifacts. Fiola records host-submitted findings but cannot verify the identity or vision capability of the host model.

Browser capture reports responsive browser metrics. Those measurements and CSS geometry checks are not visual design analysis. A separate image-capable agent review must inspect saved screenshots; the review is recorded as `BLOCKED` when that capability is unavailable. After review, use one scoped writer for repairs and capture new screenshots.
