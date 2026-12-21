# DanyStand

Приватный сервер и патченный клиент Standoff 2 0.11.0 (Competitive Update, versionCode 100, 2019-10-24). Публичный репозиторий: https://github.com/DanyaVoredom/DanyStand (ветка `main`). Крупные артефакты (`artifacts/`, `analysis/dump-0.11.0/`, бинарные `tools/*`, `server/data/`) в git не входят, см. `.gitignore`.

## Требования пользователя

- Онлайн: живой сервер, матчи/лобби, несколько игроков.
- Встроенное в приватный клиент чит-меню (не внешний оверлей).
- По умолчанию все скины разблокированы.
- Одиночный режим: свободное перемещение по карте без игроков и ботов.
- Хостинг серверной части: `ssh fold` и/или `ssh j6` (записи в `~/.ssh/config`; fold проверен, j6 на проверке дал таймаут banner exchange).
- Полный список требований, статус, результаты реверса и планы: `analysis/03-requirements-and-status.md`.

## Артефакты и факты

- APK: `artifacts/standoff2-0.11.0.apk` (51 752 569 Б, SHA256 `3cecb1f5e675e6e1d6cab011a946cfdd1fa393a2073a3241abbb4686555d586b`), распакован в `artifacts/apk-0.11.0/`.
- OBB: `artifacts/main.100.com.axlebolt.standoff2.obb` (505 520 553 Б, SHA256 `c2bbb0da9301f5bc620638b884220f57d66f278e0ff3a660b0fb9b169733a1ad`), распакован в `artifacts/obb-0.11.0/` (1013 МБ). PhotonServerSettings лежит в `artifacts/obb-0.11.0/assets/bin/Data/268df07c54c50406a849b701bf4acfae`.
- Unity 2019.2.6f1, IL2CPP (metadata 24.2) без упаковки; хеши `libil2cpp.so`/`global-metadata.dat` в `analysis/00-overview.md`.
- IL2CPP дамп: `analysis/dump-0.11.0/{dump.cs,script.json,stringliteral.json,il2cpp.h}`.
- Protobuf-схемы: `server/proto/axlebolt_{rpc,bolt}.proto`, Python `server/proto_gen/*_pb2.py`; каталог 32 сервисов / 191 RPC-метода с wire-именами в `analysis/rpc-catalog.json`.
- Референсы в `/tmp/opencode/so2-research/`: crystal-server (0.12.0), StandRise JS, astandy (1.2.0), `pun196/` (декомпилированный PUN 1.96 + Photon3Unity3D.cs), `Plugin.Photon` (экспериментальный Photon-сервер, GPL-3.0). `/tmp` может очиститься: значимое переносить в `analysis/`.

## Протокол (детали: analysis/01-protocol.md, analysis/02-photon.md)

- RPC: plain TCP 2222, кадр = 4 байта BE длины + protobuf; ping = кадр длины 1, pong `00 00 00 01 01`. `RpcRequest{id,serviceName,methodName,params}`, `ResponseMessage{rpcResponse|eventResponse}`. Примитивы в `BinaryValue` упакованы в `axlebolt.rpc.{String,Integer,Long,Float,Double,Boolean,Byte,ByteArray,Enum,*Array}`, сообщения — сырыми байтами.
- В Python protobuf поле `return` нельзя задать через kwargs/attr: `getattr(rr, "return").CopyFrom(bv)`; имена полей в сгенерированных pb2 — camelCase (`isNull`, `serviceName`).
- RPC-хосты клиента: `ams01..ams10.boltgaming.io` (10 IP) : 2222; литералы в `global-metadata.dat`.
- Вход: TestAuth/GoogleAuth/FacebookAuth/GameCenterAuth -> ticket -> `protoHandshake(Handshake{ticket})`. В дампе только провайдеры Google/Facebook/GameCenter; Token-провайдера нет. `GoogleCredentialProvider.SignIn` RVA `0xD09168`, `GooglePlugin.SignIn` RVA `0xD093B8`. Флоу проверен симулированным клиентом на прототипе.
- Админ-аккаунт: ник `DanyaVoredom`; пароль хранится только как scrypt-хеш в `server/data/admin.json` (gitignored), задаётся `python3 tools/admin.py set-password <ник> <пароль>`, проверка `python3 tools/admin.py verify <пароль>`. Вход в игре: TestAuth token = пароль или `<ник>:<пароль>`; игрок получает `is_admin=true`, `setPlayerName` для админа игнорируется.
- GameSettings: `regions` (JSON `{"Servers":[{"Dns","Location","DisplayName","Ip","Online","Enabled"}]}`) задаёт адрес Photon (`Dns`), `ranked_client_matchmaking_config` (JSON: `SearchRange, CalibrationMathces, PlayerTTL, BanDurations, SearchRoomCreateInterval, SearchRoomSizeStep, SearchStepDelay, RequiredLevel`).
- Photon: PUN 1.96, UDP 5055, appId-кандидат `d93f4564c41d463ed3d3cd207594ee1b`; `MatchmakingManager.ConnectTo` -> `PhotonAsync.Connect(server.Dns, 5055, appId, ApplicationManager.Version)`. EG UDP заголовок 12 байт (не 16, как в Plugin.Photon), payload `[0xF3, msgType]`, Protocol16; сервер ещё не написан.

