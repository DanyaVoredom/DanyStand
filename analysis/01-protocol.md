# Протокол 0.11.0 (по дампу IL2CPP)

Источники: `analysis/dump-0.11.0/dump.cs`, `analysis/dump-0.11.0/stringliteral.json`, дизассемблирование `lib/arm64-v8a/libil2cpp.so`, сгенерированные `server/proto/*.proto`, `analysis/rpc-catalog.json`.

## Транспорт

- TCP, порт 2222 (`0x8ae`), plain TCP без TLS (`ClientService.Connect(string host, int port)` вызывает `TcpClient`; в строках клиента нет ключей/IV пользовательского шифрования).
- Формат кадра: 4 байта big-endian длины + тело. Ping: длина 1 (байт `0x01`?), Pong: `00 00 00 01 01` (подтверждено по crystal-server 0.12.0 и старому StandRise; в 0.11.0 `ClientService.SendPing/ReceivePong`).
- Тело запроса: `axlebolt.rpc.RpcRequest { id, serviceName, methodName, params: repeated BinaryValue }`.
- Тело ответа/события: `axlebolt.rpc.ResponseMessage { rpcResponse { id, exception, return: BinaryValue } | eventResponse { listenerName, eventName, params } }`.
- `BinaryValue { isNull, array: repeated bytes, one: bytes }`: примитивы упаковываются в wrapper-сообщения (`String`, `Integer`, `Long`, `Float`, `Double`, `Boolean`, `ByteArray`, `Enum` и их массивы `*Array`), сообщения передаются сырыми protobuf-байтами.
- Wire-имена методов отличаются от C# имён и лежат в `.rodata` как аргументы `[Rpc("...")]`; извлечены все 191 метод (см. `analysis/rpc-catalog.json`, поля `service`, `wire_service`, `method`, `wire_method`, `params`, `return`).

## Адреса и серверы

- RPC-хосты в `BoltUnityApi.DomainNames` / `Ips` (по 10 штук, выбирается случайно):
  - `ams01.boltgaming.io` .. `ams10.boltgaming.io`
  - IP: `45.32.235.217`, `209.250.248.185`, `209.250.242.154`, `45.32.233.204`, `45.76.43.92`, `95.179.139.110`, `95.179.176.188`, `78.141.221.140`, `45.32.184.190`, `95.179.145.122`
- В строках также есть `fra02.bolt.bolt-api.com` и `46.101.200.35` (назначение уточняется).
- Photon: клиент использует PUN/Photon3Unity3D; `GameSettings` содержит ключи `regions` (JSON вида `{"Servers":[{"Location","DisplayName","Dns","Ip","Enabled","Online"}]}`) и `ranked_client_matchmaking_config` (JSON `ServerMatchmakingConfig`). Матчи/лобби идут через Photon.

## RPC-сервисы (32, 191 метод)

