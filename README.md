# DanyStand

Приватный сервер и патченный клиент Standoff 2 0.11.0 (Competitive Update, versionCode 100, 2019-10-24).

## Что внутри

- `analysis/` - результаты реверса: обзор сборки, RPC-протокол, Photon/PUN 1.96, требования и статус (`03-requirements-and-status.md`), каталог RPC-методов.
- `server/` - RPC-сервер на Python (protobuf-схемы 0.11.0 в `server/proto/`).
- `tools/` - скрипты: генератор proto из IL2CPP-дампа, дизассемблер AArch64 по RVA, поиск xref, тестовый клиент, управление админ-аккаунтом (`admin.py`).
- `client/frida/so2_gadget.js` - встраиваемый Frida-скрипт клиента: вход по нику/паролю и авто-вход.
- `scripts/deploy_server.py` - деплой игрового сервера на домашний узел через релей.
- `AGENTS.md` - краткая инструкция для агентов и разработчиков.

- Сборка standalone APK версий 0.10.11, 0.11.0 и 0.12.0 автоматизирована в GitHub Actions: `.github/workflows/standalone-apk.yml` собирает Frida-бандл из репозитория, скачивает входные файлы из релиза `build-inputs`, объединяет OBB и подписывает APK; результат доступен как артефакт, а при публикации или пуше тега `apk-v<версия>` прикрепляется к релизу.
- Входные файлы сборки лежат в релизе `build-inputs`; keystore и пароли хранятся в секретах репозитория.

Крупные файлы (APK, OBB, IL2CPP-дамп, бинарные инструменты) в репозиторий не входят, см. `.gitignore`; ссылки на источники и хеши есть в `analysis/00-overview.md`.

## Быстрый старт

```bash
# зависимости Python
pip install protobuf grpcio-tools

# генерация Python-классов из proto (если менялись .proto)
python3 -m grpc_tools.protoc -I server/proto --python_out=server/proto_gen \
  server/proto/axlebolt_rpc.proto server/proto/axlebolt_bolt.proto

# запуск сервера
cd server && python3 run.py --host 0.0.0.0 --port <rpc-port> \
  --photon-host 127.0.0.1 --photon-bind 0.0.0.0 --photon-port <photon-port>

# смоук-тест в другом терминале
python3 tools/test_rpc_client.py 127.0.0.1 <rpc-port>
python3 tools/test_photon_client.py 127.0.0.1 <photon-port>

# деплой игрового сервера (код и runit-сервис, данные не перезаписываются)
python3 scripts/deploy_server.py --public-ip <public-ip>

# сборка standalone APK: workflow Standalone APK в GitHub Actions
# (workflow_dispatch или тег apk-v<version>)
```

## Клиенты и бот

- Готовый APK со встроенными данными OBB для версий 0.10.11, 0.11.0 и 0.12.0 выдается в Telegram-боте `@DanyStandBot`.
- Проверка файлов: кнопка "Проверка" в боте, там SHA-256 и сертификат подписи; связь с администратором `@DanyaVoredom`.
- Сайт: https://danystand.cloudpub.ru
- Вход в игре: любой ник и пароль в окне DanyStand, аккаунт создаётся автоматически.
- Баг-репорты: команда `/bug` в боте `@DanyStandBot`.
- Одиночный free roam: DeathMatch без других игроков и ботов.
- Дуэли 1v1/2v2: приватное или дружеское лобби до 10 участников, 2 игрока для 1v1 или 4 для 2v2.

## Статус

Рабочие клиенты: 0.10.11, 0.11.0, 0.12.0. Подробности и результаты проверок в `analysis/03-requirements-and-status.md`.
