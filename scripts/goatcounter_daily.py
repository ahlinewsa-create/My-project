import datetime as dt
import json, os, urllib.parse, urllib.request, urllib.error
from zoneinfo import ZoneInfo

import time

API = "https://tal3d-stats.goatcounter.com/api/v0/stats/"
RETRYABLE = {404, 408, 429, 500, 502, 503, 504}


def fetch_stats(endpoint, params, token):
    url = API + endpoint + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(
        url, headers={"Authorization": "Bearer " + token,
                      "Accept": "application/json", "Content-Type": "application/json"}
    )
    for attempt, delay in enumerate((0, 2, 5, 10), 1):
        if delay:
            time.sleep(delay)
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                result = json.load(response)
            if not isinstance(result, dict):
                raise ValueError("Unexpected GoatCounter response")
            return result
        except urllib.error.HTTPError as error:
            print(f"GoatCounter {endpoint}: HTTP {error.code} (attempt {attempt}/4)", flush=True)
            if error.code not in RETRYABLE or attempt == 4:
                raise
        except (urllib.error.URLError, TimeoutError, ValueError) as error:
            print(f"GoatCounter {endpoint}: {type(error).__name__} (attempt {attempt}/4)", flush=True)
            if attempt == 4:
                raise


def daily_hits(params, token):
    try:
        return fetch_stats("hits", dict(params, limit=100), token)
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        # A 404 alone does not mean zero visits. The independent totals
        # endpoint must confirm zero visitors including events.
        totals = fetch_stats("total", params, token)
        if type(totals.get("total")) is int and totals["total"] == 0:
            print("GoatCounter confirmed no visitors or events for this date.")
            return {"hits": [], "more": False}
        raise RuntimeError("Path breakdown unavailable; totals do not confirm zero") from None


token = os.environ["GOATCOUNTER_API_TOKEN"]
day = dt.datetime.now(ZoneInfo("Asia/Riyadh")).date() - dt.timedelta(days=1)
start = dt.datetime.combine(day, dt.time(), ZoneInfo("Asia/Riyadh"))
end = start + dt.timedelta(days=1)
params = {
    "start": start.astimezone(dt.timezone.utc).isoformat().replace("+00:00", "Z"),
    "end": end.astimezone(dt.timezone.utc).isoformat().replace("+00:00", "Z"),
}
try:
    result = daily_hits(params, token)
except urllib.error.HTTPError as error:
    raise SystemExit(f"GoatCounter API returned HTTP {error.code} after permitted retries; report not generated.") from None
except (urllib.error.URLError, TimeoutError, ValueError, RuntimeError) as error:
    raise SystemExit(f"GoatCounter data unavailable ({type(error).__name__}); report not generated.") from None
hits = result.get("hits")
if not isinstance(hits,list):
    raise SystemExit("Unexpected API response: missing hits")
if result.get("more"):
    raise SystemExit("API result has additional pages; report stopped to avoid incomplete counts")
links = {name:0 for name in ("cults3d","telegram","paypal","instagram","whatsapp","tiktok")}
pages = 0
for hit in hits:
    path = str(hit.get("path","")).lstrip("/").lower()
    count = int(hit.get("count") or 0)
    if path.startswith("outbound/"):
        name = path.partition("/")[2]
        if name in links:
            links[name] += count
    elif not hit.get("event"):
        pages += count
lines = ["# TaL 3D — "+day.isoformat(), "", "Page visits: "+str(pages), "Link clicks: "+str(sum(links.values())), ""]
lines += [name+": "+str(count) for name,count in links.items()]
lines += ["", "Clicks are not confirmed purchases or donations."]
report = "\n".join(lines)+"\n"
os.makedirs("reports",exist_ok=True)
with open("reports/daily.md","w") as f: f.write(report)
if os.environ.get("GITHUB_STEP_SUMMARY"):
    with open(os.environ["GITHUB_STEP_SUMMARY"],"a") as f: f.write(report)
print(report)
