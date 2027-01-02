"""Read the installed FZOR 0.6/0.7 status. No installation, service changes or job creation."""

import argparse
import json
import os
import subprocess
import sys
import time

OPS = ("prime-count-v1", "variance-int-v1", "monte-carlo-pi-v1")
COUNTERS = (
    "workers_registered",
    "workers_online",
    "workers_busy",
    "workers_capacity_unknown",
    "online_slots_authorized",
    "reported_active_slots",
    "reported_cpu_millicores",
    "reported_memory_mib",
    "workers_memory_reported",
    "live_leases",
    "ready_fragments",
    "verified_worker_fragments",
    "verified_fragments_last_60s",
    "failed_attempts",
    "cache_hits",
)
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8"}


def run(*cmd):
    result = subprocess.run(
        cmd,
        check=True,
        capture_output=True,
        timeout=14,
        env=ENV,
        cwd="/",
        text=True,
        stdin=subprocess.DEVNULL,
    )
    return result.stdout.strip()


def unit(name):
    try:
        values = dict(
            line.split("=", 1)
            for line in run(
                "systemctl", "show", name, "-p", "LoadState", "-p", "ActiveState"
            ).splitlines()
        )
        if values.get("LoadState") == "not-found":
            return "absent"
        if values.get("LoadState") == "loaded" and values.get("ActiveState") in (
            "active",
            "inactive",
            "failed",
            "activating",
            "deactivating",
            "reloading",
        ):
            return values["ActiveState"]
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return "unknown"


def listener(port, expected):
    try:
        listing = run("ss", "-H", "-ltn", "sport = :" + str(port)).splitlines()
        if not listing:
            return "closed"
        if len(listing) == 1 and listing[0].split()[3] == expected + ":" + str(port):
            return "expected"
        return "review"
    except (OSError, IndexError, subprocess.SubprocessError):
        return "unknown"


def health():
    status = {name: unit(name) for name in ("fzor06-coordinator", "fzor06-worker", "fzor-gate07")}
    status["core_socket"] = listener(18790, "127.0.0.1")
    status["gate_socket"] = listener(18793, "10.77.70.1")
    try:
        status["vpn_peers"] = len(run("wg", "show", "wg-fzor", "peers").splitlines())
    except (OSError, subprocess.SubprocessError):
        status["vpn_peers"] = "unknown"
    return status


def classify(status):
    if (
        status["fzor06-coordinator"] != "active"
        or status["fzor06-worker"] != "active"
        or status["core_socket"] != "expected"
    ):
        return "REVIEW_CORE"
    pairs = (status["fzor-gate07"], status["gate_socket"], status["vpn_peers"])
    if pairs == ("active", "expected", 1):
        return "CHECK_REMOTE_CONTRIBUTION"
    if pairs == ("inactive", "closed", 0):
        return "CHECK_STAGE"
    if pairs[0] == "absent" and pairs[1] == "closed" and pairs[2] in ("unknown", 0):
        return "CORE_ONLY"
    return "REVIEW_GATEWAY"


def read_signed():
    # The installed client checks the coordinator signature with the existing requester pin.
    cmd = [
        "/usr/bin/python3",
        "-E",
        "-s",
        "-B",
        "/opt/fzor-06/network_view.py",
        "--config",
        "/var/lib/fzor06-requester/node.json",
    ]
    if os.geteuid() == 0:
        cmd = ["runuser", "-u", "fzor06-requester", "--", *cmd]
    return json.loads(run(*cmd))


def count(value):
    if type(value) is not int or not 0 <= value <= 2**63 - 1:
        raise ValueError("bad counter")
    return value


def project(data, now):
    if type(data) is not dict or data.get("domain") != "fzor-network-stats-v1":
        raise ValueError("wrong snapshot")
    if not -5 <= now - count(data["at"]) < 60:
        raise ValueError("stale snapshot")
    out = {k: count(data[k]) for k in COUNTERS}
    work = data["verified_units_last_60s_by_op"]
    if not isinstance(work, dict) or not set(work).issubset(OPS):
        raise ValueError("unknown work")
    out.update(at=data["at"], verified_units_last_60s_by_op={k: count(v) for k, v in work.items()})
    if not (
        out["workers_busy"] <= out["workers_online"] <= out["workers_registered"]
        and out["workers_capacity_unknown"] <= out["workers_online"]
        and out["workers_memory_reported"] <= out["workers_online"]
        and out["reported_active_slots"] <= out["online_slots_authorized"]
        and out["workers_busy"] <= out["live_leases"] <= out["online_slots_authorized"]
        and out["verified_fragments_last_60s"] <= out["verified_worker_fragments"]
    ):
        raise ValueError("inconsistent snapshot")
    return out


