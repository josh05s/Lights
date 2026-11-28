# Managing the Hue → Nanoleaf motion sync

The program turns the Nanoleaf panels on as soon as the Hue motion sensor sees motion, then follows the Hue room's on/off state. It runs on this Mac as a LaunchAgent (launchd), so it starts at login and restarts itself after an error.

- Project folder: `~/Projects/Lights/Nanoleaf and Hue motion sync`
- Repo (private): https://github.com/josh05s/Lights
- First-time setup and pairing: [README.md](README.md)

## Files

| File | Purpose |
|---|---|
| `hue_nanoleaf_sync.py` | The program |
| `.env` | Bridge and controller IPs, app key, room ID, token. **Git-ignored.** Read at startup only. |
| `.env.example` | Placeholder template (committed) |
| `README.md` | First-time setup |
| `MANAGING.md` | This file |
| `~/Library/LaunchAgents/local.hue-nanoleaf-sync.plist` | launchd job. Not in git. |
| `~/Library/Logs/hue-nanoleaf-sync.log` | Program log |

## Daily commands

### Check it's running

```bash
launchctl print gui/$(id -u)/local.hue-nanoleaf-sync | grep -E "state =|pid =|last exit code"
```

Expect `state = running` and a `pid` number.

### Read the log

```bash
tail -n 50 ~/Library/Logs/hue-nanoleaf-sync.log   # last 50 lines
tail -f ~/Library/Logs/hue-nanoleaf-sync.log      # follow live, Ctrl-C to stop
```

### Restart

Use this after editing `.env` or the program code.

```bash
launchctl kickstart -k gui/$(id -u)/local.hue-nanoleaf-sync
```

### Stop

```bash
launchctl bootout gui/$(id -u)/local.hue-nanoleaf-sync
```

It stays stopped until you start it again. The LaunchAgent file still exists, so it starts again at your next login.

### Start

```bash
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.hue-nanoleaf-sync.plist
```

If it's already running, use the restart command instead.

### Run in the foreground (debugging)

Stop the service first so only one copy runs. Then run the program in Terminal:

```bash
launchctl bootout gui/$(id -u)/local.hue-nanoleaf-sync
cd ~/Projects/Lights/"Nanoleaf and Hue motion sync"
python3 hue_nanoleaf_sync.py   # Ctrl-C to stop
```

When you're done, start the service again with the Start command.

### Remove completely

```bash
launchctl bootout gui/$(id -u)/local.hue-nanoleaf-sync
rm ~/Library/LaunchAgents/local.hue-nanoleaf-sync.plist
```

## Changing things

