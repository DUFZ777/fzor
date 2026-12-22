# Первый запуск FZOR на собственном Windows 10/11 x64

> **Архивная инструкция для 0.5.** Для нового узла используйте [ядро Fix1](SINGLE_SERVER_06_RU.md), для подключения компьютера — [FZOR Network Alpha 2](../network/START_RU.md). Команды ниже относятся только к старому пилоту. Не применяйте их к новой установке.

## A. Сегодня: один реальный локальный узел, без VPS и ключей API

1. Установите актуальный исправленный **Python 3.14 x64** из https://www.python.org/downloads/windows/ с `py` launcher. Не скачивайте неизвестные EXE. На Windows 10 используйте актуальные доступные обновления безопасности/поддерживаемую конфигурацию; неподдерживаемую ОС не включать в общую сеть.
2. Скачайте `FZOR_0.5.0_RC1_doc2_Windows.zip` в Downloads. Сверьте SHA-256 с отдельным файлом SHA256SUMS для релиза. Распакуйте в новый каталог. Пример PowerShell (обычный пользователь):

```powershell
$zip = Join-Path $HOME 'Downloads\FZOR_0.5.0_RC1_doc2_Windows.zip'
Get-FileHash $zip -Algorithm SHA256
# После сверки с независимо полученным хешем:
$dest = Join-Path $HOME 'FZOR_05_RC1'
if (Test-Path $dest) { throw 'Choose a new directory; do not overwrite' }
Expand-Archive -LiteralPath $zip -DestinationPath $dest
Set-Location (Join-Path $dest 'fzor')
py -3.14 --version
py -3.14 verify_release.py
powershell.exe -NoProfile -File .\windows-install.ps1
```

Введите `yes` на установку зависимости cryptography в локальную `.venv`. Сценарий не меняет службы и не запускает worker. Если Windows запрещает скрипт по политике, проверьте его происхождение и корпоративные правила; не меняйте глобальную политику. Можно выполнить команды `windows-install.ps1` по одной в консоли. Если блокировка лишь из-за метки скачанного файла, после проверки хешей и просмотра скриптов разрешите только два конкретных файла через `Unblock-File -LiteralPath .\windows-install.ps1` и `Unblock-File -LiteralPath .\start-local.ps1`, если политика организации разрешает. Не использовать `-ExecutionPolicy Bypass`.

3. Запустите в той же папке:

```powershell
powershell.exe -NoProfile -File .\start-local.ps1
```

Введите `yes` на добровольный лимит CPU 10% машины, но не более одного логического CPU. Компьютер должен быть на сетевом питании. При отсутствии Job Object hard cap, AC или поддерживаемого Windows x64 (1–64 логических CPU) worker откажется работать. Не обходить защиту. Появится `LOCAL LAB ONLY ... 1229 ... one verified commit` и локальный браузерный монитор. В нём ожидаются 1 зарегистрированный requester, 1 worker онлайн, фактический заявленный CPU-потолок, 1 подтверждённый фрагмент. Это реальный процесс, не нарисованная статистика. Временный координатор и монитор доступны только на 127.0.0.1; никакого подключения к пяти VPS, публичного адреса или устойчивого личного хранилища в этом smoke-тесте нет. Ограничение относится к worker, а не всему Python-координатору/браузеру. Ctrl+C завершает тест и временную лабораторию. Закрытие браузера не останавливает worker — остановите консоль.

Дополнительно выполнить native guard smoke: `& .\.venv\Scripts\python.exe windows_smoke.py --percent 10 --consent`. Проверить родителя и дочерний процесс через Windows Performance Monitor/Process Explorer; API-запрос лимита не равен измеренной загрузке. Проверить остановку и отсутствие оставшихся worker. Локальный Windows 11 smoke-тест по отчёту оператора пройден; длительную нативную проверку и WAN ещё нужно завершить. См. FIELD_REPORT_05_RU.md.

## B. Первый реальный ПК в отдельной общей сети с мощным VPS

Агенту нужно подготовить отдельный, доверенный VPS Ubuntu 24.04, где ещё нет `/opt/licore-rs-pilot`, отдельный private VPN и firewall. Не переиспользовать текущий S1, ключи или БД; не нарушать работающую пятёрку RC3. Если сервер уже обслуживает проект, использовать отдельную машину/изоляцию и согласовать конфликты. Этот стенд начинает с двух разрешённых IP (VPS и ПК) и одного зарегистрированного Windows worker; не нужно регистрировать worker самого координатора. Максимум 0.5 RC1 — пять IP и по пять активных ключей каждой роли.

На VPS — root, после загрузки **Source** ZIP в `/root` и сверки его SHA256:

```bash
cd /root
unzip -n FZOR_0.5.0_RC1_doc2_Source.zip -d FZOR_05_RC1
cd /root/FZOR_05_RC1/fzor
sha256sum -c SHA256SUMS
bash install.sh
```

Перед следующими командами агент должен организовать отдельный частный канал (например WireGuard), назначить адреса и проверить маршруты, NTP, доступ и firewall. Не открывать TCP 8790 в Интернет. Приватные IP ввести по факту, не публичные IP:

```bash
read -rp 'VPS private VPN IPv4: ' VPS_IP
read -rp 'Windows PC private VPN IPv4: ' PC_IP
bash /opt/licore-rs-pilot/configure-coordinator.sh "$VPS_IP" 8790 "$PC_IP"
sha256sum /etc/licore-pilot/ca.crt /etc/licore-pilot/coordinator-public.json
```

