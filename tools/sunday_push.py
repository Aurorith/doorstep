"""Sends the empty Sunday wake-up to Clay's phone (see .github/workflows/sunday-report.yml).

Secrets: VAPID_PRIVATE (the app's push key, base64url), PUSH_SUB (the code from Doorstep Settings, "DSW1.<base64url JSON>").
Scheduled runs: only the run that matches Eastern time today goes ahead, and it waits until 12:00 pm Eastern.
A manual run (workflow_dispatch) sends right away, for testing.
"""
import base64, datetime, json, os, sys, time
from zoneinfo import ZoneInfo
from pywebpush import webpush, WebPushException
from py_vapid import Vapid02

ET = ZoneInfo("America/New_York")


def b64d(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def main():
    sched = os.environ.get("SCHEDULE", "")
    now = datetime.datetime.now(ET)
    if sched:
        off = int(now.utcoffset().total_seconds() // 3600)          # -4 in summer, -5 in winter
        mine = {"40 15 * * 0": -4, "40 16 * * 0": -5}.get(sched)
        if mine != off:
            print("Not this run's season (UTC%+d). Nothing to do." % off)
            return
        if now.weekday() != 6:
            print("Not Sunday in Eastern time.")
            return
        noon = now.replace(hour=12, minute=0, second=0, microsecond=0)
        if now > noon + datetime.timedelta(hours=6):
            print("Too late in the day; skipping.")
            return
        wait = (noon - now).total_seconds()
        if wait > 0:
            print("Waiting %d s until 12:00 pm Eastern." % wait)
            time.sleep(wait)
    code = os.environ.get("PUSH_SUB", "").strip()
    key = os.environ.get("VAPID_PRIVATE", "").strip()
    if not code or not key:
        sys.exit("The Sunday report isn't linked yet (PUSH_SUB or VAPID_PRIVATE secret missing).")
    if not code.startswith("DSW1."):
        sys.exit("PUSH_SUB isn't a Doorstep code.")
    sub = json.loads(b64d(code[5:]).decode())
    vapid = Vapid02.from_raw(key.encode())
    try:
        r = webpush(subscription_info=sub, data=None, vapid_private_key=vapid,
                    vapid_claims={"sub": "mailto:clslade97@gmail.com"}, ttl=6 * 3600, headers={"Urgency": "high"})
        print("Sent:", getattr(r, "status_code", r))
    except WebPushException as e:
        status = e.response.status_code if e.response is not None else None
        if status in (404, 410):
            sys.exit("The phone's notification link has expired. In Doorstep Settings, turn the Sunday report off and on and send the new code.")
        raise


if __name__ == "__main__":
    main()
