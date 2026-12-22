# tg-ws-relay — own WSS relay for tg-ws-proxy (cf_worker mode)

Self-hosted replacement for the Cloudflare Worker fallback: the Android APK
(and the HA add-on) can point their `--cfproxy-worker-domain` UI field at this
relay instead of `*.workers.dev` (whose SNI is blocked by RKN / mobile ISPs).

```
Telegram app ──MTProto──▶ 127.0.0.1:1443 (embedded proxy)
                               │
                               └──WSS──▶ <relay-host>:443 /apiws?dst=<dc_ip>&dc=<n>
                                             │ (binary WS frames, valid LE cert)
                                             └──raw TCP──▶ dst:443 (Telegram DC)
```

Why it survives mobile ISPs where workers.dev dies: the phone sees ordinary
WSS to a personal hostname with a real Let's Encrypt certificate — no shared
`workers.dev` SNI, no public CF-fronted domains, no MTProto fingerprint on
the wire (it is encrypted end-to-end by MTProto itself).

## Files

- `relay.py` — the relay (~150 lines, stdlib + `websockets`).
- `Dockerfile` / `docker-compose.yml` — relay on host port 443, certbot as a
  oneshot tool service (profile `tools`).
- `le/` — Let's Encrypt state (created on first issuance; git-ignored).

## Hostname scheme (sslip.io)

The deployment uses `185-182-219-117.sslip.io` — wildcard DNS that resolves
to the server IP itself. Zero registration, zero DNS management, and moving
to a new server automatically means a new hostname (the IP is embedded in it)
— just re-issue the cert. To upgrade to a real personal domain later: point
its A-record at the server, set `RELAY_HOSTNAME`, re-issue, update the UI
field in the app. Nothing else changes.

IMPORTANT: use the **dash** form (`185-182-219-117.sslip.io`), not the dotted
one (`185.182.219.117.sslip.io`). Both resolve identically, but OpenSSL 1.1.1
(Python-3.11-era stacks) mis-handles the dotted form during certificate
matching and fails with `SSLCertVerificationError: IP address mismatch`
(reproduced live: curl/OpenSSL-3 passes, Python 3.11.1/OpenSSL 1.1.1q fails).
The dash form matches as an ordinary DNS name everywhere.

## Bootstrap on a fresh host (the "15-minute rotation" runbook)

```bash
# 0. Prereqs: docker + compose plugin, ports 80/443 free, outbound 443 OK.
docker compose version

# 1. Get the files (git clone this repo or scp server/tg-ws-relay/).
cd tg-ws-relay

# 2. Issue the certificate (needs port 80 free for ~seconds, HTTP-01).
#    RELAY_HOSTNAME=<ip-with-dashes>.sslip.io  (for the new server IP)
#    NOTE: --service-ports is required -- `compose run` publishes ports
#    declared in the service only with that flag, otherwise the standalone
#    challenge server stays unreachable and LE gets connection refused.
docker compose run --rm --service-ports certbot certonly \
  --standalone -d "$RELAY_HOSTNAME" \
  --agree-tos --non-interactive -m plarkin@5corners.ru \
  --keep-until-expiring

# 3. Run the relay.
docker compose up -d --build relay
docker compose logs --tail 20 relay   # expect "tg-ws-relay up on :8443"

# 4. Renewal (user crontab, weekly; LE renews at 30 days left):
#    17 4 * * 1 cd <path>/tg-ws-relay && docker compose run --rm --service-ports certbot renew --quiet && docker compose restart relay
```

Client side: open the app → settings field for worker domains →
`<ip-with-dots>.sslip.io` (comma-separated list is allowed; entries are
tried before all other fallbacks). No APK change needed since v0.6.1.

## Security notes

- `dst` is whitelist-filtered to known Telegram DC IPs (upstream
  `DC_DEFAULT_IPS` + `DC_TEST_IPS`); everything else is closed with 1008.
  **Never** remove this filter — the relay would become an open TCP proxy.
- Traffic payload is MTProto ciphertext; the relay never sees plaintext.
- Certs live in `./le` (bind-mounted read-only into the relay container).
- Container runs as root only to read certbot-owned privkey from the bind
  mount; the attack surface is the 150-line relay itself.

## Verification

```bash
# from any network (incl. RF mobile):
curl -si https://<hostname>/apiws | head -3      # TLS ok + 426 Upgrade Required
# full WS handshake test:
python - <<'PY'
import asyncio, websockets
async def t():
    uri = "wss://<hostname>/apiws?dst=149.154.167.51&dc=2"
    async with websockets.connect(uri, subprotocols=["binary"]) as ws:
        print("connected:", ws.subprotocol)
        await ws.send(b"\x00" * 64)   # garbage; DC closes -> relay closes
        try:
            print("recv:", (await asyncio.wait_for(ws.recv(), 10))[:16])
        except Exception as e:
            print("closed as expected:", type(e).__name__)
asyncio.run(t())
PY
```
