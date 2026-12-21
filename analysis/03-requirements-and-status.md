# Требования и промежуточный статус (сессия 3)

## Требования пользователя

- Приватный сервер Standoff 2 0.11.0 (Competitive Update, versionCode 100): онлайн, живые серверы/матчи, несколько игроков.
- Встроенное в клиент чит-меню (внутри приватного клиента, не внешний оверлей).
- По умолчанию все скины разблокированы.
- Одиночный режим: свободное передвижение по карте без других игроков и ботов ("одиночка", free roam).
- Серверную часть можно хостить на `ssh fold` и/или `ssh j6` (см. `~/.ssh/config`).
- Детали могут уточняться пользователем.

## Хостинг

- `ssh fold`: проверен, заходит (Tailscale/ProxyCommand `/root/.local/bin/fold-connect`, HostName 192.168.0.105, user u0_a508, port 8022).
- `ssh j6`: запись в `~/.ssh/config` есть (ProxyJump fold, 10.104.207.227, user u0_a215, port 8022), на момент проверки соединение оборвалось на banner exchange (таймаут). Также есть варианты `j6lan`, `j6n`, `j6ext`, `foldlan`, `foldn1`, `foldext` в конфиге.
- План: на хосте поднять RPC (TCP 2222) и Photon-совместимый сервер (UDP 5055); проверить доступность портов и IP со стороны клиента.

## Доступ к телефону и root

- Телефон SM-A175F (Android 17) и есть этот же хост: `ssh termux` (u0_a392@127.0.0.1:8022) открывает Termux на том же устройстве. Смонтированы `/mnt/termux-home` (home Termux) и `/mnt/sdcard` (общая память Android).
- Root подтверждён через Termux: `su -c 'id'` -> `uid=0(root)`, SELinux-контекст `u:r.ksu:s0` (KernelSU), `getenforce` = Enforcing. Значит доступны `pm install`, `am start`, `logcat`, установка/запуск frida-server, чтение/запись системных файлов в рамках root.
- Wi-Fi IP телефона: 192.168.0.101 (было 192.168.0.102); беспроводная отладка adb сейчас выключена (порт 40047 закрыт), `adb devices` пуст. Для adb-команд нужно включить wireless debugging или USB, но базовые операции (установка APK, запуск игры, frida-server) можно делать через `ssh termux` + `su`.

## Что уже сделано и проверено

| Область                                          | Статус                                           | Доказательства/файлы                                                                                                                                |
| ------------------------------------------------ | ------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------- |
| APK 0.11.0                                       | скачан, распакован                               | `artifacts/standoff2-0.11.0.apk`, SHA256 `3cecb1f5...`, `artifacts/apk-0.11.0/`                                                                     |
| OBB 0.11.0                                       | скачан, распакован (1013 МБ, 3443 файла)         | `artifacts/main.100.com.axlebolt.standoff2.obb`, SHA256 `c2bbb0da9301f5bc620638b884220f57d66f278e0ff3a660b0fb9b169733a1ad`, `artifacts/obb-0.11.0/` |
| IL2CPP дамп                                      | готов (metadata 24.2, Unity 2019.2.6f1)          | `analysis/dump-0.11.0/{dump.cs,script.json,stringliteral.json,il2cpp.h}`                                                                            |
| Protobuf-схемы                                   | сгенерированы, компилируются                     | `server/proto/*.proto`, `server/proto_gen/*_pb2.py`, генератор `tools/gen_proto.py`                                                                 |
| RPC-каталог                                      | 32 сервиса, 191 метод с wire-именами             | `analysis/rpc-catalog.json`                                                                                                                         |
| RPC-прототип                                     | работает на симулированном клиенте               | `server/run.py`, `server/so2/*`, `tools/test_rpc_client.py`                                                                                         |
| Админ-аккаунт                                    | готов (локально, в git не входит)                | ник `DanyaVoredom`, scrypt-хеш пароля в `server/data/admin.json`, управление `tools/admin.py`, вход через TestAuth token = пароль или `<ник>:<пароль>` |
| Auth/handshake                                   | разобраны                                        | `analysis/01-protocol.md`                                                                                                                           |
| Photon/PUN 1.96                                  | протокол и операции разобраны, сервер не написан | `analysis/02-photon.md`, декомпиляция в `/tmp/opencode/so2-research/pun196/`                                                                        |
| rizin + rz-ghidra                                | собраны нативно, `pdg` работает                  | `/opt/rizin-full`, копия ELF без релокаций `/tmp/opencode/libil2cpp_rz.so`                                                                          |
| Патч клиента, чит-меню, скины, одиночка, хостинг | не сделано                                       | план ниже                                                                                                                                           |