Скрипт подготовит TLS, подписи, пустую БД, начальную контрольную точку и список из двух IP. Сохранить внешнюю копию checkpoint на другом доверенном устройстве. После **реальной** настройки и проверки firewall (только эти IP по VPN, запрет остальных; отдельная проверка с неразрешённого адреса), выполнить:

```bash
install -m 644 /dev/null /etc/licore-pilot/firewall-reviewed
systemctl enable --now licore-pilot-coordinator
curl --cacert /etc/licore-pilot/ca.crt "https://$VPS_IP:8790/health"
bash /opt/licore-rs-pilot/host-check.sh
```

Передать владельцу ПК только `ca.crt`, `coordinator-public.json`, их SHA256 по независимому доверенному каналу, VPN-клиентскую конфигурацию по защищённому каналу и точный HTTPS URL. Не передавать TLS private key/CA private key/signing.key. Не класть VPN-конфиг в GitHub. На ПК остановить локальную лабораторию, подключиться к VPN и выполнить раздел 2 `docs/WINDOWS_RU.md` с созданием нового ACL-каталога `FZOR-Pilot`, ID `PC1`. Сверить отпечатки, добровольно подтвердить worker. Передать агенту **только** `PC1-requester.public.json` и `PC1-worker.public.json` и два хеша отдельно; секретные файлы остаются на ПК.

На VPS агент принимает эти два файла в защищённый каталог, сверяет хеши от владельца и регистрирует:

```bash
P=/opt/licore-rs-pilot
D=/var/lib/licore-pilot-coordinator
# /root/PC1-*.public.json — только публичные файлы, полученные с ПК.
# Для доступа сервисного пользователя используем временный публичный каталог.
E=$(mktemp -d /tmp/fzor-enroll.XXXXXX)
chmod 755 "$E"
for role in requester worker; do
  install -m 644 "/root/PC1-$role.public.json" "$E/PC1-$role.public.json"
  read -rp "Expected SHA256 of PC1-$role (independent channel): " EXPECTED
  runuser -u licore-pilot-coordinator -- python3 "$P/coordinator.py" --data "$D" enroll "$E/PC1-$role.public.json" --sha256 "$EXPECTED" || break
done
rm -r -- "$E"
```

Оператор проверяет, что обе регистрации успешны, затем на ПК в PowerShell из каталога `fzor`:

```powershell
$py = '.\.venv\Scripts\python.exe'
$state = Join-Path $env:LOCALAPPDATA 'FZOR-Pilot'
& $py network_view.py --config (Join-Path $state 'personal\requester.json') --browser
```

В другой консоли из той же папки:

```powershell
$py = '.\.venv\Scripts\python.exe'
$state = Join-Path $env:LOCALAPPDATA 'FZOR-Pilot'
& $py worker.py --config (Join-Path $state 'worker\node.json') --windows-percent 10
```

Ожидается один **реальный удалённый** worker онлайн и его квота, не локальный режим. Платные API и GPU выключены. Агент или пользователь может создать проверочную задачу с публичными числами. Чтобы избежать неоднозначного PowerShell quoting JSON, вызов ниже использует Python-клиент напрямую:

```powershell
$py = '.\.venv\Scripts\python.exe'
$state = Join-Path $env:LOCALAPPDATA 'FZOR-Pilot'
$env:FZOR_REQUESTER_CONFIG = Join-Path $state 'personal\requester.json'
@'
import os, secrets, time
from pathlib import Path
from protocol import loads,verify,OPS
from transport import Client
c=Client(loads(Path(os.environ['FZOR_REQUESTER_CONFIG']).read_bytes()))
id=c.call('/v1/create',{'op':OPS[0],'params':{'limit':10000,'chunk':10000},'public_confirmed':True,'request_id':secrets.token_hex(16)})['id']
for i in range(60):
    a=c.call('/v1/status',{'id':id})['campaigns'][0]
    if a['state']=='done':
        m=verify(c.public,a['manifest']); assert m['campaign']==id and m['owner']==c.id and m['result']=={'prime_count':1229}; print('VERIFIED: 1229'); break
    if a['state']!='active': raise RuntimeError(a['state'])
    time.sleep(1)
else: raise RuntimeError('timeout; inspect queue')
'@ | & $py -
Remove-Item Env:FZOR_REQUESTER_CONFIG
```

Сохранить только обезличенные доказательства: online, CPU cap, commit, 1229, результат сравнения CPU на Windows, отключение worker и изменение онлайн-счётчика после 35 секунд, повторное назначение при наличии второго доверенного worker, отсутствие чужих данных в мониторинге. Не считать Windows готовой, если нативная проверка не пройдена. При единственном worker потеря узла оставляет задачу в очереди до появления другого; тест переезда фрагмента требует второго исполнителя.

## C. Действующая пятёрка

Не подключать этот ПК шестым в текущую сеть. Если решено сохранить одну общую сеть, обновить пять VPS по `docs/UPGRADE_05_RU.md` и согласовать временное исключение одного некритичного worker/requester и изменение allowlist/firewall, либо разрабатывать новую протестированную политику членства. Не смешивать данные независимых стендов и не открывать порт публично. Сильный VPS координатора в отдельном стенде — безопасный способ начать с одного ПК. Источник доступен всем, сеть пока только доверенным участникам.