Ключевые (C# метод -> wire):

- `HandshakeRemoteService`: `Handshake(Handshake)` -> `protoHandshake`; `Handshake(string ticket)` -> `handshake`; `Logout` -> `logout`.
- `GoogleAuthRemoteService`: `Auth(AuthGoogle, AppVerification)` -> `protoAuthSecured`; `Auth(AuthGoogle)` -> `protoAuth`; `Auth(gameId, gameVersion, platform, authCode)` -> `auth`. Возврат: строка-тикет.
- `TestAuthRemoteService.Auth(gameId, gameVersion, platform, token)` -> `auth` (dev-авторизация).
- `PlayerRemoteService`: `GetCurrentPlayer` -> `getPlayer`, `SetPlayerName` -> `setPlayerName`, `SetPlayerAvatar` -> `setPlayerAvatar`, `SetPlayerFirebaseToken` -> `setPlayerFirebaseToken`, `SetOnlineStatus` -> `setOnlineStatus`, `SetAwayStatus` -> `setAwayStatus`, `BanMe` -> `banMe`.
- `GameSettingsRemoteService`: `GetGameSettings` -> `getGameSettings`, `UpdateGameSettings` -> `updateGameSettings`, `DeleteGameSettings` -> `deleteGameSettings` (и аналогичные Player/GameServer-варианты).
- `PlayerStatsRemoteService` (`getStats`, `storeStats`, `getPlayerStats`, `getGlobalStats`, `resetAllStats`), `InventoryRemoteService` (`getPlayerInventory`, `getInventoryItemDefinitions`, `getInventoryItemPropertyDefinitions` и др.), `StorageRemoteService` (`readAllFiles`, `writeFile`, `readFile`, `deleteFile`), `MatchmakingRemoteService` (33 метода лобби/серверов), `MarketplaceRemoteService` (13), `FriendsRemoteService` (16), `ClanRemoteService` (36), `ChatRemoteService` (12), и др.
- В protobuf-схемах 0.11.0: `AuthGoogle` без поля Locale (в 0.12.0 добавлен `locale=5`), `AppVerification { isRooted, apkHash, jsonForbiddenApps }`, `HackDetection { apkHash, isRooted, json, modDate }`.
- События (сервер -> клиент) описываются `EventListener`-атрибутами; имена listener/event ещё не извлечены в каталог.

## Артефакты

- `server/proto/axlebolt_rpc.proto`, `server/proto/axlebolt_bolt.proto` (114 сообщений, enum-значения с префиксом имени enum).
- `server/proto_gen/axlebolt_*_pb2.py` (Python, protobuf 7.37.1).
- `analysis/rpc-catalog.json` - все 191 методы с wire-именами, параметрами и возвратами.
- `tools/gen_proto.py` - генератор из `dump.cs` + ELF (Capstone).
- `tools/a64dis.py` - дизассемблер функций по RVA.

## Открытые вопросы

- Точный сценарий входа в 0.11.0: какой сервис вызывает клиент (Google Play Games / TestAuth / Token), как формируется ticket и что ждёт `protoHandshake`.
- Формат `regions` и прочих GameSettings, которые реально запрашивает 0.11.0 (какие ключи).
- Photon: адреса/порт Master/Game серверов, appId, логика лобби и матча; нужен ли собственный Photon Server.
- Патч клиента для смены хоста RPC и Photon.

## Уточнения (сессия 2)

- Вход в клиенте 0.11.0: `BoltPlayerApi.Auth()` выбирает сервис по типу `ICredential`:
  - `TokenCredential` -> `TestAuthRemoteService.auth(gameId, gameVersion, platform, token)` (wire `auth`);
  - `GoogleCredential` -> `GoogleAuthRemoteService.protoAuthSecured(AuthGoogle, AppVerification)` (wire `protoAuthSecured`);
  - `GameCenterCredential` -> `GameCenterAuthRemoteService.auth(...)`;
  - `FacebookCredential` -> `FacebookAuthRemoteService.protoAuthSecured(AuthFacebook, AppVerification)`.
  - Все возвращают строку-тикет. Затем `BoltPlayerApi.Handshake()` шлёт `HandshakeRemoteService.protoHandshake(Handshake{ticket})` (wire `protoHandshake`).
- `AccountManager` (в `Axlebolt.Standoff.Main.Account`): провайдеры `GoogleCredentialProvider`, `FacebookCredentialProvider`, `GameCenterCredentialProvider`; выбор хранится в PlayerPrefs `"CredentialPovider"` (опечатка в оригинале) как `CredentialId` (None=0, Google=1, Facebook=2, GameCenter=3, Token=4). Отдельного Token-провайдера в сцене нет; `TokenCredential` используется напрямую.
- `GoogleCredentialProvider.SignIn` RVA `0xD09168`; `GooglePlugin.SignIn` RVA `0xD093B8`. Для тестов без Play Games можно хукать/патчить этот путь, чтобы вернуть `TokenCredential`.
- Photon: `MatchmakingManager.ConnectTo(PhotonServer server)` вызывает `PhotonAsync.Connect(server.Dns, 5055, appId, ApplicationManager.Version)`; `PhotonAsync.Connect` -> PUN `PhotonNetwork.ConnectToMaster`. Порт 5055 (`0x13bf`). AppId-литерал кандидат: `d93f4564c41d463ed3d3cd207594ee1b` (32 hex, строка 10057 в stringliteral).
- `Regions.ParseBoltSettings()` читает `BoltSettingsService.GetSetting("regions")`, парсит JSON в `Regions.Wrapper { PhotonServer[] Servers }`; `PhotonServer { Dns=0x10, Location=0x18, DisplayName=0x20, Ip=0x28, Online=0x30, Enabled=0x31 }`. Коды регионов: `prs, ams, msk, nyc, sfo, mia, spa, tok, alm, sgp, syd, jbg, test`.
- `ServerMatchmakingConfig` (0.11.0): `SearchRange int[]`, `CalibrationMathces int` (опечатка), `PlayerTTL int`, `BanDurations int[]`, `SearchRoomCreateInterval int`, `SearchRoomSizeStep int`, `SearchStepDelay int`, `RequiredLevel int`.
- В OBB найден `assets/bin/Data/268df07c54c50406a849b701bf4acfae` - serialized-файл с `PhotonServerSettings` (PUN 1.96 `ServerSettings`): AppID пустой, VoiceAppID/ChatAppID пустые, HostType=2 (SelfHosted), Protocol=0 (UDP), ServerAddress=`95.179.143.136`, ServerPort=5055, VoiceServerPort=5055, RpcList из 47 имён (`*ViaServer` и др.). Рабочий адрес Photon берётся из `regions` GameSettings, а не из ассета.
- PUN версия: `PhotonNetwork.versionPUN = "1.96"`; транспорт по умолчанию UDP; протокол сериализации `Protocol16` (GpType: Null=42, Dictionary=68, StringArray=97, Byte=98, Custom=99, Double=100, EventData=101, Float=102, Hashtable=104, Integer=105, Short=107, Long=108, IntegerArray=110, Boolean=111, OperationResponse=112, OperationRequest=113, String=115, ByteArray=120, Array=121, ObjectArray=122).
- Ссылка-референс серверной реализации Photon-протокола: `ServerEmus/Plugin.Photon` (GPL-3.0, экспериментальный). Осторожно: в нём Header 16 байт (вариант Photon Server 4), а в реальном клиенте PUN 1.96 Header 12 байт (peerId i16, flags u8, commandCount u8, time i32, challenge i32), payload `[0xF3, msgType]`; точный формат и операции см. в `analysis/02-photon.md` и декомпилированном `Photon3Unity3D` 1.96.
- Роль `TestServer` в `Regions` и строка `server_{0}_{1}` - формат имени/локации для тестового Photon-сервера; уточняется.

## Прототип RPC-сервера

- `server/run.py` (asyncio TCP 2222), `server/so2/{codec,store,handlers,server}.py`; `tools/test_rpc_client.py` проверяет ping/auth/handshake/getPlayer/getGameSettings/getStats/getPlayerInventory/storage/systemTime/setPlayerName - всё проходит на симулированном клиенте.
- Ответы: `ResponseMessage.rpcResponse.return` = `BinaryValue`; `return` нельзя задать как keyword в Python protobuf, используется `getattr(rr, "return").CopyFrom(bv)`.
