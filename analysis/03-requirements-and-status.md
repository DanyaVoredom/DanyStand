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

| Область                                          | Статус                                           | Доказательства/файлы                                                                                                                                   |
| ------------------------------------------------ | ------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------ |
| APK 0.11.0                                       | скачан, распакован                               | `artifacts/standoff2-0.11.0.apk`, SHA256 `3cecb1f5...`, `artifacts/apk-0.11.0/`                                                                        |
| OBB 0.11.0                                       | скачан, распакован (1013 МБ, 3443 файла)         | `artifacts/main.100.com.axlebolt.standoff2.obb`, SHA256 `c2bbb0da9301f5bc620638b884220f57d66f278e0ff3a660b0fb9b169733a1ad`, `artifacts/obb-0.11.0/`    |
| IL2CPP дамп                                      | готов (metadata 24.2, Unity 2019.2.6f1)          | `analysis/dump-0.11.0/{dump.cs,script.json,stringliteral.json,il2cpp.h}`                                                                               |
| Protobuf-схемы                                   | сгенерированы, компилируются                     | `server/proto/*.proto`, `server/proto_gen/*_pb2.py`, генератор `tools/gen_proto.py`                                                                    |
| RPC-каталог                                      | 32 сервиса, 191 метод с wire-именами             | `analysis/rpc-catalog.json`                                                                                                                            |
| RPC-прототип                                     | работает на симулированном клиенте               | `server/run.py`, `server/so2/*`, `tools/test_rpc_client.py`                                                                                            |
| Админ-аккаунт                                    | готов (локально, в git не входит)                | ник `DanyaVoredom`, scrypt-хеш пароля в `server/data/admin.json`, управление `tools/admin.py`, вход через TestAuth token = пароль или `<ник>:<пароль>` |
| Auth/handshake                                   | разобраны                                        | `analysis/01-protocol.md`                                                                                                                              |
| Photon/PUN 1.96                                  | протокол и операции разобраны, сервер не написан | `analysis/02-photon.md`, декомпиляция в `/tmp/opencode/so2-research/pun196/`                                                                           |
| rizin + rz-ghidra                                | собраны нативно, `pdg` работает                  | `/opt/rizin-full`, копия ELF без релокаций `/tmp/opencode/libil2cpp_rz.so`                                                                             |
| Патч клиента, чит-меню, скины, одиночка, хостинг | не сделано                                       | план ниже                                                                                                                                              |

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

## 2026-12-22: вход по нику/паролю, переделка Frida-скрипта

