# Выпуски FZOR на GitHub и Zenodo

**[Консоль FZOR для Ubuntu и Windows](CONSOLE_RU.md)** · Команда `fzor` показывает сервер и исполнителей вашей сети. Для установленного ядра достаточно добавить один файл. Повторно устанавливать узел не нужно.

## Ubuntu 0.8.0-preview.2

[Выпуск на GitHub](https://github.com/DUFZ777/fzor/releases/tag/v0.8.0-preview.2) · [Zenodo · 10.5281/zenodo.25896029](https://doi.org/10.5281/zenodo.25896029) · [Пошаговая инструкция](PREVIEW_08_RU.md) · [Результаты испытаний](../TEST_RESULTS.txt)

Для пробного раунда скачайте [исходники](https://github.com/DUFZ777/fzor/releases/download/v0.8.0-preview.2/FZOR_0.8.0_preview2_Source.zip) и [контрольную сумму](https://github.com/DUFZ777/fzor/releases/download/v0.8.0-preview.2/FZOR_0.8.0_preview2_SHA256SUMS.txt). Проверьте и распакуйте архив по [инструкции](PREVIEW_08_RU.md#действующий-сервер). В папке `fzor` запустите `python3 -I -B verify_release.py`, затем `bash ubuntu-demo.sh --run`. Пилот 0.6/0.7 для этого теста не требуется. Скрипт не обновляет установленные службы.

## Предыдущий выпуск · Network 0.7.0-alpha.2

[Релиз на GitHub](https://github.com/DUFZ777/fzor/releases/tag/v0.7.0-alpha.2) · [Архив версии на Zenodo](https://doi.org/10.5281/zenodo.25501109) · [Подключение компьютера](../network/START_RU.md)

Код открыт. [Оставить заявку на тест Ubuntu](https://github.com/DUFZ777/fzor/issues/new?template=ubuntu-pilot.yml) может любой пользователь GitHub. Заявка публична. Не указывайте контакты, ключи или адреса. Оператор отдельно проверяет и подключает одно доверенное внешнее устройство. Для Ubuntu есть [описание системы и экспериментальная инструкция](UBUNTU_RU.md). Участие в разработке доступно всем через [pull request](../CONTRIBUTING.md).

### Какой файл скачать для закрытого пилота

| Задача | Что понадобится |
| --- | --- |
| Запустить первый узел на новом сервере Ubuntu 24.04 | [Ядро 0.6.0-rc1-fix1](https://github.com/DUFZ777/fzor/releases/tag/v0.6.0-rc1-fix1) и [инструкция для сервера](SINGLE_SERVER_06_RU.md) |
| Подключить вторую Ubuntu 24.04 для проверки CPU | [Порядок допуска и проверки двух узлов](UBUNTU_RU.md#второй-узел). Используйте отдельный пакет Network из релиза |
| Подключить Windows к работающему ядру | [FZOR_0.7.0_alpha2_Network.zip](https://github.com/DUFZ777/fzor/releases/download/v0.7.0-alpha.2/FZOR_0.7.0_alpha2_Network.zip) и [контрольная сумма](https://github.com/DUFZ777/fzor/releases/download/v0.7.0-alpha.2/FZOR_0.7.0_alpha2_Network_SHA256SUMS.txt) |
| Проверить уже установленный шлюз Alpha 2 до регистрации ПК | Раздел 3 [инструкции](../network/START_RU.md). Повторная установка не требуется |
| Воспроизвести сборку | [Исходники тега v0.7.0-alpha.2](https://github.com/DUFZ777/fzor/archive/refs/tags/v0.7.0-alpha.2.zip) и [описание сборки](../network/README.md) |

Архив Network содержит шлюз и клиент PowerShell. В автоматическом архиве GitHub `Source code (zip)` общие модули лежат в корне репозитория. Чтобы получить из него автономный пакет, запустите сборку по инструкции ниже.

### Проверка готового архива Network 0.7

В Ubuntu откройте каталог с двумя скачанными файлами Network.

```bash
sha256sum -c FZOR_0.7.0_alpha2_Network_SHA256SUMS.txt
```

В Windows откройте PowerShell в том же каталоге.

```powershell
$expected = '50704323f584a3e15264f9b4ca9391ce18a00ecc3351aab4aa24ec16ad06241f'
$actual = (Get-FileHash .\FZOR_0.7.0_alpha2_Network.zip -Algorithm SHA256).Hash
if ($actual -ne $expected) { throw 'SHA-256 mismatch' }
'OK'
```

Ожидается `OK`. При расхождении не запускайте установку. Сверьте SHA-256 по независимому доверенному каналу. Совпадение хеша с файлом, полученным из того же источника, само по себе не подтверждает личность издателя.

### Как воспроизвести сборку Network 0.7 на Ubuntu

Распакуйте исходники тега `v0.7.0-alpha.2` в пустую папку. Этот рецепт рассчитан именно на старый тег. Откройте каталог с `verify_release.py` и `SHA256SUMS`. Для проверки выберите чистую распаковку. Метаданные `.git`, кеш `__pycache__` или окружение `.venv` внутри каталога приведут к отказу проверки.

```bash
(
  set -euo pipefail
  python3 -I -B verify_release.py
  out=$(mktemp -d)
  python3 -I -B network/build_network.py "$out" > "$out/FZOR_0.7.0_alpha2_Network_SHA256SUMS.txt"
  cd "$out"
  sha256sum -c FZOR_0.7.0_alpha2_Network_SHA256SUMS.txt
  printf '%s  %s\n' '50704323f584a3e15264f9b4ca9391ce18a00ecc3351aab4aa24ec16ad06241f' 'FZOR_0.7.0_alpha2_Network.zip' | sha256sum -c -
  unzip -q FZOR_0.7.0_alpha2_Network.zip
  python3 -I -B network/verify_bundle.py
  printf 'Network directory: %s\n' "$out/network"
)
```

В манифесте тега 106 файлов, в манифесте сетевого пакета 42. Проверка готового пакета включает вложенный манифест. Для запуска [72 проверок](../network/README.md#test-without-installing-services) перейдите в каталог, который напечатала последняя команда. Службы на сервере для этого не нужны.

## Как сослаться на работу

- Для раунда Ubuntu выберите [версию 0.8.0-preview.2](https://github.com/DUFZ777/fzor/releases/tag/v0.8.0-preview.2) · [Zenodo · 10.5281/zenodo.25896029](https://doi.org/10.5281/zenodo.25896029). Библиографическая запись находится в [CITATION.cff](../CITATION.cff).
- В исследовании с Network Alpha 2 используйте DOI [10.5281/zenodo.25501109](https://doi.org/10.5281/zenodo.25501109).
- Если использовали базовое ядро Fix1, укажите также [10.5281/zenodo.25275619](https://doi.org/10.5281/zenodo.25275619).
- При описании проекта в целом используйте [10.5281/zenodo.25275359](https://doi.org/10.5281/zenodo.25275359). Этот DOI ведёт к последней версии и со временем может открыть другой выпуск.

## Контрольный список для следующей публикации

1. В отдельной ветке сверьте код, документацию и метаданные версии. Проверьте список файлов и diff. Исключите ключи, настройки узлов, реальные адреса, рабочие журналы и базы данных.
2. Обновите корневой `SHA256SUMS` для изменённых файлов. Проверьте чистый снимок репозитория, тесты ядра и автономный пакет. Сравните результаты с [критериями приёмки](../network/START_RU.md). Отдельно укажите, какие испытания проведены только локально.
3. После проверки pull request и успешного завершения CI привяжите новый тег к проверенному коммиту. Приложите к релизу готовый ZIP и его SHA-256. Для экспериментальной сборки выберите **Pre-release**.
4. Для изменённых файлов создайте новую версию в существующей записи Zenodo. Для исправления только описания используйте **Edit**. Сверьте автора DU, лицензию Apache 2.0, версию, дату, ссылки и права доступа.
5. Скачайте вложения с обеих площадок, сравните побайтно и проверьте, что DOI ведёт на нужную версию. Обновите [README](../README.md) и [CITATION.cff](../CITATION.cff), сохранив неизменными ранее опубликованные теги и архивы.

Публикация кода не запускает обновление сервера и не открывает доступ к пилотной сети.