## Команды

- Прототип RPC-сервера: `cd server && python3 run.py --host 0.0.0.0 --port 2222 --photon-host <ip>`; данные в `server/data/players.json`; смоук: `python3 tools/test_rpc_client.py 127.0.0.1 2222`.
- Перегенерация схем/каталога: `python3 tools/gen_proto.py`, затем `python3 -m grpc_tools.protoc -I server/proto --python_out=server/proto_gen server/proto/axlebolt_rpc.proto server/proto/axlebolt_bolt.proto`.
- Дизасм по RVA: `python3 tools/a64dis.py artifacts/apk-0.11.0/lib/arm64-v8a/libil2cpp.so <rva> --size 0x200`; поиск вызовов: `python3 tools/xrefs.py <elf> analysis/dump-0.11.0/dump.cs <rva...>`.
- Декомпиляция: `PATH=/opt/rizin-full/bin:$PATH rizin -q -c 'e scr.color=false; s <rva>; af; pdg' /tmp/opencode/libil2cpp_rz.so`. Обычный `libil2cpp.so` в rizin зависает из-за ~450k релокаций; копия без релокаций делается обнулением `.rela.*` и DT_* тегов в `.dynamic`.
- ilspycmd: `DOTNET_ROOT=/tmp/opencode/dotnet PATH=/tmp/opencode/dotnet:$PATH DOTNET_ROLL_FORWARD=LatestMajor tools/dotnet-tools/ilspycmd ...` (ilspycmd 8.2 требует roll-forward на .NET 8).

## Окружение и грабли

- Мы в proot Debian 13 на Android (aarch64, SM-A175F), 8 ядер, ~7.5 ГБ RAM.
- Телефон: `ssh termux` (u0_a392@127.0.0.1:8022) даёт Termux на этом же устройстве; `/mnt/termux-home`, `/mnt/sdcard`. Через `ssh termux` доступен root: `su -c '...'` -> uid=0, контекст `u:r:ksu:s0` (KernelSU, SELinux Enforcing). Можно ставить APK (`pm install`), запускать (`am start`), смотреть logcat, запускать frida-server. Wi-Fi IP телефона 192.168.0.101; wireless adb выключен, `adb devices` пуст.
- frida на хосте 17.32.1 (в `~/.local`); frida-server на устройстве не установлен, нужна версия 17.32.1.
- Ghidra 12.2 (`/opt/ghidra_12.2_PUBLIC`): нативные декомпиляторы x86-64 идут через qemu и очень медленные; полный анализ libil2cpp не запускать, использовать rizin+rz-ghidra (`/opt/rizin-full`).
- Python-пакеты глобальные (`--break-system-packages`); старые версии могут лежать в `~/.local` и перекрывать `/usr/local` (чистить при обновлении). dotnet SDK 8.0.428 в `/tmp/opencode/dotnet`.

## Статус

- Готово: дамп, proto+каталог, прототип RPC-сервера (проверен тестом), разбор auth/GameSettings/Photon, rizin+rz-ghidra, обновление инструментов.
- Не сделано: Photon-сервер (EG UDP/Protocol16/комнаты/события), патч клиента (RPC-хост, обход Play Games через TokenCredential/TestAuth, подпись/установка), встроенное чит-меню, все скины, одиночный free roam, хостинг fold/j6, тест на реальном устройстве.
- Следующее: реализовать Photon-сервер в `server/`, затем патч клиента и установка через `ssh termux` + `su`/`pm install`, проверить лог запросов реального клиента.