- Причина падения `BoltPlayerApi.SignIn` при вызове через Frida `NativeFunction` с Android main thread: IL2CPP-метод кидает managed-исключение (неинициализированный `BoltPlayerApi.Instance`/ошибка в Connect/Auth), а выход исключения наружу через NativeFunction без managed-кадра выглядит как `Error: access violation accessing 0x10`. Прямой вызов `BoltPlayerApi.SignIn`/`SignInAsync` в обход игрового flow также не выполняет переход UI/загрузку, который делает `BoltManager.OnAccountSignIn`.
- Дополнительно: старый хук `GoogleCredentialProvider.SignIn` (0xD09168) не вызывал базовый `CredentialProvider.SignIn` (0xD07D64), поэтому `CredentialProvider._callback` (offset +0x18) оставался null и `CallbackCoroutine` не мог доставить результат.
- Новый `client/frida/so2_gadget.js`: при загрузке libil2cpp находит `Axlebolt.Bolt.Auth.TokenCredential` и через `Interceptor.replace` подменяет `GoogleCredentialProvider.SignIn` (0xD09168): вызывает базовый `CredentialProvider.SignIn` (0xD07D64) для сохранения callback, затем `CredentialResult.Success(TokenCredential("nick:pass"))` (0xD081B8) и `CredentialProvider.Callback` (0xD07DFC). После ввода ника/пароля в нативном AlertDialog скрипт ставит `Interceptor.attach` на `UnityEngine.Time.get_deltaTime` (0x1C9EF08), чтобы на Unity main thread вызвать `BoltManager.Instance` (0xD0A01C) -> `AccountManager` (+0x40) -> обработчик клика Google `AccountManager.<Init>b__8_4(CredentialId=1)` (0xD07820). Игра сама показывает прогресс, вызывает `BoltPlayerApi.SignInAsync`, `Connect`/`Auth`/`Handshake` и переходит в главное меню на Unity main thread.
- Сборка: бандл esbuild из `/tmp/opencode/frida-build2` (frida-java-bridge 7.1.0), merged APK `artifacts/patched/standoff2-0.11.0-private.apk` (66 499 703 Б, подписан `danystand`), установлен через `pm install -r` без запуска игры; копия в `/sdcard/DanyStand/standoff2-0.11.0-private.apk`.
- Сервер RPC/Photon запущен локально (`python3 -u run.py --host 0.0.0.0 --port 2222 --photon-bind 0.0.0.0 --photon-port 5055 --photon-host 127.0.0.1`), порт 2222 слушается. Ручной тест за пользователем: в диалоге ввести ник/пароль (например `DanyaVoredom` / пароль админа или новый ник для авторегистрации), нажать «Войти / Регистрация»; при ошибке смотреть `/data/data/com.danystand.standoff2/files/so2g.log` и `/tmp/opencode/so2-full.log`.

## 2026-12-22: фиксы кейсов, клана, чатов, счётчика предметов, старта матча

- Кейсы: синтетические ID 10001..10025 заменены на реальные `InventoryId` (11001, 12001, 13001, 32001, 15006 и т.д. по коллекциям 2/4/6/8/9), иначе `InventoryManager.GetSkinDefinition` не находил определение и `GetRandomItems`/`PlayIdle` падал с `Index was outside the bounds of the array` до RPC. Старые предметы 10001..10025 мигрируются в `_ensure_dev_setup`; Fable case/box (304/404) теперь collection 9.
- Клан: `getRoles` отдаёт permissions (proto 0..9 -> внутренние 1..10), лидер/со-лидер получают все права, включая ChangeClanSettings и UpgradeClanMembersCount; `getClanSettings` initial=5, limit=100, cost=500. Без permissions кнопки настроек были некликабельны.
- Клан-чат: `sendClanChatMessage` сохраняет `ClanUserMessage` в `clans[cid].chat_messages` и рассылает `ClanMessagesRemoteEventListener/onIncomingClanChatMessage`; `getClanChatMessages`/`getClanMessages` отдают историю.
- Глобальный чат: GameSettings `global_chat_rooms_count=1` (intValue) чтобы `GlobalChatTabController.GetTopic()` не был null; добавлены `FriendsRemoteService.getPlayerFriendById`/`getPlayerById`/`getOnlineStatus` для резолва отправителя.
- Счётчик предметов: в `level7` у `ScrollView` (MonoBehaviour path_id 2591, raw offset 284408) поле `_counterText` (offset 68) было null, поэтому UI показывал дефолтный текст сцены `ITEMS: 100`. Пропатчен OBB (entry `assets/bin/Data/level7`, CRC `0x7b438d8c`): PPtr `_counterText` -> MonoBehaviour 2545 (`ItemsCountText`), zlib level 9 memLevel 6 + padding до исходного compressed_size. Итоговый OBB: `artifacts/main.100.com.danystand.standoff2.obb`, SHA256 `d264436dcb896fa12f0f13dc1c5fcb92f4abc8799d37abe9b4ef671880cd822c`; установлен на устройство. `getMarketplaceSettings` теперь enabled=true.
- Матч: Photon-сервер через 1 с добивает комнату filler-актором, потому что клиент после CreateRoom вызывает `MatchmakingManager.WaitOtherPlayers` и ждёт 3-9 с `PhotonNetwork.playerList.Length > 1`, затем отменяет матч и отключается. При входе реального игрока filler удаляется и рассылается Leave; capacity/JoinRandom считают только реальных акторов.

