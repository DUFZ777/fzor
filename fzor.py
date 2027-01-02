#!/usr/bin/python3 -I
"""FZOR terminal console. Read signed snapshots using the installed client's transport."""

import argparse
import base64
import hashlib
import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

VERSION = "0.8.0-preview.3"
HERE = Path(__file__).resolve().parent
HOST = Path("/opt/fzor-06")
REQUESTER = Path("/var/lib/fzor06-requester/node.json")
LOCAL = "fzor06-worker.service"
ACTIONS = {"start": "start", "pause": "stop", "restart": "restart"}
OPS = ("prime-count-v1", "variance-int-v1", "monte-carlo-pi-v1")
COMMON = (
    "workers_online",
    "workers_busy",
    "ready_fragments",
    "live_leases",
    "verified_worker_fragments",
    "verified_fragments_last_60s",
    "failed_attempts",
)
CORE = (
    "workers_registered",
    "workers_capacity_unknown",
    "online_slots_authorized",
    "reported_active_slots",
    "reported_cpu_millicores",
    "reported_memory_mib",
    "workers_memory_reported",
    "cache_hits",
    "leased_fragments",
    "verifying_fragments",
)
BACKENDS = ("python", "cpu", "gpu", "accelerator")


def ensure(condition):
    if not condition:
        raise ValueError("invalid or expired response")


def count(n):
    ensure(type(n) is int and 0 <= n < 2**63)
    return n


def project(data, pin, now, trial=False):
    """The terminal and JSON use the same allowlist. Never print raw server strings."""
    key = base64.b64decode(pin, altchars=b"-_", validate=True)
    ensure(len(key) == 32)
    ensure(-5 <= now - count(data["at"]) < 30)
    fields = ("sessions", "session_limit", "total_fragments", "expires") if trial else CORE
    out = {k: count(data[k]) for k in COMMON + fields}
    out.update(
        at=data["at"], network=hashlib.sha256(key).hexdigest(), scope="trial" if trial else "core"
    )
    units = data["verified_units_last_60s_by_op"]
    ensure(type(units) is dict and units.keys() <= set(OPS))
    out["units_60s"] = {op: count(v) for op, v in units.items()}
    busy, online = out["workers_busy"], out["workers_online"]
    ensure(busy <= online and busy <= out["live_leases"])
    ensure(out["verified_fragments_last_60s"] <= out["verified_worker_fragments"])
    if trial:
        ensure(data["scope"] == "disposable-trial" and now < out["expires"])
        ensure(online <= out["sessions"] <= out["session_limit"])
        ensure(out["verified_worker_fragments"] <= out["total_fragments"])
        out["declared"] = {k: count(data["session_backends_declared"][k]) for k in BACKENDS}
        ensure(sum(out["declared"].values()) == out["sessions"])
    else:
        ensure(data["domain"] == "fzor-network-stats-v1")
        ensure(out["workers_capacity_unknown"] <= online <= out["workers_registered"])
        ensure(out["workers_memory_reported"] <= online)
        ensure(
            max(out["reported_active_slots"], out["live_leases"]) <= out["online_slots_authorized"]
        )
    return out


def pick(lang, en, ru):
    return ru if lang == "ru" else en


