# Hue → Nanoleaf sync

For day-to-day management (start, stop, logs, updates, troubleshooting), see [MANAGING.md](MANAGING.md).

When the Hue motion sensor sees motion, the Nanoleaf panels turn on straight away, without waiting for the Hue lights. The Hue room's on/off state then takes over: when the room turns off, the panels turn off too. If the Hue lights don't come on within 5 seconds of motion (for example in daylight, when Hue's own rules keep them off), the panels turn off again.

The program reads the Hue bridge's local event stream and calls the Nanoleaf's local REST API. Nothing goes through the cloud.

## Requirements

- Python 3.9+ (no third-party packages)
- A Hue bridge and a Nanoleaf controller on the same LAN
- A machine that stays on and is on that network (Raspberry Pi, NAS, Mac mini, etc.). On a Mac, the LaunchAgent keeps it awake while on power. On battery the Mac sleeps and misses events until it wakes.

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

   **Motion sensor (optional).** To turn the Nanoleaf on as soon as the sensor sees motion, list the sensors with `curl -sk -H "hue-application-key: <app-key>" https://<bridge-ip>/clip/v2/resource/motion`. Copy the `id` of your sensor. That is `HUE_MOTION_ID`. Leave it blank to follow the room only.

   **Light ids (recommended).** Set `HUE_LIGHT_IDS` to the comma-separated ids of every light in the room, so the panels turn off as soon as the lights do. `MANAGING.md` has a command that prints them. Leave it blank to use the room group instead, which reports changes about a second later.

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

- Trigger the motion sensor. The log should show `Nanoleaf on (motion)`, then the Hue room turning on within about a second.
- When the Hue room turns off, the log should show `Nanoleaf off`.
- Briefly drop the bridge or Wi-Fi. The log should show a reconnect, and syncing should continue afterwards.

## Notes and limits

- The bridge uses a self-signed certificate, so the program does not verify it. Only run it on a LAN you trust.
- The Nanoleaf only follows on/off. If a Hue automation fires during a Nanoleaf effect, Hue may override the effect. Hue does not restore it afterwards.
- Motion turns the Nanoleaf on about 0.4–0.8 s before the Hue bridge reports the lights on. The bulbs themselves may be slightly later. With `HUE_LIGHT_IDS` set, the panels turn off about 0.1 s after the bridge reports the lights off.
- On a MacBook running the LaunchAgent, the Mac stays awake while on power, so the sync keeps running. Choosing Sleep yourself or closing the lid still sleeps it. On battery it sleeps as usual.
- Nanoleaf Essentials (Matter) products may use a different API from the OpenAPI on port 16021 that this targets. Check before relying on it.
- Tested on real hardware: turn-on from motion, and turn-off when the room goes off. Not yet tested: the 5-second flash-off when the lights don't come on (for example in daylight).
