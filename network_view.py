"""Authenticated aggregate network view. No credentials or identities exposed to browser."""

import argparse, html, http.server, json, secrets, time, urllib.parse, webbrowser
from pathlib import Path
from protocol import CONTRACT, loads, verify
from transport import Client


def fetch(client):
    role = client.config["role"]
    path = {"requester": "/v1/network", "worker": "/v1/worker-network"}[role]
    data = verify(client.public, client.call(path, {"contract": CONTRACT}, timeout=8))
    if data["domain"] != "fzor-network-stats-v1" or abs(time.time() - data["at"]) > 120:
        raise ValueError("stale or invalid network snapshot")
    return data


LABELS = [
    ("requester_credentials", "Зарегистрированные учётные записи"),
    ("requesters_recent", "Заказчики активны за 35 с"),
    ("workers_registered", "Зарегистрированные исполнители"),
    ("workers_online", "Исполнители онлайн"),
    ("workers_busy", "Занятые исполнители"),
    ("workers_capacity_unknown", "Онлайн без данных мощности"),
    ("online_slots_authorized", "Разрешённые онлайн слоты"),
    ("reported_active_slots", "Заявленные настроенные слоты"),
    ("live_leases", "Активные аренды"),
    ("reported_memory_mib", "Заявленный лимит RAM, МиБ"),
    ("workers_memory_reported", "Узлы с данными RAM"),
    ("reported_logical_cpus", "Логические CPU узлов с телеметрией"),
    ("reported_cpu_millicores", "Выделено CPU (экв. логических ядер)"),
    ("ready_fragments", "Фрагменты в очереди"),
    ("leased_fragments", "Фрагменты в аренде"),
    ("verifying_fragments", "Проверяются"),
    ("verified_worker_fragments", "Подтверждённые вычисления"),
    ("verified_fragments_last_60s", "Подтверждено за последние 60 с"),
    ("failed_attempts", "Неудачные попытки"),
    ("cache_hits", "Переиспользованные фрагменты"),
    ("cache_entries", "Уникальные записи кэша"),
]

ENGLISH = (
    "Registered requesters",
    "Requesters active in 35 s",
    "Registered workers",
    "Workers online",
    "Busy workers",
    "Online without capacity data",
    "Slots authorized online",
    "Configured slots reported",
    "Active leases",
    "Reported RAM limit in MiB",
    "Workers reporting RAM",
    "Logical CPUs reporting",
    "CPU limit in vCPU",
    "Queued fragments",
    "Leased fragments",
    "Under verification",
    "Verified work",
    "Verified in 60 s",
    "Failed attempts",
    "Cache hits",
    "Cache entries",
)


def page(data, local_lab=False, lang="en"):
    if lang not in ("en", "ru"):
        raise ValueError("Unsupported language")

    def t(en, ru):
        return ru if lang == "ru" else en

    if data is None:
        body = (
            "<p>"
            + t(
                "No verified snapshot. Check the connection and registration. The number of workers is unknown.",
                "Нет подтверждённых данных. Проверьте подключение и регистрацию. Не означает ноль участников.",
            )
            + "</p>"
        )
    else:
        rows = []
        for (k, ru), en in zip(LABELS, ENGLISH, strict=True):
            if k not in data:
                continue
            value = data[k]
            v = f"{value / 1000:.3f}" if k == "reported_cpu_millicores" else str(value)
            rows.append(
                f"<section><small>{html.escape(t(en, ru))}</small><b>{html.escape(v)}</b></section>"
            )
        if data["reported_logical_cpus"]:
            share = data["reported_cpu_millicores"] / 10 / data["reported_logical_cpus"]
            label = t("CPU share among reporting workers", "Доля CPU среди узлов с телеметрией")
            rows.append(f"<section><small>{label}</small><b>{share:.2f}%</b></section>")
        stamp = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(data["at"]))
        body = (
            "<p>"
            + t("Snapshot ", "Снимок ")
            + html.escape(stamp)
            + "</p><main>"
            + "".join(rows)
            + "</main>"
        )
        for name, key in [
            (
                t(
                    "Verified units in 60 s by operation",
                    "Подтверждённые единицы за 60 с по операциям",
                ),
                "verified_units_last_60s_by_op",
            ),
            (t("My contribution", "Мой вклад"), "own"),
        ]:
            body += (
                f"<p>{name} · " + html.escape(json.dumps(data[key], ensure_ascii=False)) + "</p>"
            )
    header = (
        f'<!doctype html><html lang="{lang}">'
        + '<head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><meta http-equiv="refresh" content="10"><title>FZOR Network</title><style>body{background:#101820;color:#eaf1f7;font:16px system-ui;margin:32px auto;max-width:980px;padding:0 18px}h1{color:#69d6c6}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px}section{border:1px solid #39515b;padding:18px;border-radius:12px}small{display:block;color:#a8bec8}b{font-size:30px;display:block;margin-top:8px}p{line-height:1.6}</style></head><body><h1>FZOR Network</h1><p>Open Reasoning · Individual Memory. Collective Power.</p>'
    )
    if local_lab:
        header += (
            "<p><strong>LOCAL LAB · "
            + t("Only this computer.", "Только этот компьютер.")
            + "</strong></p>"
        )
    footer = t(
        "CPU figures are reported limits. GPU computing is off in this pilot. One person may use several worker keys. Updates every 10 s.",
        "CPU показывает заявленный лимит. Вычисления на GPU выключены. У одного человека бывает несколько ключей. Обновление каждые 10 с.",
    )
    return (header + body + "<p>" + footer + "</p></body></html>").encode("utf-8")


def serve(client, open_browser=True, local_lab=False, lang="en"):
    token = secrets.token_urlsafe(24)
    last = [0, None]

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if (
                self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}"
                or self.path != "/" + token
            ):
                self.send_error(404)
                return
            if time.monotonic() - last[0] > 8 or last[0] == 0:
                try:
                    last[1] = fetch(client)
                except Exception:
                    last[1] = None
                last[0] = time.monotonic()
            raw = page(last[1], local_lab=local_lab, lang=lang)
            self.send_response(200)
            for k, v in [
                ("Content-Type", "text/html; charset=utf-8"),
                ("Content-Length", str(len(raw))),
                ("Cache-Control", "no-store"),
                ("Referrer-Policy", "no-referrer"),
                ("X-Frame-Options", "DENY"),
                (
                    "Content-Security-Policy",
                    "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'",
                ),
            ]:
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

    with http.server.HTTPServer(("127.0.0.1", 0), Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}/{token}"
        print(url, flush=True)
        if open_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--config", required=True)
    p.add_argument("--browser", action="store_true")
    p.add_argument("--lang", choices=("en", "ru"), default="en")
    a = p.parse_args()
    c = Client(loads(Path(a.config).read_bytes()))
    if a.browser:
        serve(c, lang=a.lang)
    else:
        print(json.dumps(fetch(c), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
