---
name: toastlift-debug-screen-capture
description: Use when working in the ToastLift Android repo and needing AppReveal MCP visual-debug screenshots, screen enumeration, fixture reproduction, or bottom-sheet capture. Default to the simulated Android emulator workflow (emulator-5560); use the physical-phone workflow only when the user explicitly asks for a real phone/device. Covers fresh debug APK install, dynamic in-app MCP session discovery from logcat, regular/sheet/full-scroll captures via repo Make targets, visual verification of captures, and font-scale/width reproduction checks.
---

# ToastLift AppReveal MCP Capture

Use this skill for ToastLift visual debugging through the in-app AppReveal MCP server. The AppReveal server is not statically registered as an MCP server: it runs inside the debug/staging APK, emits a per-session URL/token to logcat, and is reached by `scripts/capture_appreveal_mcp_screens.sh`.

Default to the emulator workflow (`emulator-5560`). Use the physical-phone workflow only when the user explicitly says real phone, physical device, connected phone, current phone screen, or when continuing iterative work on a phone.

## Preconditions

- Run inside `llm-sandbox-android` from `/home/gem/workspace/itl/toastlift-android`.
  - From the macOS host, wrap commands via:
    `docker exec -u gem llm-sandbox-android bash -lc 'cd /home/gem/workspace/itl/toastlift-android && ...'`
- Require the host-managed emulator bridge to expose `emulator-5560` through `android-emulator-adb` (`ADB_SERIAL=emulator-5560`).
- **Never** touch, query, install on, stop, or wipe protected device `emulator-5570`.
- Do **not** restart sandbox containers or run `make android-connect` without explicit user approval; if `emulator-5560` is missing, stop and report it.
- Do not use ordinary `adb screencap` as a substitute when the user asked for MCP/AppReveal capture.
- Treat `android-e2e/` output as generated local artifacts. Never commit or force-add `android-e2e/` to git.

For phone-specific requests, require a physical ADB device through `android-adb`. Do not hardcode a serial; set `DEVICE_SERIAL=<serial>` only when provided or let the Make target pick the first non-emulator device.

## Main Commands

### Single-shot captures (emulator-5560)

```bash
make mcp-screens-all             # All regular screens and bottom sheets (debug APK)
make mcp-screens-regular         # Regular non-bottom-sheet screens only
make mcp-screens-sheets          # Bottom sheets only
make mcp-stage-screens-all       # Production-configured staging APK screens & sheets
```

### Full-scroll & targeted captures (emulator-5560)

```bash
make mcp-full-scroll-all                              # Full-scroll every regular screen & sheet
make mcp-full-scroll-regular                          # Full-scroll regular screens only
make mcp-full-scroll-sheets                           # Full-scroll bottom sheets only
make mcp-full-scroll-screen SCREEN_KEY=<appreveal-key> # Fast single-route full-scroll capture
make mcp-birds-eye-sheet                              # Expanded sheet.exercise_history fixture
```

Example targeted capture:

```bash
make mcp-full-scroll-screen SCREEN_KEY=active.workout_overview
make mcp-full-scroll-screen SCREEN_KEY=sheet.exercise_history
```

### Physical phone captures

```bash
make mcp-phone-screens-all
make mcp-phone-full-scroll-all
make mcp-phone-full-scroll-screen SCREEN_KEY=sheet.exercise_history
```

With explicit device serial:

```bash
make mcp-phone-screens-all DEVICE_SERIAL=<serial>
make mcp-phone-full-scroll-screen SCREEN_KEY=sheet.exercise_history DEVICE_SERIAL=<serial>
```

### Useful environment overrides

- `MCP_SCREEN_WAIT_SECONDS=3` (default `2`) — increase if a route or bottom sheet captures a loading skeleton before data settles.
- `MCP_PHONE_STARTUP_WAIT=10` — startup wait before `debug_begin` on slower physical phones.
- `MCP_TRANSPORT=device-nc` (default) or `MCP_TRANSPORT=adb-forward`.

