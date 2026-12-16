# Изолированный эксперимент FZOR Neural и локальный compute plan

Не запускать от root, на рабочем координаторе, с секретами или на телефонии. Лаборатория CPU-only, не требует API или платных моделей. Зависимости не входят в обязательную поставку, не устанавливаются install.sh. Использовать отдельный обычный пользователь/VM с доступными ресурсами; при установке и перед запуском проверить advisories и происхождение wheels. На Linux ограничить через `systemd-run --user --scope -p CPUQuota=100% -p MemoryMax=2G` при наличии cgroup delegation; если лимит не применяется, использовать отдельную VM с лимитом или остановиться. Выделить место для wheels. Не использовать неизвестные файлы или плагины.

Пример для Ubuntu с Python 3.12+ (в локальном эксперименте фактически использованы torch 2.10.0+cpu, safetensors 0.7.0; это исторические версии измерения, не рекомендация устанавливать устаревшие пакеты). Перед установкой выбрать актуальные проверенные CPU wheels, проверить advisories и совместимость. 10.11.2026 опубликован GHSA-v32g-mr63-3j83 для torch.load с исправлением в 2.15.0; не использовать torch.load или сетевой RPC, в FZOR их нет. Для новых установок использовать поддерживаемую исправленную версию, не понижать её до версии эксперимента:
```
python3 -m venv ~/fz-neural-venv
source ~/fz-neural-venv/bin/activate
python -m pip install --only-binary=:all: cryptography safetensors numpy
python -m pip install --only-binary=:all: --index-url https://download.pytorch.org/whl/cpu torch
python -m pip freeze
# from extracted source directory, as regular user; no network needed for the demo
systemd-run --user --scope -p CPUQuota=100% -p MemoryMax=2G "$HOME/fz-neural-venv/bin/python" -B neural_lab.py demo
```
Проверить установленные версии по официальным advisories; если wheel/версия несовместимы или уязвимы, не обходить проверку — согласовать обновлённую версию и повторить тест. NumPy необходим для сохранения Safetensors; его точная версия в отдельном операторском стенде не зафиксирована в предоставленной сводке. Это пример установки optional lab, не lockfile и не автоматическая загрузка модели. На Windows optional neural demo пока не является частью штатного клиента; основной Windows-клиент не требует torch. Лаборатория хранит только синтетические данные и временные веса. Не использовать как открытый RPC. Ожидаемые критерии: конечная loss, снижение на независимом синтетическом наборе того же распределения, max_logit_error в допуске 1e-5, tamper_rejected true, replica_recovered_stages содержит block0, replica_max_logit_error в допуске. Никакой доказанной полезности для естественного языка.

Локальный проверяемый план (без LLM и без платного API):
```
printf '%s\n' '{"schema":"fzor-compute-plan-v1","op":"prime-count-v1","params":{"limit":10000,"chunk":10000}}' > /tmp/fzor-plan.json
python3 compute_plan.py /tmp/fzor-plan.json
# Сверить параметры, затем подставить именно выведенный digest:
python3 compute_plan.py /tmp/fzor-plan.json --approve VERIFIED_DIGEST
```
Ожидается 1229. Без approve ничего не выполняется. Это локальная белая схема трёх операций, не передача произвольных данных в сеть. 

Свой вклад на зарегистрированном worker Linux (под его выделенным OS user):
```
runuser -u licore-pilot-worker -- python3 /opt/licore-rs-pilot/contribution_view.py --config /var/lib/licore-pilot-worker/node.json
```
Сверить фактический путь из unit. На Windows после enrollment — `& $py contribution_view.py --config (Join-Path $state 'worker\node.json')`. Квитанции не кошелёк, не деньги и не право на будущую криптовалюту. Повторный кэш не выдаёт новую квитанцию.
