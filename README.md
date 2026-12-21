# DanyStand

Приватный сервер и патченный клиент Standoff 2 0.11.0 (Competitive Update, versionCode 100, 2019-10-24).

## Что внутри

- `analysis/` — результаты реверса: обзор сборки, RPC-протокол, Photon/PUN 1.96, требования и статус (`03-requirements-and-status.md`), каталог RPC-методов.
- `server/` — прототип RPC-сервера на Python (protobuf-схемы 0.11.0 в `server/proto/`).
- `tools/` — скрипты: генератор proto из IL2CPP-дампа, дизассемблер AArch64 по RVA, поиск xref, тестовый клиент, управление админ-аккаунтом (`admin.py`).
- `AGENTS.md` — краткая инструкция для агентов и разработчиков.

Крупные файлы (APK, OBB, IL2CPP-дамп, бинарные инструменты) в репозиторий не входят, см. `.gitignore`; ссылки на источники и хеши есть в `analysis/00-overview.md`.

## Быстрый старт

```bash
# зависимости Python
pip install protobuf grpcio-tools

# генерация Python-классов из proto (если менялись .proto)
python3 -m grpc_tools.protoc -I server/proto --python_out=server/proto_gen \
  server/proto/axlebolt_rpc.proto server/proto/axlebolt_bolt.proto

# запуск RPC-сервера (TCP 2222)
cd server && python3 run.py --host 0.0.0.0 --port 2222 --photon-host 127.0.0.1

# смоук-тест в другом терминале
python3 tools/test_rpc_client.py 127.0.0.1 2222
```

## Статус

Готовы дамп IL2CPP, protobuf-схемы, каталог 32 сервисов / 191 RPC-метода и прототип RPC-сервера. В работе: Photon-совместимый сервер, патч клиента, встроенное чит-меню, разблокировка скинов, одиночный режим и хостинг. Подробности и план — в `analysis/03-requirements-and-status.md`.
