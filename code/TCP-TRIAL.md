# ESP32-CAM HTTP transfer experiment

Build with `pio run -e esp32cam-tcp`. This environment raises lwIP's
per-connection TCP send buffer from four to eight 1,440-byte segments
for all connections. Static Web UI assets at least 32 KiB on disk use the
two-segment limit by default, based on the compressed file when available.
The cutoff keeps small resources on the standard sender. Camera responses,
API handlers and the file manager retain their normal behavior. Native IPv6
clients use the standard sender. The regular esp32cam build is unchanged.

Large assets return `X-TX-Profile: limit` when the override is installed,
including requests with cache-busting parameters. For a direct comparison
use exactly `?tx=wide` on a large asset to select the standard sender.

Use GET on `/img_tmp/alg_roi.jpg` or `/flow_overview.jpg` with exactly one
of the following queries. Check the returned `X-TX-Profile` header and
validate the complete body before comparing times.

| Query | Sender |
| --- | --- |
| `?tx=wide` | Standard, with the larger buffer |
| `?tx=pace` | Writes up to one segment and sleeps 20 ms after each full write |
| `?tx=limit` | Allows two segments of outstanding data including response headers, polling every 20 ms and timing out after 5 s per write |

The limiter supports IPv4 clients including IPv4-mapped addresses. The
send override is scoped to the current handler on the plain HTTP server.
Recheck the private lwIP PCB layout and HTTPD default send symbol when
changing ESP-IDF from 5.4.1. The limiter delays the HTTP handler and can
block unrelated requests. Check concurrent status requests when tuning it.

At `/metrics?detail=1`, the full-buffer, retry, timeout recovery, fast
recovery and zero-window counters count one-second observations across
all established port 80 sessions. They can overlap and miss short events.
They do not measure packet loss. Maximum consecutive retries is a sampled
high-water mark since boot. Record deltas across each transfer and check
uptime, signal, concurrent sessions and free internal RAM.

## Overview latency

The authenticated GET endpoint `/overview.json` returns the four display
fields per sequence (`value`, `pre`, `raw`, `error`), process status, device
date, CPU temperature, signal strength, uptime and round count. It reads
the current in-memory results without triggering a reading or preview.
The overview page uses this endpoint once per refresh. An HTTP 404 selects
the four legacy endpoints for the lifetime of the page.

On `/overview.json`, `/json`, `/statusflow`, `/date` and `/metrics`, a
successful response of up to 1,440 bytes including headers uses one initial
transport write. Larger responses retain normal HTTPD framing. In the
esp32cam-tcp build, append exactly `?tx=split` to compare the original
HTTPD sender on the same connection. No connection-wide options change.

From the repository root run `python3 code/tests/test_small_response.py`
and `node --test code/tests/test_overview.js` for the host tests.

## Fast pages

Run `python3 tools/bundle-overview.py html` on a fresh directory of staged
HTML assets before replacing the commit hash and gzipping files. The CI
workflow does this for the packaged UI. The source index works without
the bundler and loads separate assets. The packaged index embeds the
overview iframe, menu styles and shared script. Files up to 12 KiB use
a fixed length response when scratch memory is available.

The overview requests `/img_tmp/alg_roi.jpg?size=small`. The last annotated
frame has an optional scaled thumbnail in unused JPEG buffer space. If no
thumbnail fits, the handler serves the original image. Full resolution
continues to use `/img_tmp/alg_roi.jpg` without a query.

The previous-value editor uses `GET /overview.json?view=prevalue` for raw
and current previous values in all sequences. The previous value is rounded
exactly as in the read-only single-sequence API. Only the update button
submits a value. Run `node --test code/tests/test_prevalue.js` with fake
inputs to exercise updates without contacting a meter.
