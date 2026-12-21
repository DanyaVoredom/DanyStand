# Standoff 2 0.11.0 (Competitive) - обзор

## Сборка

| Параметр             | Значение                                                          |
| -------------------- | ----------------------------------------------------------------- |
| Package              | com.axlebolt.standoff2                                            |
| versionName          | 0.11.0                                                            |
| versionCode          | 100                                                               |
| Дата релиза          | 2019-10-24                                                        |
| Название обновления  | Competitive Update                                                |
| APK                  | 51 752 569 байт                                                   |
| APK SHA256           | 3cecb1f5e675e6e1d6cab011a946cfdd1fa393a2073a3241abbb4686555d586b  |
| OBB                  | main.100.com.axlebolt.standoff2.obb, 505 520 553 байт, SHA256 c2bbb0da9301f5bc620638b884220f57d66f278e0ff3a660b0fb9b169733a1ad |
| Unity                | 2019.2.6f1                                                        |
| libil2cpp.so (arm64) | 44 475 624 байт, BuildID 12314453a6f0b5602137c508b640ede3f444ecc7 |
| global-metadata.dat  | 8 704 692 байт                                                    |

Соседние сборки в архиве: 0.11.0f2 (versionCode 101), 0.11.1 (102), далее 0.12.0.

## Источники

- Архив сборок: https://github.com/Wanja01YT/standoff2-archive
- APK: https://archive.org/download/gp-standoff-2-0.11.0/%5BGP%5D%20Standoff%202%20%280.11.0%29.apk
- OBB: https://archive.org/download/gp-standoff-2-0.11.0/main.100.com.axlebolt.standoff2.obb
- Открытый сервер под 0.12.0: https://github.com/memphis9339/standoff2-crystal-server
- Старый сервер StandRise (2022): https://github.com/PastMC/StandRise-Old-Server-JS-Tcp-Proto
- Клиент 1.2.0 для справки: https://github.com/BonePolk/AstandyClient, https://github.com/auron-001/so2-api-dump
- Мод-меню под 0.11.0 IL2CPP: https://github.com/FrostyHacker/PlatinmodsMenu

## Что известно по протоколу до дампа

- Транспорт RPC: TCP, сообщение = 4 байта big-endian длины + protobuf `ResponseMessage`/`RpcRequest` (package `Axlebolt.RpcSupport.Protobuf`). Ping: клиент шлёт длину 1, сервер отвечает `00 00 00 01 01`.
- `RpcRequest`: Id (string), ServiceName, MethodName, Params (repeated BinaryValue).
- `BinaryValue`: IsNull, Array (repeated bytes), One (bytes). Внутри One/Array лежит сериализованное protobuf-сообщение конкретного типа (например `Handshake`, `Player`, `GameSetting` и т.д.).
- `ResponseMessage`: oneof RpcResponse { Id, Exception, Return(BinaryValue) } / EventResponse { ListenerName, EventName, Params }.
- Сервисы 0.11.0 в metadata: AccountLink, Ads, AmazonInApp, Analytics, AppStoreInApp, Avatar, Bolt, Chat, ClanMessages, Clan, FacebookAuth, Friends, GameCenterAuth, GameServerPlayer, GameServer, GameServerStats, GameSettingsGameServer, GameSettingsPlayer, GameSettings, GlobalChat, GoogleAuth, GoogleInApp, Group, HackDetection, Handshake, Inventory, Marketplace, Matchmaking, Player, PlayerStats, Storage, TestAuth.
- GameSettings отдаёт настройки, включая `regions` (JSON со списком Photon-серверов: Location, DisplayName, Dns, Ip, Enabled, Online) и `ranked_client_matchmaking_config`.
- Для 0.11.0 подтверждено: plain TCP без TLS/сжатия (см. `analysis/01-protocol.md`); TLS+AES-CBC относятся к современному клиенту 1.2.0.
