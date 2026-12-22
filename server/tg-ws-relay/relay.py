#!/usr/bin/env python3
"""WSS relay for tg-ws-proxy 'cf_worker' fallback mode.

Contract (upstream raw_websocket.py + bridge.py of Flowseal/tg-ws-proxy):
    GET /apiws?dst=<dc_ip>&dc=<dc_id>   over TLS :443
    Sec-WebSocket-Protocol: binary
    -> binary WS frames <-> raw TCP to dst:443 (one TCP per WS connection)

dst is validated against a whitelist of Telegram DC IPs; anything else is
rejected (fail closed -- this endpoint must never become an open TCP relay).
"""
import asyncio
import logging
import os
import socket
import ssl
from urllib.parse import urlparse, parse_qs

from websockets.asyncio.server import serve

log = logging.getLogger("tg-ws-relay")

HOSTNAME = os.environ.get("RELAY_HOSTNAME", "185-182-219-117.sslip.io")
PORT = int(os.environ.get("RELAY_PORT", "8443"))
CERT_DIR = os.environ.get("RELAY_CERT_DIR", "/etc/letsencrypt/live")

# Telegram DC IPs as known to the upstream proxy (utils.py DC_DEFAULT_IPS
# + DC_TEST_IPS). The client may legitimately ask for any of these and
# nothing else.
DC_WHITELIST = frozenset({
    "149.154.175.50",    # DC1
    "149.154.167.51",    # DC2
    "149.154.175.100",   # DC3
    "149.154.167.91",    # DC4
    "149.154.171.5",     # DC5
    "91.105.192.100",    # DC203 media
    "149.154.175.10",    # test DC1
    "149.154.167.40",    # test DC2
    "149.154.175.117",   # test DC3
})

TCP_DST_PORT = 443
BUF = 65536


def build_ssl_ctx() -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(
        os.path.join(CERT_DIR, HOSTNAME, "fullchain.pem"),
        os.path.join(CERT_DIR, HOSTNAME, "privkey.pem"),
    )
    return ctx


async def _pump_ws_to_tcp(ws, writer) -> None:
    async for msg in ws:
        if type(msg) is bytes:
            writer.write(msg)
            await writer.drain()


async def _pump_tcp_to_ws(reader, ws) -> None:
    while True:
        data = await reader.read(BUF)
        if not data:
            break
        await ws.send(data)


async def handler(ws) -> None:
    # websockets' asyncio implementation does NOT disable Nagle (only the
    # sync one does, as of 13.1) -- without this, small MTProto frames sent
    # relay->phone wait for coalescing and every roundtrip eats up to one
    # full RTT. The phone->relay direction is already NODELAY (upstream
    # set_sock_opts), so this completes the pair.
    ws_sock = ws.transport.get_extra_info("socket")
    if ws_sock is not None:
        try:
            ws_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass

    u = urlparse(ws.request.path)
    if u.path != "/apiws":
        log.info("reject path=%s", u.path)
        await ws.close(code=1008, reason="bad path")
        return
    q = parse_qs(u.query)
    dst = (q.get("dst") or [""])[0]
    dc = (q.get("dc") or ["?"])[0]
    if dst not in DC_WHITELIST:
        log.warning("reject dst=%r dc=%r", dst, dc)
        await ws.close(code=1008, reason="bad dst")
        return
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(dst, TCP_DST_PORT),
            timeout=10,
        )
    except Exception as exc:
        log.warning("connect dst=%s failed: %s", dst, exc)
        await ws.close(code=1011, reason="upstream failed")
        return

    sock = writer.get_extra_info("socket")
    if sock is not None:
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass

    log.info("relay start dc=%s dst=%s", dc, dst)
    try:
        await asyncio.gather(
            _pump_ws_to_tcp(ws, writer),
            _pump_tcp_to_ws(reader, ws),
            return_exceptions=True,
        )
    finally:
        writer.close()
        log.info("relay end dc=%s dst=%s", dc, dst)


async def main() -> None:
    async with serve(
        handler,
        host="0.0.0.0",
        port=PORT,
        ssl=build_ssl_ctx(),
        subprotocols=["binary"],
        max_size=32 * 1024 * 1024,
    ):
        log.info("tg-ws-relay up on :%s for %s (whitelist: %d IPs)",
                 PORT, HOSTNAME, len(DC_WHITELIST))
        await asyncio.get_running_loop().create_future()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
