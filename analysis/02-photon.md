# Photon / PUN 1.96 в Standoff 2 0.11.0

## Клиент

- `PhotonNetwork.versionPUN = "1.96"` (dump.cs: `public const string versionPUN = "1.96"`).
- `MatchmakingManager.ConnectTo(PhotonServer server)` (MoveNext тела `0xD93734`, туннель `0xB94744`):
  `PhotonAsync.Connect(server.Dns, 5055, appId, ApplicationManager.Version)`.
  - адрес = `PhotonServer.Dns` (поле +0x10), порт `5055` (`0x13bf`).
  - appId берётся из статического литерала; кандидат `d93f4564c41d463ed3d3cd207594ee1b` (32 hex, `stringliteral.json` #10057) - требует подтверждения на реальном клиенте/дампе.
- PhotonServerSettings (PUN ServerSettings) найден в OBB: `artifacts/obb-0.11.0/assets/bin/Data/268df07c54c50406a849b701bf4acfae`:
  - AppID пустой, HostType=2 (SelfHosted), Protocol=0 (UDP), ServerAddress=`95.179.143.136`, ServerPort=5055, RpcList - 47 имён (`BreakDefuseViaServer`, ..., `WeaponSpottedViaServer`, плюс `DestroyRpc`, `InstantiateRpc`, `PunPickup`, `PunPickupSimple`, `PunRespawn`, `RequestForPickupItems`, `RequestForPickupTimes`, `Chat`).
  - При этом рабочий адрес Photon берётся из GameSetting `regions` (JSON `{"Servers":[{"Dns","Location","DisplayName","Ip","Online","Enabled"}]}`), а не из ассета.
- `Regions` коды Location: `prs, ams, msk, nyc, sfo, mia, spa, tok, alm, sgp, syd, jbg, test`; `Regions.TestServer`, строка `server_{0}_{1}`.

## Референс клиента PUN 1.96 (декомпилированный Photon3Unity3D.dll)

- Скачан `Photon3Unity3D.dll` (184 832 байт, PUN 1.96) из `nibsbin/Desert-RTS` (ветка HEAD, `Assets/Photon/Plugins/Photon3Unity3D.dll`).
- Декомпилирован ilspycmd в `/tmp/opencode/so2-research/pun196/src/`; PUN-обвязка (NetworkingPeer.cs, LoadbalancingPeer.cs, PhotonNetwork.cs, Room.cs, RoomInfo.cs, PhotonPlayer.cs, ServerSettings.cs, PhotonClasses.cs, Enums.cs, PhotonView.cs) - в `/tmp/opencode/so2-research/pun196/pun/`.
- Важно: версия Photon3Unity3D в игре может отличаться от DLL из Desert-RTS (обе PUN 1.96, но проверить по фактическому трафику/дампам при первой возможности).

## EG UDP протокол (по декомпилированному EnetPeer/NCommand 1.96)

- UDP датаграмма: Header 12 байт (без CRC/encryption):
  - `peerId` int16 BE (клиент шлёт -1 до VerifyConnect; в ответах сервера можно 0 или peerId)
  - `flags` uint8 (0xCC = CRC enabled, 1 = encrypted datagram)
  - `commandCount` uint8
  - `time` int32 BE (serverTime; в ответах сервера - его тик)
  - `challenge` int32 BE (эхо challenge клиента; клиент отбрасывает пакеты с чужим challenge)
- Команды (NCommand), каждая:
  - `type` u8, `channel` u8, `flags` u8 (1=reliable, 0=unreliable, 2=unreliable unsequenced, 3=reliable unsequenced), `reserved` u8 (обычно 4), `size` i32 BE (полный размер команды, начиная с type), `reliableSeq` i32 BE, далее по типу:
    - Ack(1)/AckUnsequenced(16): `ackReliableSeq` i32, `ackSentTime` i32; size=20.
    - Connect(2): пустой payload? (клиент шлёт size=44: 12 header + 32 connect data); VerifyConnect(3): peerId int16 + 30 байт connect data; size=44.
    - Disconnect(4), Ping(5): size=12.
    - Reliable(6)/ReliableUnsequenced(14): payload, size=12+len.
    - Unreliable(7)/UnreliableUnsequenced(11): `unreliableSeq`/`unsequencedGroup` i32, payload, size=16+len.
    - Fragment(8)/FragmentUnsequenced(15): `startSeq, fragmentCount, fragmentNumber, totalLength, fragmentOffset` i32x5, payload, size=32+len.
- Handshake:
  1. Клиент шлёт Connect (type 2) с 32-байт connect data (MTU, channel count и т.п.).
  2. Сервер отвечает VerifyConnect (type 3, flags=1, channel=0, reliableSeq = seq Connect, peerId = новый peerId, + те же 32 байта connect data, size=44), эхо challenge.
  3. Клиент шлёт надёжную команду (6) с payload `Init`: `[0xF3, 0x00] + InitMessage` (41 байт): `protoMajor=1, protoMinor=6, sdkIdShifted, clientVersionMangled(4 байта), 0, appId(32 байта ASCII с нулями)`.
  4. Сервер отвечает Reliable-командой с payload `[0xF3, 0x01]` (InitResponse).
  5. Далее OperationRequest: `[0xF3, 0x02] + Protocol16.SerializeOperationRequest (opCode u8 + parameter table)`; ответ: `[0xF3, 0x03] + Protocol16.SerializeOperationResponse (opCode u8, returnCode i16, debugMsg string type+value, parameter table)`; события: `[0xF3, 0x04] + EventData (code u8 + parameter table)`.
- Каждая надёжная команда (флаг 1) требует Ack (type 1): `ackReliableSeq = reliableSeq`, `ackSentTime = serverTime из заголовка полученного пакета`. Сервер должен ретранслировать неподтверждённые надёжные команды и слать свои события/ответы с растущим `reliableSeq` по каналу (0 - основной; PUN использует каналы 0/1/2?).
- `Protocol16` GpType (dump.cs): Null=42, Dictionary=68, StringArray=97, Byte=98, Custom=99, Double=100, EventData=101, Float=102, Hashtable=104, Integer=105, Short=107, Long=108, IntegerArray=110, Boolean=111, OperationResponse=112, OperationRequest=113, String=115, ByteArray=120, Array=121, ObjectArray=122. Порт Python-реализации делаем по декомпилированному `Protocol16.cs` (в `/tmp/opencode/so2-research/pun196/src/ExitGames.Client.Photon/Protocol16.cs`).

## Операции PUN/Lite (черновик)

- Authenticate (230), JoinLobby (229), LeaveLobby (228), CreateRoom (227), JoinRoom (226), JoinRandomRoom (225), LeaveRoom (224), RaiseEvent (253), SetProperties (252), GetProperties (251), GetGameList (217?), FindFriends (222), GetRegions (220), AuthenticateOnce (231).
- Параметры/коды возврата и события: см. `LoadbalancingPeer.cs`, `NetworkingPeer.cs` (PUN 1.96) и `Enums.cs`.
- Рабочая модель: Master-сессия (порт 5055) принимает Auth/JoinLobby/CreateRoom/JoinRoom/JoinRandomRoom; на Create/Join master возвращает `GameServerAddress` (например, `<host>:5055`) и клиент переподключается к Game-сессии, где уже создаётся/находится комната, выдаётся actor number, список игроков, свойства, события Join/Leave/PropertiesChanged/MasterClientChanged, ретрансляция RaiseEvent (RPC/синхронизация) и кэшированных событий.
- Референс логики сервера: `ServerEmus/Plugin.Photon` (`/tmp/opencode/so2-research/Plugin.Photon`, GPL-3.0, экспериментальный; содержит UdpPacketProcessor/UdpCommandProcessor/Operations/RoomManager), но его `Init`-этап и формат местами расходятся с PUN 1.96 - сверять с декомпилированным `Photon3Unity3D` 1.96.