## Результаты промежуточного реверса (сводка)

### Клиент и сборка

- Package `com.axlebolt.standoff2`, versionCode 100, versionName 0.11.0, minSdk 16, targetSdk 26, релиз 2019-10-24.
- Unity 2019.2.6f1, IL2CPP без упаковки. `lib/arm64-v8a/libil2cpp.so` 44 475 624 байт SHA256 `5d0c660b68e0a47dc88be63ce2a1dc0e3e991935d5f4839979abcd0b233fdff3`; `global-metadata.dat` 8 704 692 байт SHA256 `edf7e1fc1bca8b2bf0301f4596956df06785483ed7d5afc40ef9b6f8da4c8309`.
- Рядом в архиве есть 0.11.0f2 (vc 101), 0.11.1 (vc 102), 0.12.0.

### RPC (Bolt API)

- Транспорт: plain TCP 2222; кадр 4 байта BE длины + тело; ping = кадр длины 1, pong `00 00 00 01 01`; признаков TLS/сжатия в 0.11.0 не найдено (`SendRequest`: protobuf `ToByteArray` -> `WrapHeader` -> `NetworkStream`).
- Тело: `RpcRequest { id, serviceName, methodName, params: repeated BinaryValue }`, ответ `ResponseMessage { rpcResponse { id, exception, return } | eventResponse { listenerName, eventName, params } }`.
- Примитивы в `BinaryValue` заворачиваются в `axlebolt.rpc.{String,StringArray,Integer,IntegerArray,Long,LongArray,Float,FloatArray,Double,DoubleArray,Boolean,BooleanArray,Byte,ByteArray,Enum}`; сообщения передаются сырыми protobuf-байтами.
- Wire-имена методов извлечены из атрибутов `[Rpc("...")]` (строки в `.rodata` генераторов атрибутов), например `HandshakeRemoteService.protoHandshake`, `GoogleAuthRemoteService.protoAuthSecured`, `TestAuthRemoteService.auth`, `PlayerRemoteService.getPlayer`, `GameSettingsRemoteService.getGameSettings`.
- RPC-хосты клиента: `ams01..ams10.boltgaming.io` (10 доменов) и 10 IP из `BoltUnityApi.DomainNames`/`Ips` (`45.32.235.217`, `209.250.248.185`, `209.250.242.154`, `45.32.233.204`, `45.76.43.92`, `95.179.139.110`, `95.179.176.188`, `78.141.221.140`, `45.32.184.190`, `95.179.145.122`); выбор случайный, порт 2222 (`0x8ae`). Домены/ипы — managed string literals в `global-metadata.dat` (можно патчить).
- В строках также есть `fra02.bolt.bolt-api.com` и `46.101.200.35` (назначение не подтверждено).

### Вход и профиль

- `BoltPlayerApi.Auth()`:
  - `TokenCredential` -> `TestAuthRemoteService.auth(gameId, gameVersion, platform, token)` -> ticket;
  - `GoogleCredential` -> `GoogleAuthRemoteService.protoAuthSecured(AuthGoogle{gameId,gameVersion,platform,authCode}, AppVerification{isRooted,apkHash,jsonForbiddenApps})` -> ticket;
  - `FacebookCredential` -> `FacebookAuthRemoteService.protoAuthSecured(AuthFacebook, AppVerification)` -> ticket;
  - `GameCenterCredential` -> `GameCenterAuthRemoteService.auth(...)` -> ticket.
