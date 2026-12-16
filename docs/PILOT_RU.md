# FZOR 0.5.0-rc1 — инструкция закрытого пилота на пяти Ubuntu 24.04

> Для версии 0.6 RC1: см. [MULTICORE_RU.md](MULTICORE_RU.md) и [SINGLE_SERVER_06_RU.md](SINGLE_SERVER_06_RU.md). Ниже — исторические инструкции 0.5 и прежнего режима; имена архивов заменить на фактическую версию, не смешивать стенды.

## 0. Статус
Для работающего RC3 или RC4 Final используйте `UPGRADE_05_RU.md`, а не повторную установку. Имена системных служб и каталогов сохранены.
Новая установка в `/opt/licore-rs-pilot`; другие проекты, Caddy, Docker, базы и домены не изменяются. В реальной среде необходим отдельный приватный IPv4-канал между S1–S5 (например, уже настроенный WireGuard). Не используйте публичные IP, проброс порта 8790, открытые регистрации. Если приватной сети нет, сначала организуйте её и проверьте маршрутизацию. Не открывайте порт на общем публичном интерфейсе. Доступ к существующим серверам в этой сессии не использовался, системные службы там не запускались.

S1: координатор + собственный requester + собственный worker. S2–S5: собственный requester и worker. Каждый личный контур имеет отдельную БД и ключи. Ключи OpenAI/xAI/Gemini не нужны для пилота; платные вызовы выключены нулевым бюджетом. Не вводить их до завершения математического теста.

## 1. Установить код на всех пяти серверах
Загрузить ZIP через WinSCP в `/root`; в PuTTY выполнить на каждом сервере (понадобятся права root, apt и доступ к репозиторию Ubuntu):

```bash
cd /root
unzip -n FZOR_0.5.0_RC1_doc2_Source.zip -d FZOR_0.5.0_RC1
cd /root/FZOR_0.5.0_RC1/fzor
sha256sum -c SHA256SUMS
bash install.sh
```

Установщик проверяет Ubuntu 24.04, SHA256, устанавливает только зависимости из Ubuntu, запускает тесты, создаёт три отдельных системных пользователя и каталог кода. Сервисы НЕ запускает. Отсутствие pip-lock — сознательное решение: отказ от FastAPI/Starlette, httpx, numpy и PyPI на критическом пути. Версии пакетов фиксируются после установки в `/etc/licore-pilot/installed-packages.txt`. Это не побитово воспроизводимый lock; сверить security updates/пакеты перед запуском. Если `/opt/licore-rs-pilot` уже существует, установка остановится; не удалять состояние ради повторной установки.

До настройки:

```bash
ip -4 addr show
timedatectl show -p NTPSynchronized
ss -ltnH
python3 /opt/licore-rs-pilot/probe.py --percent 10
```

Сохранить вывод по каждому S1–S5. Проверьте свободную RAM, CPUQuota хостера и действующие нагрузки. Не тестировать на критическом сервере в период высокой нагрузки. GPU только обнаруживается, не используется. По умолчанию CPU ограничен до 10% доступной в момент установки мощности, максимум один логический CPU; низкий приоритет, RAM 256 МБ. Это жёсткий потолок CPU в systemd, а не гарантия невидимого энергопотребления. Адаптация к батарее/температуре и GPU отложена.

## 2. Настроить S1 (координатор)
На S1 ввести фактический приватный IPv4 интерфейса сети. Скрипт проверяет, что IP назначен и является RFC1918 или loopback, порт свободен, не перезаписывает существующие ключи.

```bash
read -rp 'Private IPv4 of S1: ' S1_IP
read -rp 'Private IPv4 of S2: ' S2_IP
read -rp 'Private IPv4 of S3: ' S3_IP
read -rp 'Private IPv4 of S4: ' S4_IP
read -rp 'Private IPv4 of S5: ' S5_IP
bash /opt/licore-rs-pilot/configure-coordinator.sh "$S1_IP" 8790 "$S2_IP" "$S3_IP" "$S4_IP" "$S5_IP"
```

