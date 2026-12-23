# DanyStand

Приватный сервер и патченный клиент Standoff 2 0.11.0 (Competitive Update, versionCode 100, 2019-10-24). Публичный репозиторий: https://github.com/DanyaVoredom/DanyStand (ветка `main`). Крупные артефакты (`artifacts/`, `analysis/dump-0.11.0/`, бинарные `tools/*`, `server/data/`) в git не входят, см. `.gitignore`.

## Требования пользователя

- Онлайн: живой сервер, матчи/лобби, несколько игроков.
- Встроенное в приватный клиент чит-меню (не внешний оверлей).
- По умолчанию все скины разблокированы.
- Одиночный режим: свободное перемещение по карте без игроков и ботов.
- Хостинг: `vpsru` (Debian 13, root, публичный IP `185.105.117.230`) проверен и задеплоен: `/opt/danystand` (venv `/opt/danystand/venv`, protobuf 7.37.1), systemd `danystand.service`, RPC TCP `185.105.117.230:2222`, Photon UDP `0.0.0.0:5055` (advertise `185.105.117.230:5055`). Привязка RPC только к публичному IP, т.к. `127.0.0.1:2222` на VPS занят sshd-session пользователя phone. Деплой: `python3 scripts/deploy_vps.py --public-ip 185.105.117.230` (данные только с `--with-data`). `fold`/`j6` по-прежнему недоступны (таймаут banner exchange).
- Полный список требований, статус, результаты реверса и планы: `analysis/03-requirements-and-status.md`.

## Артефакты и факты

- APK: `artifacts/standoff2-0.11.0.apk` (51 752 569 Б, SHA256 `3cecb1f5e675e6e1d6cab011a946cfdd1fa393a2073a3241abbb4686555d586b`), распакован в `artifacts/apk-0.11.0/`.
- OBB: `artifacts/main.100.com.axlebolt.standoff2.obb` (505 520 553 Б, SHA256 `c2bbb0da9301f5bc620638b884220f57d66f278e0ff3a660b0fb9b169733a1ad`), распакован в `artifacts/obb-0.11.0/` (1013 МБ). PhotonServerSettings лежит в `artifacts/obb-0.11.0/assets/bin/Data/268df07c54c50406a849b701bf4acfae`.
- Unity 2019.2.6f1, IL2CPP (metadata 24.2) без упаковки; хеши `libil2cpp.so`/`global-metadata.dat` в `analysis/00-overview.md`.
- IL2CPP дамп: `analysis/dump-0.11.0/{dump.cs,script.json,stringliteral.json,il2cpp.h}`.
- Protobuf-схемы: `server/proto/axlebolt_{rpc,bolt}.proto`, Python `server/proto_gen/*_pb2.py`; каталог 32 сервисов / 191 RPC-метода с wire-именами в `analysis/rpc-catalog.json`.
- Референсы в `/tmp/opencode/so2-research/`: crystal-server (0.12.0), StandRise JS, astandy (1.2.0), `pun196/` (декомпилированный PUN 1.96 + Photon3Unity3D.cs), `Plugin.Photon` (экспериментальный Photon-сервер, GPL-3.0). `/tmp` может очиститься: значимое переносить в `analysis/`.

## Протокол (детали: analysis/01-protocol.md, analysis/02-photon.md)

