#!/usr/bin/env python3
"""Sync Nanoleaf panels with a Hue room, using the Hue motion sensor as an early trigger.

Motion from the Hue motion sensor turns the Nanoleaf on straight away, without
waiting for the Hue bridge to switch the room's lights on. After that the Hue
room's on/off state takes over: the Nanoleaf follows it and turns off when the
room turns off. If the room doesn't come on within FLASH_SECONDS of motion (for
example in daylight, when Hue's own rules keep the lights off), the Nanoleaf
turns off again.

Listens to the Hue bridge's local event stream. Standard library only (Python 3.9+).
"""

import json
import os
import ssl
import sys
import threading
import time
import urllib.request

NANOLEAF_PORT = 16021
MAX_BACKOFF_SECONDS = 60
STREAM_TIMEOUT_SECONDS = 300
FLASH_SECONDS = 5

# The Hue bridge serves HTTPS with a self-signed certificate, so certificate
# checks are skipped for bridge requests. Only run this on a network you trust.
BRIDGE_TLS = ssl.create_default_context()
BRIDGE_TLS.check_hostname = False
BRIDGE_TLS.verify_mode = ssl.CERT_NONE


def log(message):
    now = time.time()
    stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
    print(f"{stamp}.{int(now * 1000) % 1000:03d}", message, flush=True)


def load_dotenv(path):
    """Load KEY=VALUE lines from a .env file into os.environ. Existing values win."""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def load_config():
    def required(name):
        value = os.environ.get(name, "").strip()
        if not value:
            sys.exit(f"Missing {name}. Copy .env.example to .env and fill it in.")
        return value

    return {
        "hue_ip": required("HUE_BRIDGE_IP"),
        "hue_key": required("HUE_APP_KEY"),
        "group_id": required("HUE_GROUP_ID"),
        "light_ids": [x.strip() for x in os.environ.get("HUE_LIGHT_IDS", "").split(",") if x.strip()],  # optional
        "motion_id": os.environ.get("HUE_MOTION_ID", "").strip(),  # optional: blank turns motion triggering off
        "nano_ip": required("NANOLEAF_IP"),
        "nano_token": required("NANOLEAF_TOKEN"),
        "effect": os.environ.get("NANOLEAF_EFFECT", "").strip(),
        "timing": os.environ.get("TIMING", "").strip().lower() in ("1", "true", "yes", "on"),
    }


def hue_request(cfg, path, accept=None):
    headers = {"hue-application-key": cfg["hue_key"]}
    if accept:
        headers["Accept"] = accept
    return urllib.request.Request(f"https://{cfg['hue_ip']}{path}", headers=headers)


def read_room_on(cfg):
    """Return the room's current on/off state from the bridge."""
    req = hue_request(cfg, f"/clip/v2/resource/grouped_light/{cfg['group_id']}")
    with urllib.request.urlopen(req, context=BRIDGE_TLS, timeout=10) as resp:
        return json.loads(resp.read())["data"][0]["on"]["on"]


def read_light_on(cfg, light_id):
    """Return one light's current on/off state from the bridge."""
    req = hue_request(cfg, f"/clip/v2/resource/light/{light_id}")
    with urllib.request.urlopen(req, context=BRIDGE_TLS, timeout=10) as resp:
        return json.loads(resp.read())["data"][0]["on"]["on"]


def nanoleaf_put(cfg, resource, payload):
    url = f"http://{cfg['nano_ip']}:{NANOLEAF_PORT}/api/v1/{cfg['nano_token']}/{resource}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        method="PUT",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=10):
        pass


def apply_room_state(cfg, on, reason="Hue room"):
    started = time.monotonic()
    nanoleaf_put(cfg, "state", {"on": {"value": on}})
    if on and cfg["effect"]:
        nanoleaf_put(cfg, "effects", {"select": cfg["effect"]})
    timing = ""
    if cfg["timing"]:
        timing = f" [Nanoleaf PUT took {(time.monotonic() - started) * 1000:.0f} ms]"
    log(f"Nanoleaf {'on' if on else 'off'} ({reason}){timing}")


class NanoleafSync:
    """Keeps the Nanoleaf in step with the Hue room, with motion as an early 'on' trigger."""

    def __init__(self, cfg, room_on):
        self.cfg = cfg
        self.lock = threading.Lock()
        self.room_on = room_on  # last Hue room state seen
        self.nano_on = room_on  # last state sent to the Nanoleaf (adopted at startup, no PUT)
        self.gen = 0  # bumped whenever a pending flash-off should be cancelled

    def _set(self, on, reason):
        """Send on/off to the Nanoleaf. Caller must hold self.lock."""
        apply_room_state(self.cfg, on, reason)
        self.nano_on = on

    def room_changed(self, on):
        """The Hue room turned on or off: follow it."""
        with self.lock:
            self.room_on = on
            self.gen += 1
            if on != self.nano_on:
                self._set(on, f"Hue room {'on' if on else 'off'}")

    def motion(self):
        """Motion detected: turn on now, and flash off again if the room doesn't follow."""
        with self.lock:
            if self.nano_on:
                return
            self.gen += 1
            self._set(True, "motion")
            if not self.room_on:
                timer = threading.Timer(FLASH_SECONDS, self._flash_expired, args=(self.gen,))
                timer.daemon = True
                timer.start()

    def _flash_expired(self, gen):
        with self.lock:
            # Ignore if the room came on, the state changed, or a newer motion event took over.
            if gen != self.gen or self.room_on or not self.nano_on:
                return
            try:
                self._set(False, f"Hue lights did not come on within {FLASH_SECONDS} s")
            except Exception as exc:  # the timer thread must not die silently
                log(f"Error turning Nanoleaf off: {exc!r}")


