# Habs Hockey for Home Assistant

A single-viewer IPTV relay and Montreal Canadiens scoreboard animation detector. Home Assistant serves the playlist, buffers the audio and video together and emits local goal events. No separate proxy container is required. This is an independent community project.

## Installation

Use Home Assistant 2026.11 or later with FFmpeg and NumPy. Tested in the official Home Assistant Container 2026.11.2. Restrict TCP port 18877 to a trusted LAN and publish it to the same container port. Do not forward it to the internet.

1. Open **Settings → Marketplace → Add from link**. Connect GitHub if prompted. Enter `https://github.com/tshiip/ha-habs-hockey` and choose Integration if asked. Download the release and restart Home Assistant.
2. For a new installation, open **Settings → Devices & services → Add integration → Habs Hockey**. Enter the server's LAN hostname or IPv4 address, the published port and a trusted HTTP(S) M3U URL. Alternatively put the raw M3U or its URL in `/config/habs_hockey/source` and leave the URL field blank.
3. Run **Habs Hockey → Get playlist** in Developer Tools → Actions as an administrator. Add the returned private URL to TiviMate. The link acts as a password. The stream listener uses plain HTTP outside Home Assistant authentication. Anyone with this link and network access can play or interrupt the stream. Keep backups private.
4. Open the Habs Hockey device to see channel, broadcaster, scan rate and readiness. The live event switch defaults to off. Use the device controls or integration settings to save video and event delays in milliseconds. Video delay takes effect on the next tune.

### Upgrading from the YAML prototype

Back up Home Assistant first. Install the new integration over the old custom component and restart. Keep the YAML block through the first successful startup. It imports once, retaining your playlist URL, port, source file and delays. Check the device before removing the old YAML block. Until removed, deleting the config entry can cause it to be reimported after a restart. The existing TiviMate URL still works. A separate proxy can stay available on its own port.

## Goal automation

In the existing celebration automation choose **Add trigger → Event** and enter `habs_hockey_goal`. Keep the Zigbee and webhook triggers. If using YAML, append this item to the existing triggers list.

```yaml
- trigger: event
  event_type: habs_hockey_goal
```

The event includes channel and layout. The event entity also records the last live goal. Use one trigger method to avoid duplicates. If the automation branches by trigger ID, assign the same ID as its existing goal trigger. Enable live events when ready. Avoid watching the same game through two active detectors.

## Recorded test

Supply your own short trusted recording with a complete Canadiens animation at `/config/habs_hockey/goal.mp4`. Press **Test recorded goal** on the device. This scans the first 60 seconds independently, even with live events off. Check **Replay result**. A match emits only `habs_hockey_test_goal`. It does not measure TV timing. For real-time playback, restart after adding the file and refresh the playlist to show the test channel. That channel also emits only test events and replaces any current stream.

## Limits

Detection targets the TSN stacked and horizontal layouts and Sportsnet. Prime Video and other regional graphics are unverified. Channel availability does not imply detection support. A visible matching animation can trigger even if a goal is overturned. Readiness indicates recent readable frames, independently of the live event switch. Test a live game before relying on the detector. A Home Assistant restart interrupts playback. Only use streams you are authorized to access.

## Habs Playlists

Admins can open **Habs Playlists** in the Home Assistant sidebar after restarting with 1.1.0. No separate web app is needed. Your existing selection and TiviMate URL continue to work until you save changes.

1. Open **Playlist source** to preview your original setup, a local M3U or M3U8 channel list, a remote HTTP(S) M3U URL, or an Xtream Codes server. For Xtream, use the base server URL including its port. Use only trusted sources. Files are snapshots. URL sources refresh when the proxy reloads the catalog.
2. Start with **Hockey defaults**, **All channels**, or **Clear all**. Filter by category, search across groups and names, include or exclude matches, and edit individual display names. With a category selected and no search or selected-only filter, bulk changes apply to future feeds in that category too. Individual exceptions take precedence.
3. Choose **Save playlist** and refresh the existing playlist in TiviMate. The calibration and optional replay entries are separate from the live channel count. Copy the private link from the panel if setting up another player. One viewer at a time.
4. **Discard edits** reloads the saved selection. To return to the original provider and filters, preview **Original setup source** and save. A new custom source replaces the previous custom source. It does not overwrite your original configuration.