def describe(s, lang="en"):
    if lang == "en":
        stamp = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(s["at"]))
        print(f"FZOR   {stamp}")
        print(
            f"Workers online {s['workers_online']} / {s['workers_registered']}   busy {s['workers_busy']}   unknown CPU {s['workers_capacity_unknown']}"
        )
        if s["workers_online"] > s["workers_capacity_unknown"]:
            print(f"Reported CPU limit {s['reported_cpu_millicores'] / 1000:g} vCPU")
        else:
            print("No current CPU data")
        if s["workers_memory_reported"]:
            print(
                f"Reported slots {s['reported_active_slots']}   RAM {s['reported_memory_mib']} MiB from {s['workers_memory_reported']} workers"
            )
        else:
            print("No current memory or configured slot data")
        print(
            f"Slots authorized online {s['online_slots_authorized']}   leases {s['live_leases']}   queued {s['ready_fragments']}"
        )
        print(
            f"Verified {s['verified_worker_fragments']}   last 60 s {s['verified_fragments_last_60s']}   cache hits {s['cache_hits']}   failed attempts {s['failed_attempts']}"
        )
        for op, n in s["verified_units_last_60s_by_op"].items():
            print(f"  {op}   {n} units in 60 s")
        print(
            "Counts refer to worker keys. Reported limits describe settings. Throughput depends on the task."
        )
        return
    stamp = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(s["at"]))
    print(f"FZOR   {stamp}")
    print(
        f"Исполнителей онлайн {s['workers_online']} из {s['workers_registered']}   "
        f"заняты {s['workers_busy']}   без данных о CPU {s['workers_capacity_unknown']}"
    )
    if s["workers_online"] > s["workers_capacity_unknown"]:
        print(f"Заявленный лимит CPU {s['reported_cpu_millicores'] / 1000:g} логических ядер")
    else:
        print("Нет актуальных данных о CPU")
    if s["workers_memory_reported"]:
        print(
            f"Заявлено {s['reported_active_slots']} слотов, память {s['reported_memory_mib']} МиБ "
            f"по {s['workers_memory_reported']} исполнителям"
        )
    else:
        print("Нет актуальных данных о памяти и настроенных слотах")
    print(
        f"Разрешено слотов онлайн {s['online_slots_authorized']}   "
        f"аренд {s['live_leases']}   в очереди {s['ready_fragments']}"
    )
    print(
        f"Подтверждено всего {s['verified_worker_fragments']}   "
        f"за минуту {s['verified_fragments_last_60s']}   "
        f"из кэша {s['cache_hits']}   неудачных попыток {s['failed_attempts']}"
    )
    for op, n in s["verified_units_last_60s_by_op"].items():
        print(f"  {op}   {n} единиц за минуту")
    print(
        "Считаются учётные записи исполнителей. Лимиты отражают настройки. Скорость зависит от задачи."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--public", action="store_true", help="Only allowlisted aggregate JSON on stdout"
    )
    parser.add_argument("--lang", choices=("en", "ru"), default="en")
    args = parser.parse_args()
    verdict = None
    if not args.public:
        status = health()
        verdict = classify(status)
        for key, value in status.items():
            print(f"{key:<22} {value}")
        print(
            f"Проверка служб        {verdict}"
            if args.lang == "ru"
            else f"Service check          {verdict}"
        )
    try:
        snapshot = project(read_signed(), int(time.time()))
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        sys.exit(
            "Нет подтверждённой свежей сводки. Число участников неизвестно."
            if args.lang == "ru"
            else "No fresh signed snapshot. Worker count unknown."
        )
    if args.public:
        print(json.dumps(snapshot, sort_keys=True))
    else:
        describe(snapshot, args.lang)
        if verdict.startswith("REVIEW"):
            sys.exit(2)


if __name__ == "__main__":
    main()
