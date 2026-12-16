# Публикация FZOR на GitHub

> Для версии 0.6 RC1: см. [MULTICORE_RU.md](MULTICORE_RU.md) и [SINGLE_SERVER_06_RU.md](SINGLE_SERVER_06_RU.md). Ниже — исторические инструкции 0.5 и прежнего режима; имена архивов заменить на фактическую версию, не смешивать стенды.

Публиковать только этот чистый исходный ZIP, не рабочие каталоги серверов, не старые отчёты со стенограммами и не локальные папки с ключами. RC3 полевой отчёт приложен обезличенно; это исторический результат, не подтверждение 0.5 RC1 на VPS. Исходники 0.5 RC1 можно готовить к экспериментальному pre-release после проверки CI, прав на код и имя, отсутствия секретов и подтверждения владельца. Windows — экспериментальная исходная поставка; локальный Windows 11 smoke-тест сообщён оператором, Windows 10 и WAN не проверены. Публичный GitHub не означает открытую сеть. Не раскрывать адрес координатора, не открывать 8790, не подключать посторонних.

## Чистый репозиторий
Извлечь архив в новый каталог, не в `/opt` или `/var/lib`:
```bash
unzip FZOR_0.5.0_RC1_doc2_Source.zip -d FZOR_Public
cd FZOR_Public/fzor
python3 -B verify_release.py
python3 -B -m unittest discover -s tests -v
python3 -B pilot_demo.py
```
Проверить все файлы, отдельно просмотреть `.github`, `.gitignore`, документы и исходники. Проверить секреты, историю и авторские права. Не добавлять файлы состояния, реальные логи, CA/секретные ключи, `.env`, профили, резервные копии, raw transcripts. Настроить GitHub secret scanning при доступности. Включить чистую историю:
```bash
gh auth login --hostname github.com --web --git-protocol https
gh auth setup-git
git init -b main
git config --local user.name DU
# Set actual GitHub-provided noreply email after authentication:
read -rp "GitHub noreply email: " NOREPLY
git config --local user.email "$NOREPLY"
git add -A
git diff --cached --name-only
git diff --cached --stat
# Только после ручной проверки списка и diff:
git commit -m 'FZOR 0.5.0 RC1 experimental closed pilot'
gh repo create OWNER/fzor --private --source=. --remote=origin --push
gh run list --limit 5
```
Заменить OWNER на подтверждённый login организации; проверить .git/config и commit metadata. Если имя занято, согласовать новое; не перезаписывать репозиторий и не force-push. Проверить CI Ubuntu и Windows portable tests. Не использовать ключи API в CI. На Windows проверить нативные CPU/RAM ограничения отдельно по WINDOWS_RU.md. После успешных проверок и разрешения владельца:
```bash
git tag -a v0.5.0-rc1-doc2 -m 'Experimental closed pilot'
git push origin v0.5.0-rc1-doc2
gh release create v0.5.0-rc1-doc2 /PATH/FZOR_0.5.0_RC1_doc2_Source.zip /PATH/FZOR_0.5.0_RC1_doc2_Windows.zip /PATH/FZOR_0.5.0_RC1_doc2_SHA256SUMS.txt --draft --prerelease --verify-tag --title 'FZOR 0.5.0 RC1 doc2' --notes-file docs/RELEASE_NOTES_EN.md
```
Подставьте реальные пути к неизменённым архивам. Сверить SHA-256 исходных архивов; не упаковывать локальные `.venv`/`.git`. Приватный репозиторий после проверки открыть через Settings → General → Danger Zone, только с явным согласованием прав и названия. Не обещать прирост скорости, промышленную безопасность или научную новизну. Bitcoin mainnet: [SUPPORT.md](../SUPPORT.md). GitHub Sponsors добавляется после настройки и одобрения действующего аккаунта. Ссылка на руководство: https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github

## Открытое сообщество и донаты
После публикации включить Issues и pull requests, защитить main (CI, review, запрет force-push), не давать участникам доступ к VPS и не разворачивать PR автоматически. Добавить правила из CONTRIBUTING.md, roadmap и Funding. Авторское обозначение: DU, GitHub login отдельно подтверждает владелец. Донаты — публичный адрес Bitcoin mainnet в SUPPORT.md; GitHub Sponsors после проверки доступности. Шаблон FUNDING.yml и условия — docs/FUNDING.md. Предлагаемый blockchain/token — исследовательская дорожная карта, не продажа и не обещание дохода.
