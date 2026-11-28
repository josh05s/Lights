#!/usr/bin/env python3
"""Mirror a Hue room's on/off state onto Nanoleaf panels.

Hue's own motion automation switches the room's lights on. This program listens
to the Hue bridge's local event stream and switches the Nanoleaf on or off to
match. Standard library only (Python 3.9+).
"""

import json
import os
import ssl
import sys
import time
import urllib.request

NANOLEAF_PORT = 16021
MAX_BACKOFF_SECONDS = 60
STREAM_TIMEOUT_SECONDS = 300

# The Hue bridge serves HTTPS with a self-signed certificate, so certificate
# checks are skipped for bridge requests. Only run this on a network you trust.
BRIDGE_TLS = ssl.create_default_context()
BRIDGE_TLS.check_hostname = False
BRIDGE_TLS.verify_mode = ssl.CERT_NONE


def log(message):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), message, flush=True)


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
        "nano_ip": required("NANOLEAF_IP"),
        "nano_token": required("NANOLEAF_TOKEN"),
        "effect": os.environ.get("NANOLEAF_EFFECT", "").strip(),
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


def apply_room_state(cfg, on):
    nanoleaf_put(cfg, "state", {"on": {"value": on}})
    if on and cfg["effect"]:
        nanoleaf_put(cfg, "effects", {"select": cfg["effect"]})
    log(f"Nanoleaf {'on' if on else 'off'} (Hue room {'on' if on else 'off'})")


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


def main():
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
    cfg = load_config()
    last = None  # last room state we have acted on
    delay = 1
    while True:
        try:
            # Re-read the room on every (re)connect so changes missed while
            # disconnected are still applied.
            state = read_room_on(cfg)
            if last is None:
                last = state
                log(f"Started. Hue room is {'on' if state else 'off'}; Nanoleaf follows the next change.")
            elif state != last:
                apply_room_state(cfg, state)
                last = state

            req = hue_request(cfg, "/eventstream/clip/v2", accept="text/event-stream")
            with urllib.request.urlopen(req, context=BRIDGE_TLS, timeout=STREAM_TIMEOUT_SECONDS) as resp:
                log("Listening for Hue events")
                delay = 1
                for payload in iter_sse_data(resp):
                    state = room_on_from_event(payload, cfg["group_id"])
                    if state is not None and state != last:
                        apply_room_state(cfg, state)
                        last = state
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
