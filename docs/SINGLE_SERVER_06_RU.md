# Первый постоянный узел FZOR 0.6 RC1 на Ubuntu 24.04

## Предварительные условия

Новый изолированный пилот на сильном VPS. Содержимое прежней пятёрки, старые ключи, базы, firewall, WireGuard, Asterisk, Caddy, Docker **не изменяются**. Контур по умолчанию только 127.0.0.1:18790, никаких внешних подключений. При 12 vCPU предложено 6 worker-слотов / 4096 МиБ (50% CPU), координатор отдельно 2 vCPU/768 МиБ. На время проверки ещё может работать старый worker; это дополнительные ресурсы. Сначала проверить фактический запас ресурсов, затем остановить старые службы пилота после успешного перехода по согласованию с их владельцами. Не выдавать локальный контур за подключение внешних участников.

1. Через WinSCP загрузить Source ZIP и SHA256SUMS.txt из той же версии в /root. Проверить SHA-256 по внешнему доверенному документу; не считать сумму из того же скачивания доказательством подписи.
2. PuTTY, root:
```bash
cd /root
grep "  FZOR_0.6.0_RC1_Source.zip$" FZOR_0.6.0_RC1_SHA256SUMS.txt | sha256sum -c -
test ! -e FZOR06
mkdir FZOR06
unzip -q FZOR_0.6.0_RC1_Source.zip -d FZOR06
cd FZOR06/fzor
python3 -B verify_release.py
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -v
nproc
free -h
```
Требуются Python 3.12+, python3-cryptography, curl, unzip, systemd cgroup v2, синхронизация времени; если чего-то нет — остановиться и установить только эти пакеты из Ubuntu (не обновлять весь сервер).

## 1. Быстрая реальная мультипроцессная приёмка

Новый временный DynamicUser, отдельный от существующего worker; старый service, node.json, database не изменяются и недоступны этому пользователю. Копируем только проверенные исходники в отдельный каталог. Стенд сам создаёт и удаляет временные данные, на loopback случайный порт. CPU/RAM общий для worker и лабораторного координатора; постоянный worker будет иметь собственные лимиты.

```bash
test ! -e /opt/fzor-06-lab
! getent passwd fzor06-lab
install -d -m 755 /opt/fzor-06-lab
install -m 644 *.py /opt/fzor-06-lab/
systemd-run --unit=fzor06-lab --wait --collect --pipe \
  -p DynamicUser=yes -p User=fzor06-lab \
  -p PrivateTmp=yes -p NoNewPrivileges=yes -p ProtectHome=yes \
  -p IPAddressDeny=any -p IPAddressAllow=localhost \
  -p CPUQuota=600% -p MemoryMax=4096M -p MemorySwapMax=0 \
  -p TasksMax=80 -p KillMode=control-group \
  /usr/bin/python3 -B /opt/fzor-06-lab/parallel_lab.py \
  --slots 6 --memory-mib 4096 --cpu-quota 600
```
Ожидаем JSON `status: pass`, `workers_online: 1`, `authorized_slots: 6`, `peak_in_flight_leases` не меньше 2 и не больше 6, точный результат, заявленные 6000 millicores (или меньшая фактическая квота), 12 подтверждённых фрагментов. Если отказ — НЕ запускать новый постоянный узел и не отключать прежние службы; сохранить вывод. Этот тест специально не обещает максимальную загрузку/ускорение.

## 2. Постоянный чистый первый узел

После PASS из распакованного `/root/FZOR06/fzor`:
```bash
bash first-node.sh --confirm-new-isolated-node 6 4096
```
Скрипт требует отдельные незанятые имена, создаёт три отдельных системных пользователя и 0700 каталоги, новый signing key, приватные локальные удостоверения. Ничего не мигрирует из старого пилота. Только loopback, отдельные systemd cgroups. Проверяет signed health/stats, фактические worker CPU/RAM, точный результат простых до 1 000 000 = 78498; лишь затем включает автозапуск служб. Если сбой, новые службы останавливаются, файлы остаются для анализа; не перезапускать установщик вслепую. Нет внешней репликации/checkpoint anchor в этом простом одноузловом режиме; резервировать данные до изменений.

```bash
systemctl status fzor06-coordinator fzor06-worker --no-pager
runuser -u fzor06-requester -- python3 -B /opt/fzor-06/network_view.py \
  --config /var/lib/fzor06-requester/node.json
```
Проверить версию 0.6.0-rc1, один worker, одну requester-учётку, 6 слотов и CPU/RAM. Администратор может посмотреть детали только локально:
```bash
runuser -u fzor06-coordinator -- python3 -B /opt/fzor-06/coordinator.py \
  --data /var/lib/fzor06-coordinator status
```
Для графической статистики:
```bash
runuser -u fzor06-requester -- python3 -B /opt/fzor-06/network_view.py \
  --config /var/lib/fzor06-requester/node.json --browser
```
Команда выводит секретный URL 127.0.0.1:случайный_порт/токен; открыть через SSH local forwarding того же порта; браузер на сервере не нужен. Не делиться этим URL. Панель управления для обычных участников — docs/MULTICORE_RU.md.

## 3. Остановка, обслуживание, старые серверы

Остановить только новый узел:
```bash
systemctl disable --now fzor06-worker fzor06-coordinator
```
Данные сохранить. Для возобновления `systemctl enable --now fzor06-coordinator fzor06-worker`. Старую сеть не трогать до сверки активных кампаний и резервного копирования её базы, ключей и контрольной точки. На каждом прежнем хосте отключать только **лишь после решения о завершении старого пилота** его licore-pilot-worker; на прежнем координаторе после всех worker и подтверждения отсутствия активных задач — licore-pilot-coordinator. Не останавливать Asterisk, Docker, Caddy, WireGuard, не удалять базы.

Не конвертировать старую установку в новую вслепую. Для сохранения старого кэша требуется отдельный контрольный сценарий миграции. Не открывать 18790 в Интернет; будущие внешние узлы требуют отдельной HTTPS/VPN схемы, регистрации, ограничений частоты, независимой WAN приёмки.
