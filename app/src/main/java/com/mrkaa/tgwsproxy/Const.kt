package com.mrkaa.tgwsproxy

object Const {
    /** Loopback only — Telegram on this same device connects here; never exposed to the network. */
    const val HOST = "127.0.0.1"
    const val PORT = 1443

    const val PREFS = "tgwsproxy"
    const val KEY_SECRET = "secret"
    /** Optional Cloudflare Worker fallback domains, raw user string (comma/space separated). */
    const val KEY_CF_WORKER_DOMAINS = "cf_worker_domains"
    /** Persisted "user wants the proxy running" intent — drives reboot/death auto-restart. */
    const val KEY_AUTOSTART = "auto_start"

    const val NOTIF_CHANNEL = "proxy"
    const val NOTIF_ID = 1

    /** How often the in-app heartbeat and the service monitor re-probe the proxy. */
    const val HEARTBEAT_MS = 2000L
    /** Socket-connect timeout for a single liveness probe (loopback → very short). */
    const val HEALTH_TIMEOUT_MS = 700
    /** How long to wait for the upstream loop to unwind on Stop before a hard teardown. */
    const val STOP_GRACE_MS = 4000L

    /** MTProto "secure mode" marker the connect link expects in front of the raw hex secret. */
    const val LINK_SECRET_PREFIX = "dd"

    /** Built-in WS-relay fallback domains — always offered to upstream, so the WS
     *  fallback works out of the box. User-entered domains are tried before them.
     *
     *  First entry is our own relay on contour (WSS->TCP pipe to Telegram DCs,
     *  LE cert, dash-form sslip.io hostname — the dotted form fails cert matching
     *  on OpenSSL 1.1.1, see server/tg-ws-relay/README.md). It survives mobile
     *  ISPs where every *.workers.dev SNI is cut. The CF worker stays as the
     *  last resort — on some WiFi networks it still works. */
    val DEFAULT_CF_WORKER_DOMAINS = listOf(
        "185-182-219-117.sslip.io",
        "proud-bird-bd42.pnlarkin.workers.dev"
    )

    fun tgLink(secret: String): String =
        "tg://proxy?server=$HOST&port=$PORT&secret=$LINK_SECRET_PREFIX$secret"
}