Для нового двухмашинного стенда достаточно передать только IP координатора и IP одного доверенного Windows ПК (всего 2 адреса); скрипт допускает 1–5 адресов. Не добавляйте неиспользуемые IP. Действующий сервер с RC3 не перенастраивать.

Получатся `/etc/licore-pilot/ca.crt` и `/etc/licore-pilot/coordinator-public.json` — только публичные файлы. Сохраните отпечатки SHA256 и сверяйте по доверенному каналу. Не переносить `/etc/licore-pilot/ca-private`, `tls.key`, `signing.key` или БД.

Настройте существующий firewall так, чтобы TCP 8790 был доступен **только** пяти вашим машинам по приватному интерфейсу. Установщик намеренно не редактирует firewall. Сохраните начальный `/etc/licore-pilot/checkpoint.json` на S2 отдельно от резервной копии S1. Список `peers.txt` и параметры `--peers` ограничивают TCP-клиентов до TLS в приложении, но не заменяют firewall. После проверки существующего firewall, его сохранения и проверки маршрутов оператор явно подтверждает готовность (это отметка оператора, не автоматическая проверка правил):

```bash
install -m 644 /dev/null /etc/licore-pilot/firewall-reviewed
systemctl enable --now licore-pilot-coordinator
systemctl status licore-pilot-coordinator --no-pager
curl --cacert /etc/licore-pilot/ca.crt "https://$S1_IP:8790/health"
```

## 3. Подготовить requester и worker на каждом S1–S5
На каждый сервер передать только публичные CA и coordinator-public.json в `/root/` (на S1 можно использовать оригиналы из `/etc/licore-pilot/`). Сверить оба SHA256 с S1 по отдельному доверенному каналу; скрипт попросит ввести оба ожидаемых хеша. Не брать ожидаемый хеш из той же полученной копии. На каждом сервере указать его уникальный ID: S1, S2, S3, S4, S5; адрес S1 — реальный. При запросе согласия ответить `yes`, только если сознательно выделяете ресурс.

```bash
read -rp 'Node label (S1..S5): ' NODE_ID
read -rp 'Private IPv4 of S1: ' S1_IP
bash /opt/licore-rs-pilot/configure-node.sh "$NODE_ID" \
  "https://$S1_IP:8790" /root/ca.crt /root/coordinator-public.json 10
```

На S1 заменить два пути `/root/...` на `/etc/licore-pilot/...`, если не копировали файлы. Скрипт генерирует секретные ключи на самом узле, запускает личное зашифрованное хранилище, создаёт requester и (при согласии) worker. Службу worker пока не запускает. Если пользователь отказался, requester доступен без предоставления CPU; добавление worker позже требует отдельной ручной настройки, не повторяйте скрипт поверх существующих ключей.

Забрать с каждого узла **только** `/etc/licore-pilot/Sx-requester.public.json` и `/etc/licore-pilot/Sx-worker.public.json` (если есть), загрузить на S1 в `/root/licore-enroll/`. Не копировать `node.json`, `requester.json`, `master.key`, `personal.db`.

На S1:

```bash
install -d -m 755 /etc/licore-pilot/enroll
for f in /root/licore-enroll/*.public.json; do
  install -m 644 "$f" /etc/licore-pilot/enroll/
done
for f in /etc/licore-pilot/enroll/*.public.json; do
  sha256sum "$f"
  read -rp "Expected SHA256 from original node for $f: " EXPECTED
  runuser -u licore-pilot-coordinator -- python3 /opt/licore-rs-pilot/coordinator.py \
    --data /var/lib/licore-pilot-coordinator enroll "$f" --sha256 "$EXPECTED" || break
done
```

Команда enroll не перезаписывает старые ID, максимум 5 активных ключей каждой роли. Проверить список:

```bash
runuser -u licore-pilot-coordinator -- python3 /opt/licore-rs-pilot/coordinator.py \
  --data /var/lib/licore-pilot-coordinator status
```