- По логу реального клиента 05:03-05:05: открытие Origin Box и Fable Case дошло до `exchangeInventoryItems` (`RECIPE_401`, `RECIPE_304`), но `int[]` приходит в `BinaryValue.one` как `IntegerArray` (`0a0106`), поэтому сервер не видел input ids и не удалял предмет; исправлен парсер `IntegerArray` + fallback. `buyInventoryItem` с `toManyItems=true` теперь создаёт отдельные предметы (клиент удаляет предмет по id целиком). `EXCHANGE_GOLD` теперь меняет 10 gold (102) на 100 coins (101) и возвращает `ExchangeResult.currencies`; раньше уходил в ветку кейса и выдавал скин. Добавлены пустые ответы Marketplace (`getPlayerClosedRequests` и др.), убран спам UNHANDLED. Состояние store починено: 49 отдельных Fable Case, лишний скин от EXCHANGE_GOLD удалён.

## 2026-12-22: все скины, чит-меню, free roam/дуэли, деплой на VPS

- Photon: `_op_raise_event` пропускает акторов без сессии (filler с `session=None` больше не вызывает `AttributeError`), при первом событии реального игрока filler снимается (`fake_allowed=False`) и клиенту отправляется Leave; высокочастотные op 252/253 логируются на DEBUG. Filler получает номер `max(actors)+1`, чтобы не становиться master client при выходе первого игрока. `MAX_PENDING_TRIES` увеличен с 12 до 40 (20 с на ретрансмит для мобильной сети). `_op_join_random` учитывает `LobbyName` (param 213) и SQL-фильтр (param 245): разбираются условия `KEY="val"`, `KEY IN (...)`, `KEY>=/<=/>/<` по `extra_props` комнаты (C0=gameMode, C1=level, C3=sandbox). Проверено 4 игроками в одной комнате: actor 1..4, ретрансляция RaiseEvent, Leave.
- RPC: реализован `InventoryRemoteService.setInventoryItemsProperties` (сохранение `InventoryItemProperties[]` в item.properties, возврат свойств в `getPlayerInventory`). Исправлены лобби: `_find_lobby_of_player` выбирает лобби с максимальным `create_date`, новая лобби отцепляет игрока от старых, `leaveLobby` проходит по всем лобби игрока и сохраняет store (удаление пустых больше не теряется). Проверено создание/список/join/leave двух клиентов, доставка событий `onLobbyDataChanged`, `onNewPlayerJoinedLobby`, `onLobbyPhotonGameChanged`, `onLobbyJoinableChanged`, `onLobbyChatMessage`, `onLobbyOwnerChanged`.
- Скины: из OBB извлечены все реальные `SkinDefinition` (116) и `StatTrackSkinDefinition` (48) ассетов, каталог в `server/so2/skins.py` (164 ID; id/weapon/collection/rarity). `getInventoryItemDefinitions` отдаёт 164 скина + 4 кейса + 4 бокса = 172 определения; при входе (`_ticket_for`) и для админа выдаются все недостающие скины. 11 ID из enum без OBB-ассетов (11003, 11004, 41602, 41604, 43501, 45201, 46004, 46005, 51005, 72001, 72005) мигрируются алиасами в `_grant_all_skins`, чтобы клиент не искал отсутствующее определение. Store очищен: только `dev` (DanyaVoredom), клан `c_dev`, пустые лобби, 164 уникальных скина + 54 кейса/бокса.
- Встроенное чит-меню: добавлено в `client/frida/so2_gadget.js` (пересобран бандл 537 416 Б, md5 `14b74ee59b786e14a593de16a31947fe`, встроен в APK). Открывается удержанием трёх пальцев ~0.9 с (хук `MessagingUnityPlayerActivity.dispatchTouchEvent` в Frida, без внешнего оверлея), показывает нативный `AlertDialog` с `LinearLayout` и `CheckBox` (опрос `isChecked()` каждые 200 мс): бесконечные патроны (`GunController.ExecuteCommands` 0xD747A0 ставит InfinityAmmo 0xF0; `get_MagazineCapacity` 0xD746F8 возвращает 30), без отдачи/разброса (`GetRelativeDispertion` 0xD7731C обнуляет поля `RecoilData` +0x10..+0x20), ускорение времени x2 (`UnityEngine.Time.set_timeScale` 0x1C9EFD8 через frame hook `BoltUnityBridge.Update` 0x1D5D6E0), заморозка таймера матча (`TimeBasedGameState.CheckExit` 0xCE9C88 -> false при Duration > 30 с). Хуки ставятся лениво при включении соответствующего пункта. После подтверждения авторизации показывается Toast-подсказка. UI и хуки не запускались на устройстве по требованию пользователя (тестирует он).
- Free roam: отдельный режим в клиенте не нужен - DeathMatch без других игроков (в 0.11.0 нет ботов в PvP-режимах, filler только запускает матч и удаляется), для бесконечного времени включить заморозку таймера в чит-меню.
- Дуэли 1v1/2v2: клиентские константы `LobbyUtility.PublicLobbyMaxMembers=5`, `PrivateLobbyMaxMembers=10`; приватное/дружеское лобби с 2 или 4 игроками + выбранный режим (DeathMatch/Defuse/SniperDuel) стартует через `setLobbyPhotonGame` и `JoinGame`; сервер допускает до 10 акторов. Другие игроки входят через тот же диалог логина (авторегистрация нового ника).
- Деплой: `ssh vpsru` (Debian 13, x86_64, публичный IP 185.105.117.230). Установлен `/opt/danystand` (server code + data), venv `/opt/danystand/venv` (protobuf 7.37.1), systemd `danystand.service`. RPC слушает `185.105.117.230:2222` (на 127.0.0.1:2222 на VPS уже висит sshd-session пользователя phone, поэтому bind только на публичный IP), Photon UDP `0.0.0.0:5055` с advertise `185.105.117.230:5055`; `GameSettings.regions` отдаёт публичный IP. Проверено с телефона по публичному IP: RPC auth/handshake/getPlayer/getGameSettings/inventory/defs, Photon 2P и 4P, лобби-события. Деплой-скрипт: `python3 scripts/deploy_vps.py --public-ip 185.105.117.230` (данные только с `--with-data`).
- APK: `artifacts/patched/standoff2-0.11.0-private.apk` (66 503 799 Б, SHA256 `fc8f2f996c14c968df9150b6cf7c336576270e9899c16dfdfcd52d1e4486d676`, подписан `danystand`), metadata RPC-хост `185.105.117.230`, libfrida-gadget.script.so md5 `7b2d4b0d978929dc12b5ae1b48bf0cf0`. Установлен через `pm install -r` (копия в `/sdcard/DanyStand/standoff2-0.11.0-private.apk`). OBB без изменений: SHA256 `d264436dcb896fa12f0f13dc1c5fcb92f4abc8799d37abe9b4ef671880cd822c`.
- 2026-12-22: исправление краша при открытии чит-меню. Причина: `openCheatMenu` вызывался синхронно из хука `dispatchTouchEvent` и сразу ставил все нативные хуки, а диалог использовал `Java.array`/`setMultiChoiceItems`/`getCheckedItemPositions`; на реальном запуске после `cheat native hooks installed` процесс падал SIGSEGV (fault addr 0x10, main thread) до `cheat menu shown`. Теперь меню открывается только после удержания 3 пальцев 0.9 с через таймер (не на каждое касание), строится на `LinearLayout`+`CheckBox` (как рабочий диалог логина), нативные хуки ставятся лениво только при включении опции; в `so2g.log` добавлены базовые адреса модулей и шаги меню. Попутно подтверждено по логу: `BoltUnityApi.Init` выставлял Dns=127.0.0.1/Ip=95.179.145.122, скрипт переопределяет оба на 185.105.117.230, авторизация и тикет проходят.
- Осталось подтвердить пользователем в UI: работу чит-меню (жест, диалог, эффекты), отображение всех 164 скинов, старт матча из лобби после фикса stale-лобби, заморозку таймера, дуэли с 2/4 игроками.