## Expected Flow & Mandatory Visual Verification

1. Run `make mcp-screens-all` for full audits, or `make mcp-full-scroll-screen SCREEN_KEY=<key>` when iterating on a single identified route.
2. Confirm `scripts/capture_appreveal_mcp_screens.sh` executes the AppReveal MCP flow (`debug_begin` -> `list_screens` -> `open_screen` -> `screenshot` -> `debug_end`).
3. Check `results.tsv` for any non-`ok` rows.
4. Check `debug_end.json` for `realStateUnchanged=true`.
5. **Visually inspect `contact-sheet.png` and the target route PNG(s) — NEVER trust `results.tsv == ok` alone.**
   - `open_screen` can return `opened: true, ready: true` even when:
     - a route silently falls back to Home/Today or the History dashboard (missing `openDebugSheetSurface` wiring in `ToastLiftApp.kt` / `ToastLiftViewModel.kt`, or a disabled feature flag),
     - a route captures a loading spinner/skeleton before settling, or
     - the debug dummy fixture omits realistic text/weights needed to reproduce a layout bug.
   - If a screenshot did not land on the intended screen or state, report it and fix the debug route/fixture before relying on it for visual QA.

## Reproducing Narrow-Phone or Larger-Font Truncation on `emulator-5560`

`emulator-5560` defaults to `1280x2856 @ 480dpi` (`426.7dp` wide) at `font_scale=1.0`, which is wider than many physical phones and can mask single-line ellipses or clipping.

When reproducing truncation/overflow bugs from a phone screenshot:
- Check realistic dummy data first (e.g., populated `weight` values on uncompleted sets, realistic multi-word exercise names, active muscle-target cue chips, and bias indicators).
- If needed, temporarily test a narrower logical width or larger font scale on `emulator-5560` (never `emulator-5570`), capture, and **always restore defaults immediately afterward**:

```bash
# Example: simulate ~379dp width + 1.15x font scale
android-emulator-adb shell wm density 540
android-emulator-adb shell settings put system font_scale 1.15
# ... run make mcp-full-scroll-screen SCREEN_KEY=<key> ...
# Always restore immediately after:
android-emulator-adb shell wm density reset
android-emulator-adb shell settings put system font_scale 1.0
```

## Direct `restore_screen_fixture` Notes

For screens implementing `ScreenFixtureProviding` (e.g. `active.workout_overview`, `active.exercise_logging`):
- Both `restore_screen_fixture` and `debug_end` require `"debug_session_id": "<id>"` from `debug_begin`.
- AppReveal's `screenshot` tool returns base64-encoded PNG bytes in the `.image` field of the JSON text payload (not `.data`).

## Output

The capture script writes to `android-e2e/<timestamp>-...`:

- one PNG per route (or paged PNGs in full-scroll mode)
- `results.tsv`
- `list_screens.json`, `debug_begin.json`, `debug_end.json`
- per-route `*.open.json`, `*.screenshot.json`, and raw `*.rpc.json`
- `contact-sheet.png` (when ImageMagick/montage is available)

## Troubleshooting

- **AppReveal URL discovery times out:** Verify the debug/staging APK installed cleanly and `ToastLiftApplication` calls `AppReveal.start(this)`.
- **`list_screens` is empty:** Inspect `ToastLiftAppRevealBindings.install(...)`.
- **Route shows Home/History fallback instead of target screen:** Inspect `ToastLiftScreenNavigator.open(...)`, `ToastLiftApp.kt` (`LaunchedEffect(debugSurfaceOverride, ...)`), and `ToastLiftViewModel.openDebugSheetSurface(...)`.
- **Route captures loading skeleton:** Re-run with `MCP_SCREEN_WAIT_SECONDS=4`.
- **State not restored:** Inspect `debug_end.json` and the `DataEnvironment` swap/restore path.

## Legacy Script

The older `DEBUG_TAB` extra-based script (`capture_all_debug_screens.sh`) is deprecated. Use the AppReveal MCP `Makefile` targets above unless explicitly asked for the legacy path.