def iter_sse_data(lines):
    """Yield the data field of each complete Server-Sent Event in raw byte lines."""
    data = []
    for raw in lines:
        line = raw.decode("utf-8").rstrip("\r\n")
        if not line:
            if data:
                yield "\n".join(data)
                data = []
        elif line.startswith("data:"):
            data.append(line[5:].removeprefix(" "))
        # Other fields (id:, event:, retry:) and comment lines are ignored.


def room_on_from_event(payload, group_id):
    """Return the room's new on/off value if this event payload reports it, else None."""
    try:
        events = json.loads(payload)
    except ValueError:
        return None
    if not isinstance(events, list):
        return None
    value = None
    for event in events:
        if not isinstance(event, dict):
            continue
        for resource in event.get("data", []):
            on = resource.get("on")
            if resource.get("id") == group_id and isinstance(on, dict) and "on" in on:
                value = on["on"]
    return value


def light_changes_from_event(payload, light_ids):
    """Return {light_id: on} for any of light_ids that this event payload reports."""
    try:
        events = json.loads(payload)
    except ValueError:
        return {}
    if not isinstance(events, list):
        return {}
    changes = {}
    for event in events:
        if not isinstance(event, dict):
            continue
        for resource in event.get("data", []):
            on = resource.get("on")
            rid = resource.get("id")
            if rid in light_ids and isinstance(on, dict) and "on" in on:
                changes[rid] = on["on"]
    return changes


def motion_from_event(payload, motion_id):
    """Return the motion sensor's reported motion (True/False) if this payload has it, else None."""
    try:
        events = json.loads(payload)
    except ValueError:
        return None
    if not isinstance(events, list):
        return None
    value = None
    for event in events:
        if not isinstance(event, dict):
            continue
        for resource in event.get("data", []):
            if resource.get("id") != motion_id:
                continue
            motion = resource.get("motion")
            if not isinstance(motion, dict):
                continue
            if isinstance(motion.get("motion"), bool):
                value = motion["motion"]
            else:
                report = motion.get("motion_report")
                if isinstance(report, dict) and isinstance(report.get("motion"), bool):
                    value = report["motion"]
    return value


def describe_event(payload):
    """Summarise the resources in an event payload for timing logs, e.g. 'light:1a2b3c4d on=True'."""
    try:
        events = json.loads(payload)
    except ValueError:
        return ["unparseable payload"]
    parts = []
    if not isinstance(events, list):
        return parts
    for event in events:
        if not isinstance(event, dict):
            continue
        for resource in event.get("data", []):
            detail = []
            on = resource.get("on")
            if isinstance(on, dict) and "on" in on:
                detail.append(f"on={on['on']}")
            motion = resource.get("motion")
            if isinstance(motion, dict):
                if "motion" in motion:
                    detail.append(f"motion={motion['motion']}")
                report = motion.get("motion_report")
                if isinstance(report, dict) and "motion" in report:
                    detail.append(f"motion={report['motion']}")
            rtype = resource.get("type", "?")
            rid = str(resource.get("id", "?"))[:8]
            parts.append(" ".join([f"{rtype}:{rid}", *detail]))
    return parts


def main():
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
    cfg = load_config()
    nano = None  # created once we know the room's state
    light_states = {}  # light id -> on, used when HUE_LIGHT_IDS is set
    delay = 1
    while True:
        try:
            # Re-read the room on every (re)connect so changes missed while
            # disconnected are still applied.
            if cfg["light_ids"]:
                light_states = {lid: read_light_on(cfg, lid) for lid in cfg["light_ids"]}
                state = any(light_states.values())
            else:
                state = read_room_on(cfg)
            if nano is None:
                nano = NanoleafSync(cfg, room_on=state)
                log(f"Started. Hue room is {'on' if state else 'off'}; Nanoleaf follows motion and the room.")
            else:
                nano.room_changed(state)

            req = hue_request(cfg, "/eventstream/clip/v2", accept="text/event-stream")
            with urllib.request.urlopen(req, context=BRIDGE_TLS, timeout=STREAM_TIMEOUT_SECONDS) as resp:
                log("Listening for Hue events")
                delay = 1
                for payload in iter_sse_data(resp):
                    if cfg["timing"]:
                        summary = describe_event(payload)
                        if summary:
                            log("event: " + ", ".join(summary))
                    if cfg["light_ids"]:
                        # Individual lights report a change about a second before the room group does.
                        changes = light_changes_from_event(payload, cfg["light_ids"])
                        if changes:
                            light_states.update(changes)
                            room = any(light_states.values())
                            if room != nano.room_on:
                                nano.room_changed(room)
                    else:
                        room = room_on_from_event(payload, cfg["group_id"])
                        if room is not None and room != nano.room_on:
                            nano.room_changed(room)
                    if cfg["motion_id"] and motion_from_event(payload, cfg["motion_id"]):
                        nano.motion()
            log("Hue event stream closed")
        except KeyboardInterrupt:
            raise
        except Exception as exc:  # keep running through network and bridge errors
            log(f"Error: {exc!r}")
        log(f"Reconnecting in {delay}s")
        time.sleep(delay)
        delay = min(delay * 2, MAX_BACKOFF_SECONDS)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("Stopped.")