Перед стартом на каждом узле выполните `bash /opt/licore-rs-pilot/host-check.sh`. Только после успешной регистрации и проверки на каждом узле, где дано согласие:

```bash
systemctl enable --now licore-pilot-worker
systemctl status licore-pilot-worker --no-pager
systemctl show licore-pilot-worker -p CPUQuotaPerSecUSec -p MemoryMax -p User
journalctl -u licore-pilot-worker -n 25 --no-pager
```

## 4. Первый расчёт — с любого requester
На S2 (или любом зарегистрированном requester):

```bash
P=/opt/licore-rs-pilot
U=/var/lib/licore-pilot-personal
runuser -u licore-pilot-personal -- python3 "$P/client.py" --config "$U/requester.json" create \
  variance-int-v1 '{"count":16000,"chunk":1000,"seed":88,"offset":1000000000000000,"spread":50}' --public-confirmed
```

Запомнить `id` кампании из JSON, `request_id` из stderr. Если ответ потерян, повторить ту же команду с тем же `--request-id` и параметрами: не создаст дубль. Затем:

```bash
read -rp 'Campaign ID: ' CID
runuser -u licore-pilot-personal -- python3 "$P/client.py" --config "$U/requester.json" wait "$CID" --timeout 600
python3 "$P/local_compute.py" variance-int-v1 \
  '{"count":16000,"chunk":1000,"seed":88,"offset":1000000000000000,"spread":50}'
```

Ожидаемая генеральная дисперсия — проверять numerator/denominator, а не approx: точная дробь 13460581959/64000000; приближённо 210.321593109375. `done` означает, что все фрагменты точно проверены. Манифест подписан, CLI проверяет подпись на подробном status/wait. `review` — требуется проверка оператора; `cancelled` — остановлено. `status` без ID выводит последние 30 кампаний без полных манифестов. `status ID` — конкретную кампанию с манифестом. Повторить create с новым request_id и тем же входом: все 16 фрагментов должны быть `cached`.

Другие задания:

```bash
runuser -u licore-pilot-personal -- python3 "$P/client.py" --config "$U/requester.json" create \
  prime-count-v1 '{"limit":1000000,"chunk":100000}' --public-confirmed
runuser -u licore-pilot-personal -- python3 "$P/client.py" --config "$U/requester.json" create \
  monte-carlo-pi-v1 '{"count":16000,"chunk":1000,"seed":123}' --public-confirmed
```

Эталон: 78498 простых; Монте-Карло — 12625 попаданий из 16000, pi_estimate=101/32=3.15625. Это детерминированная статистическая оценка π, не точное π.

## 5. Испытания и остановка
Запустить несколько кампаний с разными seed на двух заказчиках. На одном worker остановить службу **после** получения задания (проверить статус в S1), не останавливая соседние программы:

```bash
systemctl stop licore-pilot-worker
```

Координатор не продлевает аренду по heartbeat: до 45 секунд + интервал проверки (2 с) и следующий pull. После истечения старое поколение отвергается, другой допустимый узел получает фрагмент; выполненное повторно не засчитывается дважды. При включённой точной проверке результат не публикуется без локального подтверждения. Проверить прогресс на S1; после теста `systemctl start licore-pilot-worker`. Отдельно в окне обслуживания протестировать перезапуск координатора с сохранённой БД и ключом. Не менять часы на боевых машинах; рассинхрон проверять в локальных тестах.

Оператор S1 может отозвать ключ, восстановить после проверки или возобновить кампанию из review:

```bash
# пример, заменить ID на конкретный зарегистрированный
runuser -u licore-pilot-coordinator -- python3 /opt/licore-rs-pilot/coordinator.py --data /var/lib/licore-pilot-coordinator revoke S3-worker
# после исправления и подтверждения оператора:
runuser -u licore-pilot-coordinator -- python3 /opt/licore-rs-pilot/coordinator.py --data /var/lib/licore-pilot-coordinator enable S3-worker
```