def render(s, lang="en"):
    """Localize the view only. Both languages use the same verified snapshot."""

    def t(en, ru):
        return pick(lang, en, ru)

    trial = s["scope"] == "trial"
    mode = (
        t("Trial 0.8", "Пробный раунд 0.8") if trial else t("Network 0.6 / 0.7", "Сеть 0.6 / 0.7")
    )
    ts = time.strftime(t("%Y-%m-%d", "%d.%m.%Y") + " %H:%M:%S UTC", time.gmtime(s["at"]))
    online, busy = s["workers_online"], s["workers_busy"]
    lines = [
        f"FZOR    Open Reasoning     {mode}     {s['network'][:16]}",
        t(
            "Coordinator   ONLINE     Signature verified",
            "Координатор   НА СВЯЗИ   Подпись проверена",
        )
        + f"     {ts}",
        "",
        t(
            f"Workers       {online} online   {busy} busy   {online - busy} without a lease",
            f"Исполнители   {online} онлайн   {busy} заняты   {online - busy} без активной аренды",
        ),
    ]
    total = s["verified_worker_fragments"]
    if trial:
        d = s["declared"]
        remaining = s["expires"] - s["at"]
        lines += [
            t(
                f"Sessions      {s['sessions']} / {s['session_limit']}   {remaining} s left at snapshot time",
                f"Сеансы        {s['sessions']} из {s['session_limit']}   до конца раунда {remaining} с на момент снимка",
            ),
            t("Declared      ", "Заявлено      ")
            + f"Python {d['python']}   OpenCL CPU {d['cpu']}   GPU {d['gpu']}   "
            + t("other accelerators", "другие ускорители")
            + f" {d['accelerator']}",
            t(
                f"Verified      {total} / {s['total_fragments']} fragments",
                f"Проверено     {total} из {s['total_fragments']} фрагментов",
            ),
        ]
    else:
        cpus = online - s["workers_capacity_unknown"]
        mem = s["workers_memory_reported"]
        unknown = t("unknown", "нет данных")
        cpu = f"{s['reported_cpu_millicores'] / 1000:g} vCPU" if cpus else unknown
        ram = (str(s["reported_memory_mib"]) + t(" MiB", " МиБ")) if mem else unknown
        slots = s["reported_active_slots"] if mem else t("n/a", "н/д")
        authorized = s["online_slots_authorized"]
        reg = s["workers_registered"]
        hits = s["cache_hits"]
        lines += [
            t(
                f"Registered    {reg}   Slots reported / authorized online   {slots} / {authorized}",
                f"Регистрация   {reg}   Слоты заявлено / разрешено онлайн   {slots} / {authorized}",
            ),
            t(
                f"Limits        CPU {cpu} (reports {cpus})   RAM {ram} (reports {mem})",
                f"Лимиты        CPU {cpu} ({cpus} узл.)   RAM {ram} ({mem} узл.)",
            ),
            t(
                f"Verified      {total} fragments   Cache hits {hits}",
                f"Проверено     {total} фрагментов   Попаданий в кэш {hits}",
            ),
        ]
    ready, leased = s["ready_fragments"], s["live_leases"]
    recent, failed = s["verified_fragments_last_60s"], s["failed_attempts"]
    lines += [
        t(
            f"Work          {ready} queued   {leased} active leases",
            f"Задания       {ready} в очереди   {leased} активных аренд",
        ),
        t(
            f"Last 60 s     {recent} verified   Failed attempts (all time) {failed}",
            f"За минуту     {recent} подтверждено   Неудачных попыток за всё время {failed}",
        ),
    ]
    for op in OPS:
        if op in s["units_60s"]:
            lines.append(
                f"              {op}   {s['units_60s'][op]}" + t(" units in 60 s", " ед. за минуту")
            )
    lines += [
        "",
        t(
            "Online counts worker keys active in the last 35 s. A PC may have several keys.",
            "Онлайн = ключи исполнителей с активностью за 35 с. У ПК бывает несколько ключей.",
        ),
        t(
            "The coordinator does not add an extra worker.",
            "Координатор отдельно к числу исполнителей не прибавляется.",
        ),
    ]
    return "\n".join(lines)


def probe(client):
    """One explicitly requested, small campaign. Verify the signed manifest and local result."""
    import protocol as w

    ensure(client.config["role"] == "requester")
    op = OPS[0]
    params = dict(limit=10001 + secrets.randbelow(40000), chunk=50000)
    (part,) = w.split(op, params)
    address = w.address(op, part)
    partial = w.compute(op, part)
    result = w.reduce(op, [partial])
    created = client.call(
        "/v1/create",
        dict(op=op, params=params, public_confirmed=True, request_id=secrets.token_hex(16)),
        timeout=8,
    )
    cid = created["id"]
    deadline = time.monotonic() + 55
    while time.monotonic() < deadline:
        (job,) = client.call("/v1/status", {"id": cid}, timeout=8)["campaigns"]
        if job["state"] == "done":
            m = w.verify(client.public, job["manifest"])
            ensure(m["domain"] == w.CONTRACT and m["campaign"] == cid and m["owner"] == client.id)
            ensure(m["op"] == op and w.canonical(m["params"]) == w.canonical(params))
            ensure(w.canonical(m["result"]) == w.canonical(result))
            (fragment,) = m["shards"]
            ensure(fragment["address"] == address and fragment["result_hash"] == w.sha(partial))
            ensure(fragment["source"] in ("exact", "cache-exact"))
            return fragment["source"], params["limit"], result["prime_count"]
        ensure(job["state"] == "active")
        time.sleep(1)
    raise TimeoutError("no verified result")