- RPC: plain TCP 2222, кадр = 4 байта BE длины + protobuf; ping = кадр длины 1, pong `00 00 00 01 01`. `RpcRequest{id,serviceName,methodName,params}`, `ResponseMessage{rpcResponse|eventResponse}`. Примитивы в `BinaryValue` упакованы в `axlebolt.rpc.{String,Integer,Long,Float,Double,Boolean,Byte,ByteArray,Enum,*Array}`, сообщения — сырыми байтами. Массивы примитивов (например `int[]`) приходят в `BinaryValue.one` как `rpc.IntegerArray`; массивы сообщений (например `CurrencyAmount[]`) — в `BinaryValue.array` сырыми сообщениями.
- В Python protobuf поле `return` нельзя задать через kwargs/attr: `getattr(rr, "return").CopyFrom(bv)`; имена полей в сгенерированных pb2 — camelCase (`isNull`, `serviceName`).
- RPC-хосты клиента: `ams01..ams10.boltgaming.io` (10 IP) : 2222; литералы в `global-metadata.dat`.
- Вход: TestAuth/GoogleAuth/FacebookAuth/GameCenterAuth -> ticket -> `protoHandshake(Handshake{ticket})`. В дампе только провайдеры Google/Facebook/GameCenter; Token-провайдера нет. `GoogleCredentialProvider.SignIn` RVA `0xD09168`, `GooglePlugin.SignIn` RVA `0xD093B8`. Флоу проверен симулированным клиентом на прототипе.
- Админ-аккаунт: ник `DanyaVoredom`; пароль хранится только как scrypt-хеш в `server/data/admin.json` (gitignored), задаётся `python3 tools/admin.py set-password <ник> <пароль>`, проверка `python3 tools/admin.py verify <пароль>`. Вход в игре: TestAuth token = пароль или `<ник>:<пароль>`; игрок получает `is_admin=true`, `setPlayerName` для админа игнорируется.
- GameSettings: `regions` (JSON `{"Servers":[{"Dns","Location","DisplayName","Ip","Online","Enabled"}]}`) задаёт адрес Photon (`Dns`), `ranked_client_matchmaking_config` (JSON: `SearchRange, CalibrationMathces, PlayerTTL, BanDurations, SearchRoomCreateInterval, SearchRoomSizeStep, SearchStepDelay, RequiredLevel`).
- Photon: PUN 1.96, UDP 5055, appId-кандидат `d93f4564c41d463ed3d3cd207594ee1b`; EG UDP заголовок 12 байт, payload `[0xF3, msgType]`, Protocol16. Сервер `server/so2/photon_server.py` (Connect/Init/Auth/JoinLobby/Create/Join/JoinRandom/RaiseEvent/Properties/FindFriends/GameList). Комнату с одним игроком через 1 с после создания добивает filler-актор `DanyaStand`, иначе клиентский `WaitOtherPlayers` (3-9 с) отменяет матч; при входе реального игрока filler удаляется.

## Команды

- Прототип RPC-сервера: `cd server && python3 run.py --host 0.0.0.0 --port 2222 --photon-host <ip>`; данные в `server/data/players.json`; смоук: `python3 tools/test_rpc_client.py 127.0.0.1 2222`, `python3 tools/test_photon_client.py 127.0.0.1 5055`.
- Публичный сервер: `185.105.117.230` (RPC 2222/TCP, Photon 5055/UDP), управление `ssh vpsru 'systemctl status danystand; journalctl -u danystand -n 50 --no-pager'`.
- Сборка клиента версии: `python3 tools/dump_apk.py <apk> --label <ver> --dotnet /tmp/opencode/dotnet/dotnet`; конфиг `python3 tools/gen_client_cfg.py --dump-dir analysis/dump-<ver> --version <ver> [--ptr-size 4]`; бандл `python3 scripts/build_frida_script.py --package <pkg> --config client/frida/configs/<ver>.json --out <js>`; `apktool d/b` с `--aapt /data/data/com.termux/files/usr/bin/aapt2`; слияние `python3 scripts/merge_client_apk.py --orig <orig.apk> --built <built.apk> --host 185.105.117.230 [--domains ...]`; `zipalign -p -f 4`; подпись через Termux `apksigner` ключом `artifacts/keys/danystand.keystore` (alias/pass `danystand`); установка `pm install -r` из `/data/local/tmp`.
- OBB для установленного пакета: `/sdcard/Android/obb/<pkg>/main.<versionCode>.<pkg>.obb`, `chown <uid>:1079`, `chmod 2770` каталогу и файлу (через `ssh termux 'su -c ...'`).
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