После quarantine worker завершает работу с кодом 77, systemd не перезапускает его автоматически. После enable запустить вручную. `resume CID` только на S1, сбрасывает попытки review-фрагментов. Для остановки собственной кампании `client.py ... stop CID`. Полное отключение участия: `systemctl disable --now licore-pilot-worker`. Для остановки лаборатории на S1 `systemctl disable --now licore-pilot-coordinator`. Не удалять данные и ключи.

## 6. Резервное копирование и контроль отката
Перед тестом сохранить отдельную резервную копию БД SQLite через SQLite backup API (не копировать открытый .db отдельно от WAL) и соответствующий signing.key в защищённом архиве; ключи персонального узла резервировать только на этом узле. Для простого холодного бэкапа остановить **только** службы LiCore pilot, затем скопировать каталоги данных с правами 0700 в защищённое хранилище. Сохранить публичный подписанный checkpoint на другом доверенном сервере:

```bash
runuser -u licore-pilot-coordinator -- python3 /opt/licore-rs-pilot/coordinator.py \
  --data /var/lib/licore-pilot-coordinator checkpoint > /root/licore-checkpoint.json
```

После восстановления перед стартом скопировать последний внешне сохранённый checkpoint в `/etc/licore-pilot/checkpoint.json` с чтением для координатора, выполнить `coordinator.py --data ... check /etc/licore-pilot/checkpoint.json`. При несовпадении НЕ запускать. `transport.py --anchor PATH` позволяет сделать проверку обязательной на старте через systemd override. В RC2 unit всегда проверяет `/etc/licore-pilot/checkpoint.json` при запуске. Сразу после каждого испытания экспортировать новую точку, скопировать на S2, проверить отпечаток по независимому каналу и вернуть копию на S1. Для атомарной установки использовать `bash /opt/licore-rs-pilot/update-anchor.sh /root/checkpoint-from-S2.json EXPECTED_SHA256` (подставить фактический хеш). Скрипт проверяет подпись, историю и не допускает снижение номера точки относительно локальной. При восстановлении старого диска брать самую новую внешнюю копию; локальный файл мог откатиться вместе с БД. Автоматического внешнего сервиса якорей нет. Не считать журнал защитой от владельца root или от усечения после последнего сохранённого anchor.

## 7. Личный AI (после успешного compute-пилота)
Примеры на любом узле, от имени `licore-pilot-personal`. Ключ вводится скрыто, не передавать в чате. Установить актуальные ID моделей и цены **из своего аккаунта**; фиксированные ID Astra/Carbon/Grok не зашиты. Цены указываются USD за 1 млн токенов. Определить проектные ограничения у самого провайдера. Локальный бюджет резервирует полную заданную квоту входа и выхода заранее, не возвращает резерв при сбое, не выполняет автоматических повторов. Это ограничение наших локальных вызовов, не гарантированный счёт провайдера; в частности, особенности thinking-токенов надо проверить для каждого ID. До этого платные вызовы не включать.

```bash
P=/opt/licore-rs-pilot; U=/var/lib/licore-pilot-personal
runuser -u licore-pilot-personal -- python3 "$P/personal.py" --data "$U" status
# заменить MODEL_ID, цены и caps на подтверждённые параметры своего аккаунта
read -rp 'OpenAI text model ID: ' MODEL_ID
read -rp 'Input USD per 1M tokens: ' PRICE_IN
read -rp 'Output USD per 1M tokens: ' PRICE_OUT
runuser -u licore-pilot-personal -- python3 "$P/personal.py" --data "$U" provider openai "$MODEL_ID" \
  --input-price "$PRICE_IN" --output-price "$PRICE_OUT" --max-input 8192 --max-output 8192
```

Для `xai` и `gemini` использовать тот же механизм, но их цены/ID. Затем сознательно выбрать бюджет (например, **только пример** 50 000 резервируемых токенов и 1 USD = 1 000 000 микродолларов за сутки UTC):

