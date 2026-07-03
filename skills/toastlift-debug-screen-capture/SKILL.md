---
name: toastlift-debug-screen-capture
description: Use when working in the ToastLift Android repo and needing AppReveal MCP visual-debug screenshots, screen enumeration, or bottom-sheet capture. Default to the simulated Android emulator workflow; use the physical-phone workflow only when the user explicitly asks for a real phone/device or the immediate context clearly implies continuing iterative work on the phone. Covers fresh debug APK install, dynamic in-app MCP session discovery from logcat, regular screen captures, bottom-sheet captures, and full all-screen audit runs via repo Make targets.
---

# ToastLift AppReveal MCP Capture

Use this skill for ToastLift visual debugging through the in-app AppReveal MCP server. The AppReveal server is not statically registered in Codex: it runs inside the debug APK, emits a per-session URL/token to logcat, and is reached by the repo capture script.

Default to the emulator workflow. Use the physical-phone workflow only when the user explicitly says real phone, physical device, connected phone, current phone screen, or when the immediate context clearly implies a phone follow-up such as iterative UI work after a phone capture.

## Preconditions

- Run from `/home/gem/workspace/itl/toastlift-android`.
- Require the host-managed emulator bridge to expose `emulator-5560` through `android-emulator-adb`.
- Use the repo Make targets as the stable interface.
- Do not use ordinary `adb screencap` as a substitute when the user asked for MCP/AppReveal capture.
- Treat `android-e2e/` output as generated local artifacts. It can include session JSON and must not be force-added to git.

If the emulator is missing, report that the host-side Android sandbox needs `make android-connect` or equivalent from `../llm-sandbox`.

For phone-specific requests, require a physical ADB device through `android-adb`. Do not hardcode a serial; use `DEVICE_SERIAL=<serial>` only when the user provides one or let the Make target choose the first non-emulator device.

## Main Commands

Capture every registered regular screen and bottom sheet:

```bash
make mcp-screens-all
```

Capture regular non-sheet screens only:

```bash
make mcp-screens-regular
```

Capture bottom sheets only:

```bash
make mcp-screens-sheets
```

Each target builds and installs a fresh debug APK first through `install-debug-appreveal`.

For explicit physical-phone capture, use:

```bash
make mcp-phone-screens-all
```

If there are multiple physical devices or the user provides a serial:

```bash
make mcp-phone-screens-all DEVICE_SERIAL=<serial>
```

The phone target builds and installs through `install-device-debug`, then calls the same AppReveal MCP capture script through `android-adb`. It uses `MCP_PHONE_STARTUP_WAIT` to let slower physical-device startup settle before `debug_begin`.

## Expected Flow

1. Run `make mcp-screens-all` unless the user asks for only regular screens, only bottom sheets, or specifically asks to use a physical phone.
2. Let `scripts/capture_appreveal_mcp_screens.sh` launch the app and discover the AppReveal session URL/token from logcat.
3. Confirm the script calls MCP tools, not raw screenshots:
   - `debug_begin`
   - `list_screens`
   - `open_screen`
   - `screenshot`
   - `debug_end`
4. Report the output directory under `android-e2e/<timestamp>-...`.
5. Check `results.tsv` for failed rows and report any failures.
6. Check `debug_end.json` for `realStateUnchanged=true` and report if it is false or missing.

## Output

The capture script writes:

- one PNG per route
- `results.tsv`
- decoded MCP JSON files
- raw RPC JSON files
- `debug_begin.json`
- `debug_end.json`
- optional `contact-sheet.png`

Do not commit generated `android-e2e/` captures.

## Troubleshooting

- If AppReveal URL discovery times out, verify the debug APK was installed and `ToastLiftApplication` starts `AppReveal.start(this)`.
- If `list_screens` is empty, inspect `ToastLiftAppRevealBindings.install(...)`.
- If a route fails to open, inspect `ToastLiftScreenNavigator` and `ToastLiftViewModel.openDebugSheetSurface(...)`.
- If screenshots decode fail, inspect the corresponding `*.screenshot.rpc.json` and `*.screenshot.decode.err`.
- If state is not restored, inspect `debug_end.json` and the `DataEnvironment` swap/restore path.

## Legacy Script

The bundled `scripts/capture_all_debug_screens.sh` is the older debug-selector flow. Prefer the repo Make targets above for AppReveal MCP work. Use the legacy script only when the user explicitly asks for the old `DEBUG_TAB` extra-based capture path.