- Затем `BoltPlayerApi.Handshake()` -> `HandshakeRemoteService.protoHandshake(Handshake{ticket})`.
- `AccountManager`: провайдеры в дампе только `GoogleCredentialProvider` (`SignIn` RVA `0xD09168`), `FacebookCredentialProvider`, `GameCenterCredentialProvider`; отдельного `TokenCredentialProvider` нет. Выбор хранится в PlayerPrefs `"CredentialPovider"` (опечатка оригинала) как `CredentialId` (None=0, Google=1, Facebook=2, GameCenter=3, Token=4). `GooglePlugin.SignIn` RVA `0xD093B8`.
- Вывод: на патченом APK без Play Games Google-вход, скорее всего, не пройдёт; для теста и релиза нужен обход через `TokenCredential`/`TestAuth` (Frida-хук на время тестов, затем бинарный патч `GoogleCredentialProvider.SignIn` или цепочки `AccountManager.SignIn`).
- `PlayerRemoteService.getPlayer` возвращает `Player{id,uid,name,avatarId,timeInGame,playerStatus,logoutDate,registrationDate,attributes}`; `setPlayerName`, `setPlayerAvatar`, `setOnlineStatus`, `setAwayStatus` и др. реализованы в прототипе.
- `PlayerStatsRemoteService.getStats` -> `Stats` (115 базовых статов, список в `server/so2/handlers.py`); `storeStats`, `getPlayerStats`, `getGlobalStats`, `resetAllStats`.
- `InventoryRemoteService.getPlayerInventory` -> `PlayerInventory{currencies, inventoryItems}`; `getInventoryItemDefinitions`, `getInventoryItemPropertyDefinitions`; в прототипе пока пустые списки предметов, валюты 101=10000, 102=1000.
- `StorageRemoteService`: `readAllFiles`, `readFile`, `writeFile`, `deleteFile`.
- Админ-аккаунт: в `server/so2/store.py` хранится один админ-игрок (`is_admin=true`, ник из `server/data/admin.json`). `tools/admin.py set-password <ник> <пароль>` пишет scrypt-хеш в `server/data/admin.json` (файл в `.gitignore`, пароль в коде/репозитории не хранится). Вход: `TestAuthRemoteService.auth(..., token)` с `token` = пароль или `<ник>:<пароль>`; далее обычный `protoHandshake`. Признак `is_admin` ставится в сессии и профиле; смена ника админа через `setPlayerName` игнорируется. Проверено на симулированном клиенте: вход по паролю и по `<ник>:<пароль>` даёт одного и того же игрока `DanyaVoredom`, неверный пароль создаёт обычного игрока.

### GameSettings и Photon

- `GameSettingsRemoteService.getGameSettings` -> `GameSetting[]`. Ключ `regions`: JSON `{"Servers":[{"Dns","Location","DisplayName","Ip","Online","Enabled"}]}` (парсится в `Regions.Wrapper`; `PhotonServer` поля: Dns +0x10, Location +0x18, DisplayName +0x20, Ip +0x28, Online +0x30, Enabled +0x31). Коды регионов: `prs, ams, msk, nyc, sfo, mia, spa, tok, alm, sgp, syd, jbg, test`.
- Ключ `ranked_client_matchmaking_config`: JSON `ServerMatchmakingConfig{SearchRange, CalibrationMathces, PlayerTTL, BanDurations, SearchRoomCreateInterval, SearchRoomSizeStep, SearchStepDelay, RequiredLevel}`.
- Photon: PUN 1.96 (`PhotonNetwork.versionPUN = "1.96"`), UDP, порт 5055, appId-кандидат `d93f4564c41d463ed3d3cd207594ee1b`. `MatchmakingManager.ConnectTo(PhotonServer)` -> `PhotonAsync.Connect(server.Dns, 5055, appId, ApplicationManager.Version)`.
- PhotonServerSettings из OBB (`artifacts/obb-0.11.0/assets/bin/Data/268df07c54c50406a849b701bf4acfae`): HostType=2 SelfHosted, Protocol=0 UDP, AppID пустой, ServerAddress `95.179.143.136`, ServerPort 5055, RpcList 47 имён. Рабочий адрес Photon берётся из `regions`, а не из ассета.
- Формат EG UDP, handshake Connect/VerifyConnect, Init/InitResponse, Protocol16 (GpType), операции PUN Lite и события описаны в `analysis/02-photon.md`; декомпилированный PUN 1.96 и его обвязка лежат в `/tmp/opencode/so2-research/pun196/` (использовать как спеку, ключевое переносить в analysis).

## План реализации недостающего

### 1. Photon-совместимый сервер (Python, UDP 5055)

- Пакет: Header 12 байт (peerId i16, flags u8, commandCount u8, time i32, challenge i32) + NCommand (type, channel, flags, reserved, size, reliableSeq + поля типа: Ack/Connect/VerifyConnect/Ping/Reliable/Unreliable/Fragment + payload).
- Payload: `[0xF3, msgType]` (Init=0, InitResponse=1, Operation=2, OperationResponse=3, Event=4, InternalOperationRequest=6, InternalOperationResponse=7); Init = 41 байт (proto 1.6, sdkId, clientVersion, 32-байтный appId).
- Надёжность: Ack на каждую reliable-команду (ackReliableSeq, ackSentTime = время из заголовка), ретрансмиссия неподтверждённых, sequence numbers по каналам, сборка фрагментов.
- Операции PUN Lite: Authenticate(230), JoinLobby(229), LeaveLobby(228), CreateRoom(227), JoinRoom(226), JoinRandomRoom(225), LeaveRoom(224), RaiseEvent(253), SetProperties(252), GetProperties(251), GetGameList, FindFriends(222); коды и параметры сверять с `pun196/pun/LoadbalancingPeer.cs` и `NetworkingPeer.cs`.
- Ролевая модель Master/Game: на master CreateRoom/JoinRoom/JoinRandomRoom возвращают `GameServerAddress`; клиент переподключается к Game-сессии, где создаётся комната, выдаётся actor number, список игроков, свойства, события Join/Leave/PropertiesChanged/MasterClientChanged и ретрансляция RaiseEvent (RPC `*ViaServer` и синхронизация). Референс логики: `/tmp/opencode/so2-research/Plugin.Photon` (GPL-3.0, экспериментальный, местами расходится с PUN 1.96 — сверять с декомпилированным клиентом).
- Проверка: сначала Python-клиент, затем C# тест на `Photon3Unity3D.dll` 1.96, затем реальный клиент.

