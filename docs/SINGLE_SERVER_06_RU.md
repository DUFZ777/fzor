# Первый узел FZOR на Ubuntu 24.04

[Релиз ядра 0.6.0-rc1-fix1](https://github.com/DUFZ777/fzor/releases/tag/v0.6.0-rc1-fix1) · [Архив на Zenodo](https://doi.org/10.5281/zenodo.25275619) · [Подключение Windows](../network/START_RU.md)

На новом сервере сначала установите ядро. Оно запускает координатор и локальный исполнитель на одном компьютере. Координатор слушает только `127.0.0.1:18790` и сообщает версию `0.6.0-rc1`. Исправление Fix1 меняет установщик и права на базу. Сетевой шлюз Alpha 2 устанавливается отдельно.

## Fix1

**Если узел уже работает, пропустите новую установку.** На стандартной изолированной установке проверьте владельца и права.

```bash
stat -c '%a %U:%G %n' /var/lib/fzor06-coordinator /var/lib/fzor06-coordinator/compute.db
```

Ожидаются каталог `700`, база `600` и владелец с группой `fzor06-coordinator:fzor06-coordinator`. При правильных правах перейдите к [статистике](NETWORK_RU.md) или [настройке шлюза](../network/START_RU.md). Если доступ к базе шире и владелец верен, используйте `bash fix-db-mode.sh` от root из проверенной распаковки Fix1. Скрипт проверяет владельца, тип и режим файлов и ограничивает доступ к базе и её вспомогательным файлам. При отказе остановитесь и выясните причину. Повторно запускать `first-node.sh` на установленном узле нельзя.

## Подготовка нового сервера

Нужны Ubuntu 24.04, Python 3.12 с `python3-cryptography`, OpenSSL, curl, unzip, systemd с cgroup v2 и синхронизированные часы. Пример рассчитан на машину с 12 vCPU. В нём исполнитель получает шесть слотов и 4096 МиБ. Координатору выделено отдельно до 2 vCPU и 768 МиБ. Оставьте достаточно ресурсов для ОС и других служб.

Скачайте на компьютер [архив исходников Fix1](https://github.com/DUFZ777/fzor/releases/download/v0.6.0-rc1-fix1/FZOR_0.6.0_RC1_fix1_Source.zip) и [файл SHA-256](https://github.com/DUFZ777/fzor/releases/download/v0.6.0-rc1-fix1/FZOR_0.6.0_RC1_fix1_SHA256SUMS.txt). Сверьте хеш по независимому доверенному каналу. Через WinSCP скопируйте оба файла в `/root`. В PuTTY выполните блок от root. Если папка `FZOR06` уже существует, создание каталога прервёт проверку без перезаписи данных.

```bash
(
  set -euo pipefail
  cd /root
  file=FZOR_0.6.0_RC1_fix1_Source.zip
  sums=FZOR_0.6.0_RC1_fix1_SHA256SUMS.txt
  expected=798a759ec5d2801c084790e4a50650a52ed75d4ce351d778b573c81651ebad43
  grep -Fx "$expected  $file" "$sums" | sha256sum -c -
  mkdir -m 700 FZOR06
  unzip -q "$file" -d FZOR06
  cd FZOR06/fzor
  export PYTHONDONTWRITEBYTECODE=1
  python3 -B verify_release.py
  python3 -B -m unittest discover -s tests -v
  python3 -B test_db_mode.py
  python3 -B verify_release.py
  nproc
  free -h
)
```

Продолжайте только при успехе всех проверок. В архиве ядра Fix1 манифест содержит 84 файла. Ключ `-B` предотвращает появление лишних файлов `__pycache__`.

## 1. Проверка параллельных вычислений на одном сервере

Временный стенд запускает координатор и исполнитель от отдельного пользователя на локальном порту. У них общий лимит CPU и памяти. Постоянные службы получат раздельные лимиты. Блок оставляет копию проверенного кода в `/opt/fzor-06-lab`. Если каталог или пользователь уже есть, остановитесь и проверьте их назначение.

```bash
(
set -euo pipefail
cd /root/FZOR06/fzor
python3 -B verify_release.py
if getent passwd fzor06-lab >/dev/null; then echo 'Existing lab user'; exit 1; fi
mkdir -m 755 /opt/fzor-06-lab
install -m 644 *.py /opt/fzor-06-lab/
systemd-run --unit=fzor06-lab --wait --collect --pipe \
  -p DynamicUser=yes -p User=fzor06-lab \
  -p PrivateTmp=yes -p NoNewPrivileges=yes -p ProtectHome=yes \
  -p IPAddressDeny=any -p IPAddressAllow=localhost \
  -p CPUQuota=600% -p MemoryMax=4096M -p MemorySwapMax=0 \
  -p TasksMax=80 -p KillMode=control-group \
  /usr/bin/python3 -B /opt/fzor-06-lab/parallel_lab.py \
  --slots 6 --memory-mib 4096 --cpu-quota 600
)
```

При успехе в JSON появятся `status` со значением `pass`, один исполнитель и 12 проверенных фрагментов. Для шести разрешённых слотов значение `peak_in_flight_leases` должно быть от 2 до 6. Это показывает, что несколько фрагментов обрабатывались одновременно. Если тест не пройден, сохраните вывод локально и остановитесь.

## 2. Запуск постоянных служб

Только для новой установки после успешного теста выполните команду из каталога ядра.

```bash
cd /root/FZOR06/fzor && bash first-node.sh --confirm-new-isolated-node 6 4096
```

Установщик создаёт три служебные учётные записи, каталоги с правами `0700` и новые ключи. Для координатора и исполнителя используются отдельные группы ресурсов systemd. Установщик проверяет версию, подписанную сводку и действующие лимиты. Контрольная задача должна найти 78 498 простых чисел до миллиона. Только после этого установщик включает автозапуск обеих служб. При ошибке оставьте файлы для диагностики и не повторяйте установку вслепую.

Проверьте обе службы и статистику.

```bash
systemctl status fzor06-coordinator fzor06-worker --no-pager
runuser -u fzor06-requester -- python3 -B /opt/fzor-06/network_view.py \
  --config /var/lib/fzor06-requester/node.json
```

Для этого примера ожидаются версия `0.6.0-rc1`, один исполнитель, один заказчик, шесть слотов, `reported_cpu_millicores = 6000` и `reported_memory_mib = 4096`. Подробный статус доступен администратору локально.

```bash
runuser -u fzor06-coordinator -- python3 -B /opt/fzor-06/coordinator.py \
  --data /var/lib/fzor06-coordinator status
```

Для запуска локальной панели статистики используйте следующую команду.

```bash
runuser -u fzor06-requester -- python3 -B /opt/fzor-06/network_view.py \
  --config /var/lib/fzor06-requester/node.json --browser
```

Команда напечатает локальный URL с токеном. Для просмотра с другого устройства используйте приватный SSH-туннель с локальной привязкой к `127.0.0.1`. Не публикуйте URL, токен или порт панели. См. также [управление ресурсами](MULTICORE_RU.md).

## 3. Обслуживание

Если подключён шлюз, сначала выполните процедуру отключения из [раздела 8 инструкции Network](../network/START_RU.md). Перед изменениями проверьте активные задания и сохраните резервную копию данных и ключей. Для остановки только этих двух служб и отключения их автозапуска выполните `systemctl disable --now fzor06-worker fzor06-coordinator`. Чтобы вернуть автозапуск и запустить обе службы, выполните `systemctl enable --now fzor06-coordinator fzor06-worker`. Проверьте [подписанную сводку](NETWORK_RU.md).

Оставьте порт координатора закрытым для внешних подключений. Чтобы подключить доверенный ПК, используйте [отдельный шлюз Network](../network/START_RU.md). Если шлюз Alpha 2 уже установлен, начните с раздела 3 инструкции по подключению. Действующие узлы старого пилота обслуживаются отдельно.