The manager reads live HTTP(S) channel entries, excluding standard movie and series paths. It does not edit your provider's playlist. Selections and aliases are keyed to provider names and duplicate feed order. Review them if a provider renames or reorders feeds. Only one preview is active at a time and it expires after one hour. Avoid opening competing tabs.

The saved custom source and filters live in /config/habs_hockey/playlist-manager.json with owner-only permissions. Treat the file and all backups as secrets. Use HTTPS for remote access. Keep the separate player port on a trusted LAN. Additional feeds do not add detector support for other broadcast graphics.

### Custom output address

Open **Habs Playlists → Output M3U URL**. Enter a name or nested path such as `living-room/my-private-name.m3u`, or generate a random path. The host and published port stay fixed. Save URL makes this the link returned by Copy TiviMate link and Get playlist. The original link continues to work. Use original followed by Save URL disables the custom address. Changing or disabling the custom address retires the previous custom channel links. Update the player's playlist address and refresh it after a change.

Treat the address as a password. A short or predictable name makes the playlist easier to guess. Use Generate on a trusted network. Only one custom address can be active at a time.

### Live clock and tap to sync (1.3)

During uninterrupted play, watch the target in the game clock sensor's
`target` attribute. Press **Tap to sync** once when the TV countdown first
shows that time. The target is set seven game seconds ahead. Pauses, missing
digits, stream changes and jumps can cancel it. Wait for a fresh target.
Use **Compare TV delay** instead to record a measurement in the game clock
sensor's `comparison` attribute without changing the trigger delay.
The clock works independently of team recognition. Goal detection still
requires Montréal. Use regular minutes, outside the last minute. TSN stacked, TSN horizontal
and Sportsnet are supported on matching feeds. Prime Video is unverified.

The sensor reports remaining seconds with formatted `proxy`, `adjusted`,
`target` and `last_sync` attributes. Adjusted shows the historical clock at
the combined trigger delay and sync allowance. The tap measures elapsed
time since the proxy saw the target, including your reaction time. It
sets trigger delay to the gap minus the allowance (initial estimate 2000 ms
for broadcast animation and speaker startup), with a floor of zero. If a
previous celebration was perfectly timed, use its measured gap minus its
trigger delay as the allowance. After the proxy sees the target, it remains tappable for 35 seconds even if play stops. Values above 30000 ms are rejected.
Trigger delay persists across channels and restarts. Adjust it manually
for the next goal or re-sync after buffering. The video delay is already
included in the observed gap. No clock reading is required to detect goals.

### Calibration UTC
The main playlist includes Calibration UTC under Habs Hockey. For a separate
clock-only playlist, replace the final .m3u or .m3u8 with -clock.m3u in your
playlist URL. This also works with a custom output address. It does not load
the IPTV source. Opening the clock channel replaces the current stream.
Compare the TV time with a synchronized UTC clock to estimate local playback
delay. The generated feed has different encoding and buffering from live IPTV.

### Calibration diagnostics (1.4)
Open Calibration UTC to start a new session. The calibration sensor reports
elapsed seconds. Its attributes show generation drift against the 10 fps
schedule and delivery drift from frame generation to the first HTTP write
containing its video timestamp, relative to the first ten frames' median.
Both are milliseconds. A positive value means later than the baseline.
The output measurement includes the configured video delay and socket writes.

Press Measure playback as the TV first shows the target UTC second. The
first tap establishes the playback baseline. Later taps show the change in
time from socket write to tap, including network, player, display, reaction
and dashboard latency. Total delay measures generation to tap. This is an
estimate, not direct TiviMate telemetry. A new tune resets all baselines.
Calibration does not alter trigger settings or send goal events.