## 2026-12-22: удаление чит-меню, фикс обычных и лобби-боёв

- Чит-меню полностью удалено из `client/frida/so2_gadget.js` по требованию пользователя: убраны touch-hook `dispatchTouchEvent`, меню `AlertDialog`/`CheckBox`, нативные хуки, `timeScale` и Toast-подсказка. В APK остались только вход/авто-вход через Frida и принудительная подстановка RPC-хоста `185.105.117.230`. Новый APK: SHA256 `fc8f2f996c14c968df9150b6cf7c336576270e9899c16dfdfcd52d1e4486d676`, script md5 `7b2d4b0d978929dc12b5ae1b48bf0cf0`; установлен через `pm install -r`.
- Обычные бои (бесконечный поиск/нестарт): в Photon-сервере роль сессии определялась глобальным `pending_game_users`; после успешного `JoinRandom` новая master-сессия того же игрока ложно считалась game, её `op 225` отклонялся, а `op 227` создавал комнату без опций и сразу терял соединение. Плюс старая комната с filler из прошлого запуска не удалялась, т.к. сессии в комнате не таймаутились, и повторный `JoinRandom` находил её с `fake_allowed=false` (filler больше не добавлялся). Исправлено: роль определяется по параметрам каждой операции (`249/250/248/191/241/239` -> game, иначе master), `pending_game_users` удалён; `SESSION_TIMEOUT=30с` действует и для сессий в комнате; при rejoin актор перепривязывается к новой сессии, старые комнаты пользователя очищаются. Проверено локально: master JoinRandom(no match) -> master CreateGame -> game CreateGame с опциями -> filler -> JoinRandom находит комнату -> второй игрок JoinGame.
- Лобби-бои (кнопка Play ничего не делает): в `_player_msg` для членов лобби не заполнялся `PlayerStatus.playInGame`, из-за чего `LobbyController.ValidateVersionsCompatibility` не проходил/падал до запуска поиска. Теперь `_lobby_proto`, `onNewPlayerJoinedLobby`, `getLobbyMembers`, `getLobbyOwner` отдают `PlayInGame(gameCode="standoff2", gameVersion="0.11.0", lobbyId=...)`. Добавлено логирование `lobby event ...`. Проверено локально: события `onLobbyDataChanged`/`onLobbyJoinableChanged` доставляются, `playInGame` в лобби присутствует.
- Сервер задеплоен на VPS (`scripts/deploy_vps.py --public-ip 185.105.117.230`), сервис перезапущен, комнаты в памяти очищены.

