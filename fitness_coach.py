#!/usr/bin/env python3
"""Scheduled fitness coach - runs daily at 4:30am.
Reads Garmin data via MCP tools, analyzes training, sends Telegram report.
Daily on weekdays; Mondays add Training Status metrics + weekly plan."""

import json
import os
import subprocess
import sys
import time
import urllib.request
import urllib.parse

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATE_DIR = os.path.join(BASE_DIR, "state")
LOG_DIR = os.path.join(BASE_DIR, "logs")
FITNESS_SESSION_FILE = os.path.join(STATE_DIR, "fitness_session_id.txt")
FITNESS_MEMORY_FILE = os.path.join(STATE_DIR, "fitness_memory.md")
FITNESS_LOG = os.path.join(LOG_DIR, "fitness_coach.log")

CLAUDE_TIMEOUT_SECONDS = 900


def _load_env() -> None:
    env_file = os.path.join(BASE_DIR, ".env")
    if not os.path.exists(env_file):
        return
    with open(env_file) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, val = line.partition("=")
                os.environ.setdefault(key.strip(), val.strip())


_load_env()

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")


def log(msg: str) -> None:
    os.makedirs(LOG_DIR, exist_ok=True)
    ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    entry = f"[{ts}] {msg}\n"
    with open(FITNESS_LOG, "a") as f:
        f.write(entry)
    print(entry, end="", flush=True)


def send_telegram(text: str) -> None:
    limit = 4000
    chunks, remaining = [], text
    while remaining:
        if len(remaining) <= limit:
            chunks.append(remaining)
            break
        split_at = remaining.rfind("\n", 0, limit)
        if split_at <= 0:
            split_at = limit
        chunks.append(remaining[:split_at])
        remaining = remaining[split_at:]

    for chunk in chunks:
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        data = urllib.parse.urlencode({"chat_id": TELEGRAM_CHAT_ID, "text": chunk}).encode()
        try:
            urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=10)
        except Exception as e:
            log(f"Telegram send failed: {e}")
        time.sleep(0.5)


def get_session_id() -> str:
    try:
        with open(FITNESS_SESSION_FILE) as f:
            return f.read().strip()
    except FileNotFoundError:
        return ""


def set_session_id(sid: str) -> None:
    os.makedirs(STATE_DIR, exist_ok=True)
    tmp = FITNESS_SESSION_FILE + ".tmp"
    with open(tmp, "w") as f:
        f.write(sid)
    os.replace(tmp, FITNESS_SESSION_FILE)


def is_monday() -> bool:
    import datetime
    return datetime.datetime.now().weekday() == 0


DAILY_PROMPT = """You are a personal fitness coach. This is your automated 4:30am daily routine.

STEP 1 - Read the athlete's memory file:
Read {memory_file} to load their profile, current goals, injuries, and recent training history.

STEP 2 - Collect Garmin data using MCP tools:
- get_recent_activities(limit=5) + get_activity_details(id) for yesterday's activities
  → Details include: cadence, running dynamics (ground contact, stride length, vertical oscillation),
    training_effect_label, training_load, RPE, stamina start/end, body_battery_drain
- get_sleep() for last night
- get_body_battery() for today
- get_stress() for today
- get_hrv_status() for HRV status
- get_training_readiness() for today's readiness score
- get_resting_heart_rate(days=7) for resting HR trend

STEP 3 - Generate the daily report in the athlete's language. Plain text for Telegram (no markdown headers, max 400 words):

Line 1: summary emoji (e.g. 💪 Great session / 😴 Recovery day / 🔥 Top effort)

Yesterday's summary: 2-3 lines on what they did, training quality, and sleep.

Recovery status: how they arrive today (very fresh / recovered / slightly fatigued / needs rest). Be direct and back it with numbers.

TODAY'S WORKOUT:
Type: [running/cycling/strength/rest/active recovery]
Duration: [time]
Intensity: [zone or description]
Details: [exactly what to do — be specific, like a real coach]

If recommending rest, explain why with data (low Body Battery, poor sleep, high load, etc).

STEP 4 - Update the memory file:
Append to {memory_file}:
- Compact summary of yesterday in the weekly log (format: "YYYY-MM-DD: [type] [distance/duration] [avg HR] [brief note]")
- Any relevant pattern or progression observation in coach notes
- If the file exceeds 250 lines, summarize older weeks into 1-2 lines each
""".format(memory_file=FITNESS_MEMORY_FILE)

WEEKLY_ADDENDUM = """

ADDITIONAL STEP (TODAY IS MONDAY) - Training Status:
Before the daily report, check these Garmin metrics:
- VO2 Max (current value and 30-day trend: rising/stable/declining)
- Training Status (Productive/Maintaining/Peaking/Recovery/Unproductive/Detraining)
- Training Load last 7 days vs previous 7
- Acute Load / Chronic Load ratio if available
- HRV last 2 weeks

Include a "This week's form:" block before the daily report with those metrics interpreted (3-4 lines, no unnecessary jargon).

At the END, add the WEEKLY PLAN (Mon-Sun) in compact format:
Mon: [type] - [duration] - [intensity] - [focus]
Tue: ...
[etc]

Base the plan on: accumulated load from the last 3 weeks, current training status, and goals from memory.
"""


def run() -> None:
    weekly = "--weekly" in sys.argv or is_monday()
    log(f"Starting fitness coach (weekly={weekly})")

    prompt = DAILY_PROMPT + (WEEKLY_ADDENDUM if weekly else "")
    session_id = get_session_id()

    cmd = [
        "claude", "-p", prompt,
        "--output-format", "json",
        "--dangerously-skip-permissions",
    ]
    if session_id:
        cmd += ["--resume", session_id]

    log(f"Invoking claude (session={'new' if not session_id else session_id[:8]}...)")

    try:
        proc = subprocess.run(
            cmd, cwd=BASE_DIR, capture_output=True, text=True,
            timeout=CLAUDE_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        log("Timeout expired")
        send_telegram("⏱ Fitness report timed out. Ask your assistant for today's report manually.")
        return

    raw = proc.stdout.strip()
    try:
        parsed = json.loads(raw)
    except Exception:
        log(f"JSON parse error. raw={raw[:300]}, stderr={proc.stderr[:300]}")
        send_telegram("⚠️ Error generating fitness report:\n\n" + (proc.stderr or raw)[:800])
        return

    new_sid = parsed.get("session_id")
    if new_sid:
        set_session_id(new_sid)

    result = parsed.get("result", "(no response)")
    if parsed.get("is_error"):
        log(f"Claude error: {result[:200]}")
        send_telegram("⚠️ Error in training analysis:\n\n" + result[:800])
        return

    log("Report generated, sending to Telegram")
    send_telegram(result)
    log("Done")


if __name__ == "__main__":
    run()