### 2. Патч клиента

- RPC-хост: заменить 10 литералов доменов в `global-metadata.dat` (таблица `Il2CppStringLiteral` + `stringLiteralData`) на адрес своего сервера (например, LAN IP или localhost, если сервер на том же телефоне) либо патчить `BoltUnityApi.GetRandomDomain/GetRandomIp`.
- Photon-хост задаётся через `regions` в GameSettings, патч не нужен.
- Вход: обойти Google Play (`GoogleCredentialProvider.SignIn`/`GooglePlugin.SignIn` -> `TokenCredential`), чтобы клиент вызвал `TestAuthRemoteService.auth` на нашем сервере.
- Подпись APK (apksigner/zipalign из Android SDK), установка поверх/заново; OBB положить в `Android/obb/com.axlebolt.standoff2/`.
- Проверять целостность/лицензию (`CHECK_LICENSE`) и `AppVerification.apkHash`/`HackDetection` — серверные проверки в прототипе принимают всё; клиентские проверки при необходимости патчить.

### 3. Встроенное чит-меню

- Требование: меню внутри приватного клиента. Варианты: нативный injected lib + ImGui поверх Unity (как в `DanyStandoff2External`, но встроить в APK через патч `libmain.so`/загрузчика Activity), либо мод UI средствами самой игры. Решение и минимальный набор функций (ESP/аим/скины и т.п.) уточнить у пользователя.
- Нужно учесть, что на 0.11.0 оффсеты/сигнатуры отличаются от 1.1.0; дамп и rizin уже готовы для их поиска.

### 4. Все скины разблокированы

- Вариант A (серверный): `InventoryRemoteService.getPlayerInventory` + `getInventoryItemDefinitions`/`getInventoryItemPropertyDefinitions` выдают все предметы/скины; нужно собрать полный список definition ID и свойств (источники: клиентские ассеты/дамп, item id из OBB/кода, текущий маркет-дамп 1.2.0 как справка). Проверить, что клиент доверяет серверному инвентарю для отображения/экипировки скинов.
- Вариант B (клиентский): патч проверок владения/экипировки в `libil2cpp.so`; сложнее, зависит от логики `InventoryManager`.
- Начать с A: расширить `server/so2/handlers.py` и `store.py`.

### 5. Одиночка / free roam без игроков

- Цель: загрузка карты без других игроков и ботов, свободное перемещение.
- Варианты: (а) использовать тренировочный/офлайн-режим клиента, если он есть в 0.11.0 (проверить UI/классы Training, GameTesting, offline sandbox); (б) через свой Photon-сервер создать комнату с одним игроком и запустить матч без ботов, отключив условия старта (проверить `MatchmakingManager.Create/JoinOrCreateRoom`, `GameManager`, `SandboxFilter`); (в) отдельный серверный сценарий/режим.
- Требует исследования клиентской логики старта матча (в `analysis/dump-0.11.0/dump.cs` есть `GameTesting`, `Training`, `MatchmakingManager`, `GameManager`).

### 6. Хостинг на fold/j6

- RPC: TCP 2222; Photon: UDP 5055. Оба процесса Python (или один процесс с двумя сокетами).
- Проверить на `ssh fold`/`ssh j6`: наличие Python 3, доступность портов извне/в LAN, возможность держать процесс постоянно (tmux/nohup), проброс портов при необходимости.
- В `photon_host` и `regions` подставлять адрес хоста, доступный клиенту.

## Открытые вопросы к пользователю

- Какой минимальный набор функций встроенного чит-меню нужен в первую очередь (ESP, аим, вх, скины, скорость и т.п.)?
- Устраивает ли одиночный режим через свой Photon-сервер (комната на 1 игрока) или нужен именно офлайн-режим без сети?
- На каком устройстве/эмуляторе будет тестироваться клиент и можно ли включить wireless debugging/USB для adb?