def unit(name):
    result = subprocess.run(
        ["/usr/bin/systemctl", "is-active", name],
        check=False,
        capture_output=True,
        timeout=5,
        text=True,
    )
    state = result.stdout.strip()
    return state if state in ("active", "inactive", "failed", "activating", "deactivating") else "?"


def change(action, lang="en"):
    # Only the standard local system worker. Never pass a user-supplied unit to systemctl.
    if unit("fzor06-coordinator.service") != "active":
        sys.exit(
            pick(
                lang,
                "Coordinator unavailable. Action cancelled.",
                "Координатор недоступен. Команда отменена.",
            )
        )
    if action != "start":
        raw = subprocess.check_output(
            ["/usr/bin/python3", "-I", "-B", str(Path(__file__).resolve()), "status", "--json"],
            timeout=22,
        )
        snap = json.loads(raw)
        if any(snap[k] for k in ("leased_fragments", "verifying_fragments", "ready_fragments")):
            sys.exit(
                pick(
                    lang,
                    "Work is pending. Wait for it to finish and try again.",
                    "В сети есть работа. Дождитесь завершения и повторите команду.",
                )
            )
    subprocess.run(["/usr/bin/systemctl", ACTIONS[action], LOCAL], check=True, timeout=40)
    expected = "inactive" if action == "pause" else "active"
    if unit(LOCAL) != expected:
        sys.exit(
            pick(
                lang,
                "Check the local worker service.",
                "Состояние локальной службы требует проверки.",
            )
        )
    print(
        pick(
            lang,
            f"{LOCAL}   {expected}. Presence updates within 35 s. Run fzor to check.",
            f"{LOCAL}   {expected}. Присутствие в сети обновляется в течение 35 с. Проверьте fzor.",
        )
    )


def host_user():
    import pwd

    user = pwd.getpwnam("fzor06-requester")
    ensure(user.pw_uid != 0 and user.pw_gid != 0)
    os.chdir("/")
    os.setgroups([])
    os.setgid(user.pw_gid)
    os.setuid(user.pw_uid)
    os.environ.clear()
    os.environ.update(PATH="/usr/sbin:/usr/bin:/sbin:/bin", HOME=user.pw_dir, LC_ALL="C.UTF-8")


def participant(args):
    # Prefer the paired app's transport. In particular 0.7 requires its client certificate.
    if os.name == "nt":
        base = Path(os.environ["LOCALAPPDATA"]) / "FZOR-Gate07"
        python = base / "venv/Scripts/python.exe"
        app = HERE if (HERE / "network_view.py").is_file() else HERE / "app"
    else:
        base = Path.home() / "fzor-participant"
        python = base / "venv/bin/python"
        app = base / "network/app"
    if args.app:
        app = args.app.resolve()
    elif args.config and not (app / "network_view.py").is_file():
        app = HERE
    config = (args.config or base / "device/node.json").resolve()
    if not config.is_file() or not (app / "network_view.py").is_file():
        sys.exit(
            pick(
                args.lang,
                "Missing FZOR profile. Provide --config and --app or a trial URL and pin.",
                "Нет профиля FZOR. Укажите --config и --app или адрес и ключ раунда.",
            )
        )
    if (
        not args.config
        and python.is_file()
        and Path(sys.executable).absolute() != python.absolute()
    ):
        cmd = [str(python), "-I", "-B", str(Path(__file__).resolve()), *sys.argv[1:]]
        # Pass an explicit profile on re-entry, including on Windows venv launchers.
        sys.exit(subprocess.call([*cmd, "--config", str(config)]))
    return app, config


