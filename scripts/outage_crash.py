"""Was a crashed scrape a site outage? Reads the scrape log's last traceback.

    python outage_crash.py scrape.log    -> exit 0 and prints "<host>: <reason>"
                                            for an outage, exit 1 otherwise

A state's site timing out, refusing or dropping connections, failing DNS,
rate-limiting (429) or erroring (5xx) is an outage: the bills already scraped
are synced and the next pass resumes, so the job warns instead of failing
(state-bill-watcher.yml). Anything else -- a scraper bug, "no objects
returned", a bad page -- is a real failure.
"""
import re
import sys

NETWORK = re.compile(
    r"^(?:requests\.exceptions\.|urllib3\.exceptions\.|socket\.|builtins\.)?"
    r"(ConnectTimeout|ReadTimeout|Timeout|ConnectionError|ConnectTimeoutError|ReadTimeoutError|"
    r"NewConnectionError|NameResolutionError|MaxRetryError|ProtocolError|ChunkedEncodingError|"
    r"TimeoutError|ConnectionResetError|ConnectionRefusedError|timeout|gaierror)\b")
HTTP_ERROR = re.compile(r"^(?:requests\.exceptions\.|scrapelib\.)?HTTPError\b.*\b(429|5\d\d)\b")
WRAPPED = re.compile(r"^RuntimeError\b.*(Max retries exceeded|HTTPS?ConnectionPool|timed out)")


def final_exception(log):
    """The exception line that ends the log's last traceback (in a chained
    traceback, the last one is what finally stopped the scraper), if any."""
    start = log.rfind("Traceback (most recent call last):")
    if start < 0:
        return None
    for line in log[start:].splitlines()[1:]:
        if line.strip() and not line[0].isspace():
            return line.strip()
    return None


def outage(log):
    line = final_exception(log)
    if not line:
        return None
    if not (NETWORK.match(line) or HTTP_ERROR.match(line) or WRAPPED.match(line)):
        return None
    host = re.search(r"host='([^']+)'", line) or re.search(r"https?://([^/\s:]+)", line)
    reason = "rate limited (429)" if " 429 " in f" {line} " else line.split(":", 1)[0].rsplit(".", 1)[-1]
    return f"{host.group(1) if host else 'the site'}: {reason}"


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8", errors="replace") as handle:
        found = outage(handle.read()[-200000:])
    if found:
        print(found)
    sys.exit(0 if found else 1)