```bash
runuser -u licore-pilot-personal -- python3 "$P/personal.py" --data "$U" budget --tokens 50000 --microusd 1000000
```

Создать файл запроса в личном каталоге с разрешением чтения для персонального пользователя (например, root копирует подготовленный текст):

```bash
install -m 600 -o licore-pilot-personal -g licore-pilot-personal /root/question.txt "$U/question.txt"
runuser -u licore-pilot-personal -- python3 "$P/personal.py" --data "$U" ask openai "$U/question.txt" --confirm-send
```

`compare "$U/question.txt" --providers openai xai gemini --confirm-send` отправит этот же текст выбранным провайдерам параллельно, каждый с отдельной атомарной резервацией. Нет автосинтеза или передачи приватных заметок. `note FILE` сохраняет явную заметку в личной зашифрованной БД; `search QUERY` локально находит до пяти совпадений по словам среди последних 200 заметок. Результаты моделей можно сохранить вручную как заметки. Для нулевого бюджета снова `budget --tokens 0 --microusd 0`. Перед тестом live API подтвердить условия тарифов и обработку данных. Telegram, автоматический RAG и перенос старой памяти отложены.

## 8. Приёмка
Протокол P0 считается пройденным на настоящих серверах только при: 0 потерянных и дважды учтённых шардов, точные эталоны, 0 утечек тестового маркера из личного контура, 0 успешных межпользовательских запросов, отзыв ключа работает, восстановление после потери worker в пределах аренды плюс опрос. Проверить реальную CPUQuota и отсутствие ключей в окружениях worker/coordinator. Для скорости — 30 парных повторов холодных/тёплых задач, одинаковый вход и версия, фиксированные CPU-лимиты, wall time p50/p95, CPU-секунды всех машин, сетевой трафик, число повторов и стоимость проверки. Сравнить с `local_compute.py` на одном сервере. Отрицательный выигрыш по скорости допустим для протокола, но исключает заявления об ускорении. После этого отдельно решать вопрос публикации.

## 9. Дополнительная приёмка RC2
На каждом узле после запуска снова `bash /opt/licore-rs-pilot/host-check.sh` (проверяет NTP, импорты, доступность личных секретов другими OS-пользователями, нулевой API-бюджет, параметры службы и известные имена переменных с API-ключами). Изоляция от root не обещается. С S2–S5 выполнить `curl --cacert /etc/licore-pilot/ca.crt https://S1_PRIVATE_IP:8790/health`. С шестого недоверенного адреса, если доступен, проверить отсутствие соединения; если его нет, это условие остаётся непроверенным на хостах. Не проверять через публичную публикацию порта. На S1 сохранить `nft list ruleset` или вывод штатного firewall в приватный лог, не публиковать реальные IP. При сомнении остановиться, не изменять существующие firewall/Caddy/Docker.

### Калибровка и парные замеры
На каждом сервере при свободных ресурсах (после запуска либо до, не параллельно с тяжёлой нагрузкой):
```bash
P=/opt/licore-rs-pilot
Q=$(python3 "$P/probe.py" --percent 10 --quota)
systemd-run --scope -p "CPUQuota=$Q" /usr/bin/python3 "$P/calibrate.py" --repeats 5 --max-chunk 100000
```
Кандидат в chunk — самый большой общий размер, укладывающийся в 20 секунд на всех узлах, с запасом на запуск процесса и сеть. До замеров используйте 1000 для статистики. Для 1 млн сделать отдельный прогон `--max-chunk 1000000`, только в согласованное окно. Границу контракта не меняем на основе чужого оборудования. Не использовать chunk, который регулярно не помещается в lease.

