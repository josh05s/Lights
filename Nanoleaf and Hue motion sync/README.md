# Hue → Nanoleaf sync

For day-to-day management (start, stop, logs, updates, troubleshooting), see [MANAGING.md](MANAGING.md).

When the Hue room turns on (for example from the Hue motion sensor automation), the Nanoleaf panels turn on too. When the room turns off, they turn off.

The program reads the Hue bridge's local event stream and calls the Nanoleaf's local REST API. Nothing goes through the cloud.

## Requirements

- Python 3.9+ (no third-party packages)
- A Hue bridge and a Nanoleaf controller on the same LAN
- A machine that stays on and is on that network (Raspberry Pi, NAS, Mac mini, etc.). A laptop that sleeps will miss events.

## One-time setup

1. **Reserve static IPs** for the bridge and the Nanoleaf controller in your router's DHCP settings.

2. **Hue app key.** Press the link button on the bridge, then within 30 seconds run:

   ```bash
   curl -sk -X POST https://<bridge-ip>/api \
     -d '{"devicetype":"hue_nanoleaf_sync","generateclientkey":true}'
   ```

   Copy `success.username` from the response. That is `HUE_APP_KEY`.

3. **Room group id.** List the rooms and find the room that contains your motion sensor's lights:

   ```bash
   curl -sk -H "hue-application-key: <app-key>" https://<bridge-ip>/clip/v2/resource/room
   ```

   In that room's `services` list, take the `rid` of the entry with `"rtype": "grouped_light"`. That is `HUE_GROUP_ID`.

4. **Nanoleaf token.** Hold the Nanoleaf controller's power button for 5–7 seconds until the LED flashes, then within 30 seconds run:

   ```bash
   curl -X POST http://<nanoleaf-ip>:16021/api/v1/new
   ```

   The `auth_token` in the response is `NANOLEAF_TOKEN`.

5. **Config.** Copy `.env.example` to `.env` and fill it in. `.env` holds your keys and is git-ignored. Never commit it.

## Run

```bash
cd ~/Projects/Lights/"Nanoleaf and Hue motion sync"
python3 hue_nanoleaf_sync.py
```

Stop with Ctrl-C.

## Checks

- Trigger the motion sensor. The log should show `Nanoleaf on`.
- When the Hue room turns off, the log should show `Nanoleaf off`.
- Briefly drop the bridge or Wi-Fi. The log should show a reconnect, and syncing should continue afterwards.

## Notes and limits

- The bridge uses a self-signed certificate, so the program does not verify it. Only run it on a LAN you trust.
- The Nanoleaf only follows on/off. If a Hue automation fires during a Nanoleaf effect, Hue may override the effect. Hue does not restore it afterwards.
- The Nanoleaf follows the room's on/off state, which Hue's motion automation controls. It does not read the raw sensor, so the sensor's timeout applies.
- Nanoleaf Essentials (Matter) products may use a different API from the OpenAPI on port 16021 that this targets. Check before relying on it.
- Nothing here has been tested against real hardware yet. Run the checks above first.