def language():
    # Resolve before --help independently of the OS language.
    pre = argparse.ArgumentParser(prog="fzor", add_help=False, allow_abbrev=False)
    pre.add_argument("--lang", choices=("en", "ru"), default="en")
    return pre.parse_known_args()[0].lang


def main(lang=None):
    sys.dont_write_bytecode = True
    if os.name == "nt" and not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    lang = lang or language()

    def t(en, ru):
        return pick(lang, en, ru)

    parser = argparse.ArgumentParser(
        description=t(__doc__, "Консоль FZOR для просмотра подписанных сводок сети."),
        prog="fzor",
        allow_abbrev=False,
    )
    parser.add_argument(
        "--lang",
        choices=("en", "ru"),
        default="en",
        help=t("display language (default: en)", "язык вывода (по умолчанию en)"),
    )
    parser.add_argument(
        "command", nargs="?", choices=("watch", "status", "check", "panel", *ACTIONS)
    )
    parser.add_argument("--version", action="version", version=VERSION)
    parser.add_argument(
        "--json",
        action="store_true",
        help=t("one allowlisted snapshot", "один снимок с разрешёнными полями"),
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help=t(
            "confirm a worker action or one small check",
            "подтвердить действие с исполнителем или одну проверку",
        ),
    )
    parser.add_argument(
        "--config", type=Path, help=t("existing node.json", "существующий node.json")
    )
    parser.add_argument(
        "--app",
        type=Path,
        help=t("trusted installed app directory", "каталог установленного приложения"),
    )
    parser.add_argument("--url", help=t("temporary trial URL", "адрес временного раунда"))
    parser.add_argument(
        "--pin", help=t("trusted trial public key", "доверенный публичный ключ раунда")
    )
    args = parser.parse_args()
    command = args.command or ("watch" if sys.stdout.isatty() and not args.json else "status")
    if args.json and command != "status":
        parser.error(t("--json requires status", "--json работает с командой status"))
    root = os.name == "posix" and os.geteuid() == 0
    if root and (args.app or args.config or args.pin or args.url or command == "panel"):
        parser.error(
            pick(
                lang,
                "Run participant profiles and trials as an unprivileged user.",
                "Профиль участника и раунд запускаются от обычного пользователя.",
            )
        )
    if (command in ACTIONS or command == "check") and (not args.yes or not root):
        parser.error(
            pick(
                lang,
                "Use sudo on the first node and confirm the action with --yes.",
                "Только на первом узле через sudo. Подтвердите действие флагом --yes.",
            )
        )
    if root:
        if not (HOST / "network_view.py").is_file() or not REQUESTER.is_file():
            sys.exit(
                pick(
                    lang,
                    "FZOR 0.6 node not found. Check the existing installation before running setup again.",
                    "Не найден установленный узел FZOR 0.6. Не запускайте повторную установку.",
                )
            )
        if command in ACTIONS:
            return change(command, lang)
        host_user()
        app, config = HOST, REQUESTER
    elif args.url is not None or args.pin is not None:
        if not (args.url and args.pin) or args.config or command == "panel":
            parser.error(
                pick(
                    lang,
                    "A trial requires --url and --pin and cannot use a profile or the panel.",
                    "Для раунда нужны только --url и --pin.",
                )
            )
        sys.path.insert(0, str(args.app.resolve() if args.app else HERE))
        from volunteer import Remote

        remote = Remote(args.url, args.pin)

        def read():
            return project(remote.call("stats", {}), remote.pin, int(time.time()), trial=True)
    else:
        app, config = participant(args)
    if not args.url:
        sys.path.insert(0, str(app))
        from network_view import fetch
        from protocol import loads
        from transport import Client

        client = Client(loads(config.read_bytes()))
        if command == "panel":
            from control_panel import Manager, serve

            if config.name != "node.json":
                sys.exit(
                    pick(
                        lang,
                        "Select the installed node.json to use local controls.",
                        "Для локального управления укажите установленный node.json.",
                    )
                )
            return serve(Manager(config, config.parent), port=0)

        def read():
            return project(fetch(client), client.public, int(time.time()))

    if command == "check":
        snap = read()
        if not snap["workers_online"] or any(
            snap[k] for k in ("leased_fragments", "verifying_fragments", "ready_fragments")
        ):
            sys.exit(
                pick(
                    lang,
                    "The check requires an idle network with an online worker.",
                    "Для проверки нужна свободная сеть с исполнителем онлайн.",
                )
            )
        src, limit, value = probe(client)
        print(
            pick(
                lang,
                f"Signature and local result verified. Primes up to {limit} = {value}.",
                f"Проверено по подписи и локально. Простых до {limit} = {value}.",
            )
        )
        if src != "exact":
            sys.exit(
                pick(
                    lang,
                    "Cache hit. No fresh computation verified. Run fzor check --yes again.",
                    "Ответ из кэша. Новое вычисление не проверено. Повторите fzor check --yes.",
                )
            )
        print(
            pick(
                lang,
                "Fresh result from a worker. No cache hit.",
                "Получен новый результат исполнителя, без кэша.",
            )
        )
        return
    while True:
        try:
            s = read()
            body = json.dumps(s, sort_keys=True) if args.json else render(s, lang)
            success = True
        except Exception as exc:
            body = (
                pick(
                    lang,
                    "FZOR   NO FRESH SIGNED SNAPSHOT   ",
                    "FZOR   НЕТ СВЕЖЕЙ ПОДПИСАННОЙ СВОДКИ   ",
                )
                + type(exc).__name__
                + pick(
                    lang,
                    "\nWorker count unknown. Check the clock, connection and profile.",
                    "\nЧисло узлов неизвестно. Проверьте часы, соединение и профиль.",
                )
            )
            success = False
        if command == "watch" and sys.stdout.isatty() and os.name == "posix":
            print("\033[2J\033[H", end="")
        print(body, file=sys.stdout if success or not args.json else sys.stderr, flush=True)
        if root and not args.json:
            try:
                worker, gateway = unit(LOCAL), unit("fzor-gate07.service")
                print(
                    t(
                        f"Local units   Worker {worker}   Gateway 0.7 {gateway}",
                        f"Локальные службы   worker {worker}   шлюз 0.7 {gateway}",
                    )
                )
                if gateway == "inactive":
                    print(
                        t(
                            "Gateway 0.7 is stopped. External access through this service is off.",
                            "Шлюз 0.7 остановлен. Внешний доступ через эту службу выключен.",
                        )
                    )
            except (OSError, subprocess.SubprocessError):
                print(pick(lang, "systemd status unavailable.", "Нет данных systemd."))
            print(
                pick(
                    lang,
                    "Controls      fzor start | pause | restart | check   with --yes",
                    "Управление   fzor start | pause | restart | check   с флагом --yes",
                )
            )
        if not root and not args.json and not args.url:
            print(
                pick(
                    lang,
                    "Local worker controls   fzor panel   (separate personal worker)",
                    "Личная панель ресурсов   fzor panel   (отдельный локальный исполнитель)",
                )
            )
        if command != "watch":
            return 0 if success else 1
        print(
            pick(
                lang,
                "Refresh in 5 s. Press Ctrl+C to exit. Computing will continue.",
                "Обновление через 5 с. Выход Ctrl+C. Вычисления продолжатся.",
            ),
            flush=True,
        )
        time.sleep(5)


if __name__ == "__main__":
    os.environ["LANGUAGE"] = "en"
    lang = language()
    os.environ["LANGUAGE"] = lang
    try:
        sys.exit(main(lang))
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception as exc:
        sys.exit(
            "FZOR: "
            + type(exc).__name__
            + pick(
                lang,
                ". Check installation, network, profile and clock. A check may have left work queued.",
                ". Проверьте установку, сеть, профиль и время. При проверке задача могла остаться в очереди.",
            )
        )