На S1 с зарегистрированным requester и работающими пятью узлами: сначала одна пара (`--pairs 1`), потом 30. Команда выполняет локальный эталон под такой же CPUQuota, холодную и тёплую кампании для каждого нового seed; печатает JSON с p50/p95. Отдельно повторить с `--op monte-carlo-pi-v1`.
```bash
P=/opt/licore-rs-pilot; U=/var/lib/licore-pilot-personal
Q=$(python3 "$P/probe.py" --percent 10 --quota)
systemd-run --scope -p "CPUQuota=$Q" runuser -u licore-pilot-personal -- /usr/bin/python3 "$P/benchmark_pilot.py" --config "$U/requester.json" --pairs 1 --public-confirmed
```
Сохраните JSON. После контрольной пары замените `--pairs 1` на `--pairs 30`. Перед/после каждого прогона сохраните на S1 и S2–S5 `systemctl show licore-pilot-worker -p CPUUsageNSec -p CPUQuotaPerSecUSec`, на S1 также `systemctl show licore-pilot-coordinator -p CPUUsageNSec`. Разность CPUUsageNSec при непрерывной работе службы — потреблённые CPU-наносекунды (учёт должен быть доступен). Снимайте счётчики байтов приватного интерфейса `ip -s link show dev ИНТЕРФЕЙС` до/после при отсутствии другого трафика; это приближённая оценка. NACK/review и завершения — из статуса координатора до/после, логи — `journalctl -u licore-pilot-worker`. Сравнивайте холодный, тёплый и локальный режим, учитывая задержку polling и пересчёт координатора. Не заявлять ускорение без данных.

## 10. Перед GitHub
См. `GITHUB_RU.md`. Публикация исходного кода не означает разрешение публичной регистрации в сети.

### Пример ограничения firewall (если уже используется nftables + приватный WireGuard)
Это пример отдельного правила для LiCore, не универсальная команда для всех VPS. Сначала подтвердите реальные S1–S5 IP и имя интерфейса (например, wg0), наличие nftables и отсутствие конфликта таблицы `licore_pilot`. Не сбрасывать существующие правила, не менять SSH. Создайте отдельный файл `/root/licore-firewall.nft`, замените все примерные адреса и интерфейс на свои. Пример для S1=10.42.0.1, S2–S5=10.42.0.2–5, порт 8790:

```nft
table inet licore_pilot {
  chain input {
    type filter hook input priority -5; policy accept;
    ip daddr 10.42.0.1 tcp dport 8790 iifname "lo" ip saddr 10.42.0.1 accept
    ip daddr 10.42.0.1 tcp dport 8790 iifname "wg0" ip saddr { 10.42.0.2, 10.42.0.3, 10.42.0.4, 10.42.0.5 } accept
    ip daddr 10.42.0.1 tcp dport 8790 drop
  }
}
```

Проверить синтаксис без применения: `nft -c -f /root/licore-firewall.nft`. Если оператор убедился, что правила соответствуют фактической сети, применить `nft -f /root/licore-firewall.nft`; сохранить в существующей системе управления firewall так, чтобы ограничение сохранилось после reboot. Существующие base chains могут дополнительно блокировать легитимные соединения; не ослаблять их вслепую. Проверить доступ с S1–S5 и отказ с шестого адреса. Только после проверки создать отметку firewall-reviewed. Откат только добавленной таблицы (если она действительно создана этим тестом): сначала остановить coordinator, убрать отметку, затем `nft delete table inet licore_pilot`. При UFW или другой системе использовать её штатный механизм, не накладывать этот пример без проверки. Не подключать публичный NAT/proxy к 8790.

Worker ограничен добровольным CPUQuota; coordinator в текущей конфигурации не имеет CPUQuota и повторно считает каждый холодный фрагмент (два слота проверки). Поэтому S1 должен иметь достаточный резерв, его нагрузку измерять отдельно. Это не гарантирует 10% суммарной нагрузки S1; на перегруженном S1 остановить пилот. Не использовать публичную сеть.

RC3 дополнительно проверяет фактическую CPUQuota внутри выделенной cgroup v2. Для общего лимита S1 можно после остановки обеих служб явно настроить `configure-total-cap.sh 80` (пример для восьми доступных CPU); затем повторить калибровку. Не делать это автоматически на работающем координаторе.
