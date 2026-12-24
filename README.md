# DanyStand

Приватный сервер и патченный клиент Standoff 2 0.11.0 (Competitive Update, versionCode 100, 2019-10-24).

## Что внутри

- `analysis/` - результаты реверса: обзор сборки, RPC-протокол, Photon/PUN 1.96, требования и статус (`03-requirements-and-status.md`), каталог RPC-методов.
- `server/` - RPC-сервер на Python (protobuf-схемы 0.11.0 в `server/proto/`).
- `tools/` - скрипты: генератор proto из IL2CPP-дампа, дизассемблер AArch64 по RVA, поиск xref, тестовый клиент, управление админ-аккаунтом (`admin.py`).
- `client/frida/so2_gadget.js` - встраиваемый Frida-скрипт клиента: вход по нику/паролю, авто-вход и встроенное чит-меню (3 пальца по экрану).
- `scripts/deploy_vps.py` - деплой сервера на VPS по SSH.
- `AGENTS.md` - краткая инструкция для агентов и разработчиков.

Крупные файлы (APK, OBB, IL2CPP-дамп, бинарные инструменты) в репозиторий не входят, см. `.gitignore`; ссылки на источники и хеши есть в `analysis/00-overview.md`.

## Быстрый старт

```bash
# зависимости Python
pip install protobuf grpcio-tools

# генерация Python-классов из proto (если менялись .proto)
python3 -m grpc_tools.protoc -I server/proto --python_out=server/proto_gen \
  server/proto/axlebolt_rpc.proto server/proto/axlebolt_bolt.proto

# запуск сервера
cd server && python3 run.py --host 0.0.0.0 --port 2222 \
  --photon-host 127.0.0.1 --photon-bind 0.0.0.0 --photon-port 5055

# смоук-тест в другом терминале
python3 tools/test_rpc_client.py 127.0.0.1 2222
python3 tools/test_photon_client.py 127.0.0.1 5055

# деплой на VPS (vpsru, /opt/danystand, systemd danystand.service)
python3 scripts/deploy_vps.py --public-ip <public-ip>
```

## Клиенты и бот

- APK рабочих версий 0.10.11, 0.11.0 и 0.12.0 выдаются в Telegram-боте `@DanyStandBot`.
- Сайт: https://danystand.cloudpub.ru
- Вход в игре: любой ник и пароль в окне DanyStand, аккаунт создаётся автоматически.
- Баг-репорты: команда `/bug` в боте `@DanyStandBot`.
- Чит-меню: три пальца по экрану в игре; пункты: бесконечные патроны, без отдачи/разброса, ускорение времени x2, заморозка таймера матча для free roam.
- Одиночный free roam: DeathMatch без других игроков и ботов; для неограниченного времени включить заморозку таймера.
- Дуэли 1v1/2v2: приватное или дружеское лобби до 10 участников, 2 игрока для 1v1 или 4 для 2v2.

## Статус

Рабочие клиенты: 0.10.11, 0.11.0, 0.12.0. Версии 0.15.6 и 0.26.0 отложены. Подробности и результаты проверок в `analysis/03-requirements-and-status.md`.