- Готово: мультиверсионный сервер (0.10.11/0.12.0/0.15.6/0.26.0) с общими аккаунтами задеплоен на VPS (`danystand.service` active, RPC 2222, Photon 5055); 0.11.0 подтверждён пользователем рабочим. Клиенты рядом: `DanyStand 0.10.11` (`com.danystand.v0_10_11`, 32-битный arm), `DanyStand 0.11.0` (`com.danystand.v0_11_0`), `DanyStand 0.12.0` (`com.danystand.v0_12_0`), `DanyStand 0.15.6` (`com.danystand.v0_15_6`), `DanyStand 0.26.0` (`com.danystand.v0_26_0`); OBB всех версий на месте, официальный `com.axlebolt.standoff2` 1.2.0 не тронут. Детали: `analysis/03-requirements-and-status.md`.
- Фиксы 2026-12-23 (повторно после скриншотов): 0.10.11 - 32-битный IL2CPP шлёт скрытый dummy `__this` для static-методов, `CredentialResult.Success` вызывался со сдвигом (credential попадал в r0 вместо r1) -> `CredentialProvider.Callback` получал null credential; в gadget добавлен `staticDummyThis` (resultSuccess/boltManagerInstance/boltPlayerApiInstance), APK `aa0369dc...`. 0.15.6 - необработанный `OffersRemoteService.getSpecialOffers` возвращал null -> NRE; в `server/so2/handlers.py` добавлен обработчик `GetSpecialOffersResponse`, VPS задеплоен, synthetic TCP-тест проходит. 0.26.0 - gadget-хук `obbReadyCheck` (0x251dedc `BEEDCHACFDADCBH.FDBGEAEBBGGHAFH`) форсит "OBB готов" и блокирует запуск LVL/LicenseChecker с ошибкой 3; APK `b3f0c94b...`. SHA256: 0.10.11 `aa0369dc...`, 0.11.0 `28bdbad9...`, 0.12.0 `129e6a63...`, 0.15.6 `409d7ab0...`, 0.26.0 `b3f0c94b...`; копии в `/sdcard/DanyStand/build/v0_*-signed.apk`.
- Не подтверждено пользователем в UI (он тестирует сам, игру не запускать): 0.11.0 и 0.12.0 работают; проверить вход/загрузку/лобби/бои/дуэли/скины на 0.10.11, 0.15.6, 0.26.0.
- Фиксы 2026-12-23 (после 4 скриншотов): 0.10.11 - `EventProfileManager.OnInit` падал `Single.Parse(null)` из-за отсутствия `event_2years_*_k`/`event_2years_end_date_android` в `GameSettings` (повторный SignIn -> `Job already running`); сервер для 0.10.11 отдаёт эти 4 ключа (VPS обновлён, synthetic 7 настроек). 0.15.6 - `BoltInventoryException: Definition with id 305 not found` (ScorpionCase); добавлен `server/so2/items_0156.py` (564 `InventoryId` из 0.15.6 enum) и 0.15.6 отдаёт все 564 определения (VPS обновлён, synthetic проверено). 0.26.0 - `encryptedAuth2` не содержит RSA-ключ в `f_2.f_7/f_8`; `Handlers026.hello` сохраняет RSA modulus/exponent из hello, `auth_026` шифрует ими TicketBinary (synthetic hello->auth2->ticket->encryptedHandshake проходит); удалён устаревший кэш `/sdcard/Android/data/com.danystand.v0_26_0/files/il2cpp` (старая metadata с `main.{0}.com.axlebolt.standoff2`). APK клиентов не менялись: 0.10.11 `aa0369dc...`, 0.11.0 `28bdbad9...`, 0.12.0 `129e6a63...`, 0.15.6 `409d7ab0...`, 0.26.0 `b3f0c94b...`.
- Не подтверждено пользователем в UI (он тестирует сам, игру не запускать): 0.11.0 и 0.12.0 работают; проверить вход/загрузку/лобби/бои/дуэли/скины на 0.10.11, 0.15.6, 0.26.0.
- Telegram: вход Telethon на `vpsde` выполнен (`DanyaVoredom`, id 7591254790). Создан бот `@DanyStandBot` и приватный канал `DanyStand` (`https://t.me/+rnLuHG0dJ-gxZWEy`; публичный username упёрся в лимит публичных каналов аккаунта), APK загружены в канал (посты 3–7), бот админ и выдает их через `copyMessage`. Сайт и бот лежат в `site/` и `bot/`; временно работают на `vpsru` (`http://185.105.117.230:8090`, systemd `danystand-site`, `danystand-bot`, APK HTTP :8088). Сайт и бот развёрнуты на j6 через cloudpub `https://loosely-affordable-jackdaw.cloudpub.ru` (сервис `[danystand]`, runit `danystand-site`/`danystand-bot`; APK проксируются с `vpsru:8088`, fallback сайт на `vpsru:8090`; `vpsru`-бот остановлен); существующий `danyai.cloudpub.ru` не тронут. Канал `DanyStand` приватный: `https://t.me/+rnLuHG0dJ-gxZWEy` (публичный username не выдан из-за лимита публичных каналов аккаунта).
- Следующее: пользователь тестирует UI; при ошибках смотреть `/data/data/<pkg>/files/so2g.log` и logcat, дописывать обработчики RPC по логам; после серверных правок обновлять VPS (`scripts/deploy_vps.py`).
