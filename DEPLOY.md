# Hosting the BranLang web IDE

On your own computer, just run `python app.py` and open http://127.0.0.1:5000. Nothing on this page is needed for that.

This page is for putting the IDE **where other people can reach it**: a server, a cloud host, a school network.
There, visitors run their own code on your machine, so the IDE runs in **safe mode** (see ARCHITECTURE.md
section 7), and you add a few protections around it.

## What protects the server

| Protection | Default | Setting |
|---|---|---|
| Safe mode: no files, no `.bl` imports; each program in a limited worker process | on whenever not `python app.py` on localhost | `BRANLANG_SAFE_MODE=1` / `0` |
| Time limit per program | 5 seconds | `BRANLANG_TIME_LIMIT` |
| Memory limit per program (Linux/macOS) | 512 MB | `BRANLANG_MEMORY_LIMIT_MB` |
| Output limit per program | 100,000 characters | `BRANLANG_OUTPUT_LIMIT` |
| Plots per program (later plots are left out with a note) | 2,000,000 characters of drawing | `BRANLANG_PLOT_LIMIT` |
| Time a visitor may take to read each 64 KB of a reply (then the connection is dropped) | 15 seconds | `BRANLANG_SEND_TIMEOUT` |
| Time to read a whole reply, after the program's time limit and 2 seconds | 60 seconds | `BRANLANG_SEND_TIME_LIMIT` |
| Time a visitor may take to send a request | 20 seconds | `BRANLANG_UPLOAD_TIME_LIMIT` |
| Runs one visitor (IPv4 address or IPv6 /64) can have open at the same time | 4 | `BRANLANG_OPEN_PER_VISITOR` |
| Runs open at the same time in all (keep it below the gunicorn threads, 8) | 6 | `BRANLANG_MAX_OPEN` |
| Programs running at the same time (others wait up to 3 s, then get "busy") | number of CPUs, at least 2 | `BRANLANG_MAX_RUNS` |
| Runs per visitor per minute | 30 (bursts of 10) | `BRANLANG_RUNS_PER_MINUTE` |
| Request size | 1 MB | — |
| AI autocomplete (spends **your** Gemini quota) | off | `BRANLANG_AUTOCOMPLETE=1`, then `BRANLANG_COMPLETIONS_PER_MINUTE` (6) |
| Server runs as a user with no rights (Docker image) | yes | — |

The limits on running programs and on requests are kept inside one server process. Run **one** gunicorn worker
(with threads), as the Dockerfile does. More workers would each get their own limits.

## With Docker (recommended)

```bash
docker build -t branlang-ide .
docker run -d --name branlang -p 8000:8000 --read-only --tmpfs /tmp \
  --memory 1g --cpus 2 --pids-limit 200 branlang-ide
```

The image runs gunicorn as a user with no password, shell or home folder. `--read-only --tmpfs /tmp` stops
anything from changing the image's files; `--memory`, `--cpus` and `--pids-limit` cap the whole container.

Never put your `.env` file in the image (`.dockerignore` leaves it out). If you turn autocomplete on, pass the key
when starting the container: `-e BRANLANG_AUTOCOMPLETE=1 -e GOOGLE_API_KEY=...`.

## Without Docker

```bash
pip install -r requirements-deploy.txt
gunicorn --workers 1 --threads 8 --timeout 60 --bind 127.0.0.1:8000 branlang.app:app
```

Run it from the top of the repository, or after `pip install "branlang[ide]" gunicorn`, from any folder. (The
older target `app:app` still works from the top of the repository: the `app.py` launcher there hands over to
`branlang.app`.)

Run it as a separate user account that owns nothing else on the machine.

## Behind a reverse proxy (nginx, Caddy, a cloud load balancer)

Put the IDE behind a proxy that handles HTTPS. Then every request seems to come from the proxy, so tell the IDE
how many proxies are in front of it, and it reads the visitor's real address from `X-Forwarded-For`:

```bash
docker run ... -e BRANLANG_PROXY_COUNT=1 branlang-ide
```

Only set `BRANLANG_PROXY_COUNT` when a proxy you control is in front: otherwise visitors could fake the header to
get around the per-visitor limits. The proxy can add its own rate limit too (nginx: `limit_req`).

The Run button streams output and live charts from `/run_live` while the program runs. The reply carries
`X-Accel-Buffering: no`, which nginx obeys; for other proxies, turn response buffering off for `/run_live`
(nginx: `proxy_buffering off;`), or the output appears only when the program ends. Each live run holds a run slot
for at most the time limit plus 2 seconds, even if the visitor never reads the reply. It holds a gunicorn thread
until the reply is sent: a visitor who stops reading is cut off after `BRANLANG_SEND_TIMEOUT` seconds, and one who
reads very slowly after `BRANLANG_SEND_TIME_LIMIT`. One visitor can hold at most `BRANLANG_OPEN_PER_VISITOR` threads
and all visitors together `BRANLANG_MAX_OPEN`, so at least 2 of the 8 threads stay free for the page itself; a few
visitors who read slowly on purpose can still make others wait about a minute (503 "busy"). Raising
`BRANLANG_PLOT_LIMIT` also raises the memory one run can take on the server (up to about 12 times the limit while
the reply is read), so give the server more memory if you raise it. For more protection, let
the proxy limit connections per visitor (nginx: `limit_conn`) and read request bodies before passing them on
(nginx does by default). Gunicorn itself has no time limit for the first lines of a request (its headers), which come
before BranLang sees it: without a proxy in front, one visitor who opens 8 connections and never finishes those lines
blocks the whole site, so a public playground needs a proxy that reads the headers first (nginx does:
`client_header_timeout`). Visitors behind one shared address (a school network) share these per-visitor limits:
raise them there.

## Check it

After starting, open the IDE and run `show(read_file("app.py"))`. It must answer
"read_file() is turned off in the web playground (safe mode)...". If it prints the file, safe mode is off: stop the
server and check `BRANLANG_SAFE_MODE`.