## 2026-12-22: мультиверсионный сервер и клиенты

- Версии и пакеты: 0.11.0 -> `com.danystand.v0_11_0` (`DanyStand 0.11.0`, versionCode 100), 0.10.11 -> `com.danystand.v0_10_11` (85), 0.12.0 -> `com.danystand.v0_12_0` (130), 0.15.6 -> `com.danystand.v0_15_6` (300), 0.26.0 -> `com.danystand.v0_26_0` (3132). OBB: `main.<versionCode>.<package>.obb`.
- Сервер: общий SQLite `accounts.sqlite3` (аккаунты, пароли, админы) + изолированные JSON-store/лобби/кланы/чаты/инвентарь/статистика на версию; `VersionRouter` определяет версию по auth-сообщению, тикету `t_<version>_<hex>` или имени метода. Общие RPC 2222/TCP и Photon 5055/UDP, версии 0.10.11/0.12.0/0.15.6/0.26.0 в одном процессе. Схемы: `server/proto_versions/<ver>/`, pb2 `server/proto_gen/v0_*`. Проверено синтетически для 4 версий: auth/handshake/player/inventory/settings/stats/storage, общий логин с изолированным storage, изоляция Photon-комнат по версии.
- 0.11.0: собран и установлен APK `artifacts/patched/standoff2-0.11.0-danystand-v0_11_0.apk` (SHA256 `161d931a59bcb4661dd90048546c8be5d2f25421ebb6d32bc573645c25ab2b6f`, подписан `danystand`); старый `com.danystand.standoff2` оставлен. Данные перенесены в новый uid (`shared_prefs` переименованы, `files/danystand_credentials.txt`, `/sdcard/Android/data`), OBB скопирован как `main.100.com.danystand.v0_11_0.obb`. Перед миграцией: бэкапы в `/sdcard/DanyStand/backup/pre-multiversion-20261222/` и `artifacts/backups/pre-multiversion-20261222/`.
- Дампы и схемы остальных версий сделаны на fold: 0.10.11 (metadata 23, ARM32), 0.12.0 (24.2), 0.15.6 (24.4/24.5), 0.26.0 (29). 0.10.11 без arm64 (только armeabi-v7a/x86) - нужен 32-битный Frida gadget.
- 0.15.6 matchmaking: RPC `start(MatchmakingRequest)/confirm/cancel`; имена событий по heap метаданных: listener `IMatchmakingRemoteListener`, события `OnMatchmakingProgress`, `OnMatchmakingDone`, `OnPlayersConfirmed`, `OnMatchmakingFail`; обработчик исправлен. Финализация схемы MatchGroup и поведение клиента ещё не проверены.
- 0.26.0: имена сервисов/методов читаемы в атрибутах (`CFFEEDECFEEDDAC`/`AHHCEDCHHDBBBFD`), 60 сервисов/314 методов; номера полей сообщений сохранились (`public const int ... = N`). Генератор `tools/gen_proto_026.py` даёт компилируемую схему `server/proto_versions/0.26.0/bolt_0_26_0.proto`; детали в `analysis/0.26-protocol.md`. Oneof, шифрование payload и auth-flow не разобраны.
- VPS задеплоен с мультиверсионным сервером (включая принудительную тренировочную комнату для одиночного DeathMatch); `danystand.service` active. Lobby/DM комнаты с лобби не затрагиваются.
- Не подтверждено пользователем в UI: запуск нового 0.11 APK, вход, боты/статуи/тренировка, обычные и лобби-бои, дуэли, скины. Остальные APK не собраны/не установлены: крупные артефакты лежат на fold, а копирование больших файлов на телефон запрещено - путь доставки не решён.