| Change | What to do |
|---|---|
| Bridge or controller IP changed | Reserve the new IP in your router, update `.env`, then restart |
| Different room | Find the room's group ID (README step 3), set `HUE_GROUP_ID` in `.env`, then restart |
| Motion trigger on or off | Set `HUE_MOTION_ID` to the sensor's ID (README step 3) to turn the Nanoleaf on at motion. Leave it blank to follow the room only. Then restart |
| Lights added or removed in the room | Re-run the light-ID command (below), update `HUE_LIGHT_IDS`, then restart |
| Nanoleaf effect on turn-on | Set `NANOLEAF_EFFECT` to the exact effect name. Leave blank for a plain on. Then restart |
| Any `.env` change | Restart. The program reads `.env` only at startup |
| Edited the plist | Stop, then start (restart doesn't reload the plist). Check it with `plutil -lint ~/Library/LaunchAgents/local.hue-nanoleaf-sync.plist` first |

Keep `.env` private. Never paste its contents into chat, email or a commit.

## Find the room's light IDs

This prints the ids of the lights in the room, separated by commas. Paste the output into `HUE_LIGHT_IDS` in `.env`, then restart. It only reads from the bridge.

```bash
set -a; source ~/Projects/Lights/"Nanoleaf and Hue motion sync"/.env; set +a
python3 - <<'PY'
import json, os, ssl, urllib.request
ctx = ssl._create_unverified_context()
def get(path):
    req = urllib.request.Request(f"https://{os.environ['HUE_BRIDGE_IP']}{path}",
                                 headers={"hue-application-key": os.environ["HUE_APP_KEY"]})
    with urllib.request.urlopen(req, context=ctx, timeout=10) as r:
        return json.load(r)["data"]
gid = os.environ["HUE_GROUP_ID"]
room = next(r for r in get("/clip/v2/resource/room") if any(s.get("rid") == gid for s in r.get("services", [])))
devices = {c["rid"] for c in room.get("children", []) if c.get("rtype") == "device"}
print(",".join(l["id"] for l in get("/clip/v2/resource/light") if l.get("owner", {}).get("rid") in devices))
PY
```

## Updating the code

```bash
cd ~/Projects/Lights
git pull
launchctl kickstart -k gui/$(id -u)/local.hue-nanoleaf-sync
```

## Rotating credentials

Use this if a key or token may have been exposed, or if you need to pair again. Creating new credentials doesn't necessarily invalidate the old ones.

- **Nanoleaf token:** Hold the controller's power button for 5–7 seconds until the LED flashes. Within 30 seconds, run `curl -X POST http://$NANOLEAF_IP:16021/api/v1/new`. Copy `auth_token` into `NANOLEAF_TOKEN`, then restart.
- **Hue app key:** Press the bridge's link button. Within 30 seconds, run the `POST https://<bridge-ip>/api` command from the README (step 2). Copy `success.username` into `HUE_APP_KEY`, then restart.

To load the IPs and keys into your shell for the commands below, run:

```bash
set -a; source ~/Projects/Lights/"Nanoleaf and Hue motion sync"/.env; set +a
```

## Health checks

Hue bridge reachable and room readable (expect `200`):

```bash
curl -sk -o /dev/null -w "%{http_code}\n" -H "hue-application-key: $HUE_APP_KEY" "https://$HUE_BRIDGE_IP/clip/v2/resource/grouped_light/$HUE_GROUP_ID"
```

Nanoleaf token accepted (expect `200`):

```bash
curl -s -o /dev/null -w "%{http_code}\n" "http://$NANOLEAF_IP:16021/api/v1/$NANOLEAF_TOKEN/state/on"
```

Current room state (`True` = on):

```bash
curl -sk -H "hue-application-key: $HUE_APP_KEY" "https://$HUE_BRIDGE_IP/clip/v2/resource/grouped_light/$HUE_GROUP_ID" | python3 -c 'import json,sys; print(json.load(sys.stdin)["data"][0]["on"]["on"])'
```

Mac kept awake while on power (expect a `caffeinate` line; none means the Mac can sleep):

```bash
pmset -g assertions | grep caffeinate
```

Turn the panels on by hand (this changes the lights; use `false` to turn them off):

```bash
curl -X PUT "http://$NANOLEAF_IP:16021/api/v1/$NANOLEAF_TOKEN/state" -H "Content-Type: application/json" -d '{"on":{"value":true}}'
```

## Log messages

| Message | Meaning |
|---|---|
| `Started. Hue room is on/off...` | Startup. The Nanoleaf is not changed at startup. |
| `Listening for Hue events` | Connected to the bridge |
| `Nanoleaf on (motion)` | The sensor saw motion, so the panels came on before the Hue lights |
| `Nanoleaf on (Hue room on)` / `Nanoleaf off (Hue room off)` | The Hue room changed, and the panels followed |
| `Nanoleaf off (Hue lights did not come on within 5 s)` | Motion turned the panels on, but the Hue room didn't follow (for example in daylight), so they turned back off |
| `Hue event stream closed` | The bridge ended the stream. The program reconnects. |
| `Error: ...` then `Reconnecting in Ns` | A request or connection failed. It retries with increasing waits, up to 60 seconds. |

## Troubleshooting

| Symptom | What to check |
|---|---|
| Hue room changes but the Nanoleaf doesn't | Is the service running? Is `HUE_GROUP_ID` the right room? Was the Mac asleep? Run the health checks. |
| `No route to host` after login | Usually Wi-Fi isn't ready yet. The program retries. If it keeps failing, allow `/usr/bin/python3` under System Settings → Privacy & Security → Local Network. |
| `401` or `403` from the Nanoleaf | The token is invalid. Rotate it. |
| `401` or `403` from the Hue bridge | The app key is invalid. Rotate it. |
| `Missing HUE_...` in the log | `.env` is missing, or a value is blank. Fix it, then restart. |
| The same error repeats every minute | The program exits on a config error, and launchd restarts it every 60 seconds. Stop the service, fix the problem, then start it. |
| The Nanoleaf turned on late | The Mac was asleep and missed events. This happens on battery, or after you chose Sleep or closed the lid. The program re-reads the room state when it reconnects, which can take up to 5 minutes after wake. |
| The Nanoleaf stays on after the Hue lights go off | The Mac was asleep, so the program missed the change. It corrects itself after wake (about 15 seconds in testing). While on power, check that a `caffeinate` line appears in the Mac health check above. |
| An `Error` line with a reconnect, and nothing else, after about 5 minutes idle | The bridge sent no events for 5 minutes, so the program timed out and reconnected. This is harmless. |
| The Nanoleaf effect stopped | Hue overrides a Nanoleaf effect when a Hue automation runs, and doesn't restore it. This is Hue's behaviour, not a sync fault. |
| The Nanoleaf flashes on, then off, after motion | Expected when the Hue lights stay off (for example in daylight). To stop it, blank `HUE_MOTION_ID` in `.env` and restart. |
| The Nanoleaf comes on before the Hue lights | Expected. Motion turns it on right away, about 0.4–0.8 s before the bridge reports the lights on. |
| The Nanoleaf turns off about a second after the lights | `HUE_LIGHT_IDS` is blank, or it's missing a light in the room. Run the light-ID command and restart. |

## Maintenance

- Check the log now and then for repeated `Error` lines.
- After a macOS update, check the service still starts and the Local Network permission is still granted.
- After any router change, confirm the two IP reservations still match `.env`.
- The Mac must stay logged in. While it's on power, the program keeps it awake (see How it behaves). On battery it sleeps normally, and the room state is corrected when it wakes, but events during sleep are not replayed.
- After changing code, commit and push so the repo stays current.

## How it behaves

- It keeps one open connection to the Hue bridge and waits for events. It doesn't poll, so it uses very little power.
- Motion from the sensor turns the Nanoleaf on straight away. The Hue room's on/off state decides when it turns off. If the room doesn't come on within 5 seconds of motion, the panels turn off again.
- With `HUE_LIGHT_IDS` set, the room's state comes from the individual lights. The panels turn off about 0.1 s after the bridge reports the lights off. Without it, they follow the room group, which reports about a second later.
- It only switches the Nanoleaf on or off. It doesn't set colour or brightness.
- It doesn't touch the Nanoleaf PC screen lights.
- On power, the program runs under `caffeinate -s`, which stops the Mac from sleeping by itself. The screen can still sleep. On battery the Mac sleeps as usual. Choosing Sleep yourself or closing the lid still sleeps the Mac.
- The bridge uses a self-signed certificate, which the program doesn't verify. Only run it on a network you trust.

## Recreating the LaunchAgent on another Mac

The plist isn't in git because it contains home paths. To recreate it, save this as `~/Library/LaunchAgents/local.hue-nanoleaf-sync.plist`, replace `/Users/YOUR_NAME` with your home folder path, then start the service:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>local.hue-nanoleaf-sync</string>
    <key>ProgramArguments</key>
    <array>
        <string>/usr/bin/caffeinate</string>
        <string>-s</string>
        <string>/usr/bin/python3</string>
        <string>/Users/YOUR_NAME/Projects/Lights/Nanoleaf and Hue motion sync/hue_nanoleaf_sync.py</string>
    </array>
    <key>WorkingDirectory</key>
    <string>/Users/YOUR_NAME/Projects/Lights/Nanoleaf and Hue motion sync</string>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <dict>
        <key>SuccessfulExit</key>
        <false/>
    </dict>
    <key>ThrottleInterval</key>
    <integer>60</integer>
    <key>StandardOutPath</key>
    <string>/Users/YOUR_NAME/Library/Logs/hue-nanoleaf-sync.log</string>
    <key>StandardErrorPath</key>
    <string>/Users/YOUR_NAME/Library/Logs/hue-nanoleaf-sync.log</string>
</dict>
</plist>
```

Then lint it and start it:

```bash
plutil -lint ~/Library/LaunchAgents/local.hue-nanoleaf-sync.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.hue-nanoleaf-sync.plist
```

## Settings the program reads

| Variable | Required | Purpose |
|---|---|---|
| `HUE_BRIDGE_IP` | yes | Bridge address |
| `HUE_APP_KEY` | yes | Hue app key (secret) |
| `HUE_GROUP_ID` | yes | Room's `grouped_light` ID |
| `NANOLEAF_IP` | yes | Panels controller address |
| `NANOLEAF_TOKEN` | yes | Nanoleaf token (secret) |
| `NANOLEAF_EFFECT` | no | Effect to play on turn-on. Blank for a plain on. |
| `HUE_MOTION_ID` | no | Motion sensor ID. Turns the Nanoleaf on at motion. Blank follows the room only. |
| `HUE_LIGHT_IDS` | no | Comma-separated ids of every light in the room. The panels turn off as soon as the lights do. Blank uses the room group, which is about a second slower. |
| `TIMING` | no | Set to `1` to log each Hue event and Nanoleaf request time. Adds log noise. |