## 2026-12-22: хендофф для продолжения в новой сессии

- Ограничение по трафику снято пользователем ("я дома, можешь юзать интернет"), поэтому доставка крупных файлов больше не блокер.
- Исходники версий качаются на телефон из archive.org в `/mnt/sdcard/DanyStand/sources/<ver>/` скриптом `scripts/fetch_sources.sh` (resumable). Ожидаемые OBB MD5: 0.10.11 `e7ff3905c806a823e06a91fc98e9e9db`, 0.12.0 `c7e5846a0c78798b730b01952a654f39`, 0.15.6 `a5b2d2bd324f7630d9248f7d0d0dd75a`, 0.26.0 `b50430046b808b513384a0fcdccfb9a7`. Состояние на момент закрытия: 0.12.0 APK+OBB полные (OBB MD5 сверен); 0.15.6 APK полный (подпись Axlebolt сверена), OBB отсутствует (был скачан полностью, но исчез с диска - перекачать); 0.10.11 APK полный (подпись сверена), OBB частичный 336441344/475773412; 0.26.0 APK частичный 40431616/95525764, OBB не начат. Фоновый процесс докачки завершён, ничего не качается.
- Установлено рядом (старый `com.danystand.standoff2` и официальный 1.2.0 не тронуты): `com.danystand.v0_11_0` (0.11.0, данные перенесены, OBB `main.100.com.danystand.v0_11_0.obb`), `com.danystand.v0_12_0` (0.12.0, OBB `main.130.com.danystand.v0_12_0.obb`), `com.danystand.v0_15_6` (0.15.6, APK установлен; OBB нужно докачать, разложить как `main.300.com.danystand.v0_15_6.obb`, uid 10328, группа 1079, chmod 2770). Подписанные APK лежат в `/sdcard/DanyStand/build/`.
- Пайплайн клиента (все шаги проверены на 0.12.0/0.15.6): дамп `tools/dump_apk.py`; конфиг входа `tools/gen_client_cfg.py` (RVA из script.json, смещения полей из dump.cs; `--ptr-size 4` для 32-битного 0.10.11); бандл `scripts/build_frida_script.py`; `apktool d/b` (для 0.15.6 понадобился aapt2 и переименование `$`-ресурсов AppLovin; для уникальности между пакетами переименован authority FacebookContentProvider); слияние `scripts/merge_client_apk.py` (resources.arsc обязан быть STORED для targetSdk 30, `--domains` для fra01..fra20.boltgaming.io/fra02.bolt.bolt-api.com/fra01.matchmaking.boltgaming.io); `zipalign -p -f 4`; подпись Termux `apksigner`.
- 0.10.11: только armeabi-v7a/x86 (arm64 нет), телефон поддерживает 32-бит; нужен arm-gadget `/tmp/opencode/frida-gadget-arm.so` (17.32.1) и 32-битные смещения IL2CPP. APK/OBB ещё не скачаны.
- 0.26.0: APK/OBB ещё не скачаны. Схема извлечена на fold: `tools/gen_proto_026.py` -> `server/proto_versions/0.26.0/{bolt_0_26_0.proto,services.json}`; 60 сервисов/314 методов, имена сервисов/методов читаемы в атрибутах, oneof восстанавливается по свойствам. Не разобраны: `BCBCCGEEFEEDGAC` (13-полевой param/envelope-wrapper), шифрование payload `encryptedAuth`/`encryptedHandshake`, auth-flow, обфусцированные имена классов для Frida. Дамп 0.26.0 (`dump.cs`, `script.json`, `stringliteral.json`, `il2cpp.h`) остался на fold в `~/so2-work/0.26.0/out/`; копирование на телефон не удалось - повторить `ssh foldext 'cd ~/so2-work/0.26.0/out && tar cf - ...' | tar xf - -C analysis/dump-0.26.0`.
- 0.15.6 matchmaking: события клиента - listener `IMatchmakingRemoteListener`, `OnMatchmakingProgress`, `OnMatchmakingDone`, `OnPlayersConfirmed`, `OnMatchmakingFail` (имена из heap метаданных); в `server/so2/handlers.py` обработчик уже использует эти имена. Спорные места: тип `Group` в `MatchGroup` (в дампе два класса Group - с players=1 и с id/name/avatarId/players=4) и финальная схема `MatchGroup`; проверить при тесте клиента.
- Сервер: мультиверсионный код задеплоен на VPS (`185.105.117.230`, `danystand.service`), включая `_force_solo_training`; репозиторий запушен (main). Локальный `server/data/players.json` и VPS store сохранены.
- Следующие шаги в новой сессии: дождаться/проверить скачивание, разложить OBB 0.15.6, собрать клиенты 0.10.11 и 0.26.0 (0.26 - после разбора envelope/шифрования), проверить входы на устройстве (пользователь), обновить `server/so2` адаптеры при замечаниях.

## 2026-12-22: 0.10.11 и 0.15.6 клиенты собраны, OBB разложены, полный дамп 0.26.0

- 0.15.6: OBB `main.300.com.axlebolt.standoff2.obb` (840 653 020 Б, MD5 `a5b2d2bd324f7630d9248f7d0d0dd75a`) разложен как `/sdcard/Android/obb/com.danystand.v0_15_6/main.300.com.danystand.v0_15_6.obb` (uid 10328:1079, 2770). APK `v0_15_6-signed.apk` SHA256 `2b769752d1a24f757fb80f6385bdd72132bcd521fc4ed059066d001bcfe86ab6`.
- 0.10.11: дамп `analysis/dump-0.10.11/` (metadata 23, armeabi-v7a, TypeDefIndex и RVA 32-битные). В 0.10.11 нет `BoltPlayerApi`: `BoltApi` содержит `Instance`, `Ip` (+0x34), `Dns` (+0x38), `_ticket` (+0x28); `BoltManager._accountManager` +0x20; `BoltUnityBridge.Update` = `Axlebolt.Bolt.Unity.BoltUnityApi.BoltUnityBridge$$Update` 0x149D878. `tools/gen_client_cfg.py` дополнен overrides для 0.10.11 (`boltPlayerApiInstance` = `BoltApi$$get_Instance` 0x1698690) и fallback полей `BoltPlayerApi` -> `BoltApi`; в `client/frida/so2_gadget.js` длина строки тикета считается как `2 * ptrSize` (для 32-битного IL2CPP). Конфиг `client/frida/configs/0.10.11.json` (ptrSize 4, bots false).
- 0.10.11 APK: собран с 32-битным gadget `/tmp/opencode/frida-gadget-arm.so` (armeabi-v7a), frida-скрипт 549 303 Б (md5 `0bec1f30e386293843b851c65df8de47`), RPC-хост в metadata заменён с `ams01..ams06.boltgaming.io` + `fra02.bolt.bolt-api.com` на `185.105.117.230`; authority FacebookContentProvider переименован в `...752573801798020.ds1011`. `artifacts`-копия: `/sdcard/DanyStand/build/v0_10_11-signed.apk`, SHA256 `3663585c358fe0799bbc89a3320bb7590c7e9e02a7865c18e1128ce196e03087`; установлен как `com.danystand.v0_10_11` (versionCode 85).
- 0.10.11 OBB: `main.85.com.axlebolt.standoff2.obb` (475 773 412 Б, MD5 `e7ff3905c806a823e06a91fc98e9e9db`) разложен как `/sdcard/Android/obb/com.danystand.v0_10_11/main.85.com.danystand.v0_10_11.obb` (uid 10329:1079, 2770). OBB 0.15.6 и 0.10.11 скачаны параллельным ranged-загрузчиком из-за медленного одиночного соединения archive.org.
- 0.26.0: APK (`standoff2-0.26.0.apk`, 95 525 764 Б, MD5 `48e513e84a13b1e1ac85e68d2cdd14b6`) скачан; полный дамп снят локально в `analysis/dump-0.26.0/` (dump.cs 30.8 МБ, script.json 81 МБ, il2cpp.h, stringliteral.json), бинарники в `/tmp/opencode/026/bin/`. OBB 0.26.0 (1 937 929 643 Б) качается в фоне. Начата расшифровка RpcSupport-протокола (`analysis/0.26-protocol.md`).
- 0.26.0 OBB: `main.3132.com.axlebolt.standoff2.obb` (1 937 929 643 Б, MD5 `b50430046b808b513384a0fcdccfb9a7`) скачан параллельным загрузчиком и перенесён в `/sdcard/Android/obb/com.danystand.v0_26_0/main.3132.com.danystand.v0_26_0.obb` (chown на uid пакета сделать после установки APK).
