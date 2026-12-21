"""RPC service handlers for Standoff 2 0.11.0 prototype server."""

import json
import logging
import time

from proto_gen import axlebolt_rpc_pb2 as rpc
from proto_gen import axlebolt_bolt_pb2 as bolt
from . import codec as C

log = logging.getLogger("so2.handlers")

# Names of stats known to the 0.11.0 client (kept close to the 0.12 reference server).
_BASE_STATS = [
    "level_id",
    "level_xp",
    "ranked_calibration_match_count",
    "ranked_ban_code",
    "ranked_ban_duration",
    "ranked_last_activity_time1",
    "ranked_last_activity_time2",
    "ranked_rank",
    "ranked_current_mmr",
    "ranked_won_match_count",
    "ranked_last_match_status",
    "deathmatch_games_played",
    "defuse_games_played",
    "deathmatch_shots",
    "defuse_shots",
    "deathmatch_hits",
    "defuse_hits",
    "deathmatch_kills",
    "defuse_kills",
    "deathmatch_headshots",
    "defuse_headshots",
    "deathmatch_deaths",
    "defuse_deaths",
    "deathmatch_assists",
    "defuse_assists",
]
_GUNS = [
    "g22",
    "usp",
    "p350",
    "deagle",
    "ump45",
    "mp7",
    "p90",
    "akr",
    "akr12",
    "m4",
    "m16",
    "famas",
    "awm",
    "m40",
    "sm1014",
]
DEFAULT_STAT_NAMES = _BASE_STATS + [
    f"gun_{mode}_{gun}_{kind}"
    for gun in _GUNS
    for mode in ("deathmatch", "defuse")
    for kind in ("kills", "shots", "hits")
]


class Handlers:
    def __init__(self, store, config):
        self.store = store
        self.config = config
        self.table = {}
        self._register()

    def reg(self, service, method):
        def deco(fn):
            self.table[(service, method)] = fn
            return fn

        return deco

    def _register(self):
        t = self.table
        t[("TestAuthRemoteService", "auth")] = self.auth_test
        t[("GoogleAuthRemoteService", "protoAuthSecured")] = self.auth_google
        t[("GoogleAuthRemoteService", "protoAuth")] = self.auth_google
        t[("GoogleAuthRemoteService", "auth")] = self.auth_google
        t[("FacebookAuthRemoteService", "protoAuthSecured")] = self.auth_facebook
        t[("FacebookAuthRemoteService", "protoAuth")] = self.auth_facebook
        t[("FacebookAuthRemoteService", "auth")] = self.auth_facebook
        t[("GameCenterAuthRemoteService", "auth")] = self.auth_gamecenter
        t[("HandshakeRemoteService", "protoHandshake")] = self.handshake
        t[("HandshakeRemoteService", "handshake")] = self.handshake
        t[("HandshakeRemoteService", "logout")] = self.logout
        t[("PlayerRemoteService", "getPlayer")] = self.get_player
        t[("PlayerRemoteService", "setPlayerName")] = self.set_player_name
        t[("PlayerRemoteService", "setPlayerAvatar")] = self.set_player_avatar
        t[("PlayerRemoteService", "setPlayerFirebaseToken")] = self.ok_null
        t[("PlayerRemoteService", "setOnlineStatus")] = self.set_online_status
        t[("PlayerRemoteService", "setAwayStatus")] = self.set_away_status
        t[("PlayerRemoteService", "banMe")] = self.ok_null
        t[("GameSettingsRemoteService", "getGameSettings")] = self.get_game_settings
        t[("GameSettingsRemoteService", "updateGameSettings")] = self.ok_null
        t[("GameSettingsRemoteService", "deleteGameSettings")] = self.ok_null
        t[("GameSettingsPlayerRemoteService", "getGameSettings")] = (
            self.get_game_settings
        )
        t[("GameSettingsPlayerRemoteService", "updateGameSettings")] = self.ok_null
        t[("GameSettingsPlayerRemoteService", "deleteGameSettings")] = self.ok_null
        t[("PlayerStatsRemoteService", "getStats")] = self.get_stats
        t[("PlayerStatsRemoteService", "getPlayerStats")] = self.get_stats
        t[("PlayerStatsRemoteService", "storeStats")] = self.store_stats
        t[("PlayerStatsRemoteService", "getGlobalStats")] = self.get_global_stats
        t[("PlayerStatsRemoteService", "resetAllStats")] = self.reset_stats
        t[("InventoryRemoteService", "getPlayerInventory")] = self.get_inventory
        t[("InventoryRemoteService", "getInventoryItemDefinitions")] = (
            self.get_item_definitions
        )
        t[("InventoryRemoteService", "getInventoryItemPropertyDefinitions")] = (
            self.get_item_prop_defs
        )
        t[("InventoryRemoteService", "getOtherPlayerItems")] = self.get_other_items
        t[("InventoryRemoteService", "setInventoryItemFlags")] = self.ok_null
        t[("StorageRemoteService", "readAllFiles")] = self.storage_read_all
        t[("StorageRemoteService", "readFile")] = self.storage_read
        t[("StorageRemoteService", "writeFile")] = self.storage_write
        t[("StorageRemoteService", "deleteFile")] = self.storage_delete
        t[("BoltRemoteService", "systemTime")] = self.system_time
        t[("BoltRemoteService", "subscribe")] = self.ok_null
        t[("BoltRemoteService", "unsubscribe")] = self.ok_null
        t[("HackDetectionRemoteService", "hackDetection")] = self.ok_null
        t[("HackDetectionRemoteService", "systemTime")] = self.system_time
        t[("AnalyticsRemoteService", "event")] = self.ok_null
        t[("AdsRemoteService", "giveAdReward")] = self.ok_null
        t[("AvatarRemoteService", "getAvatars")] = self.get_avatars
        t[("MatchmakingRemoteService", "getInvitesToLobby")] = self.mm_empty_invites
        t[("MatchmakingRemoteService", "requestLobbyList")] = self.mm_empty_lobbies
        t[("MatchmakingRemoteService", "leaveLobby")] = self.ok_null
        t[("MatchmakingRemoteService", "setLobbyData")] = self.ok_null
        t[("MatchmakingRemoteService", "deleteLobbyData")] = self.ok_null

    # ---- helpers ----
    def ok_null(self, sess, req, params):
        return C.bv_null()

    def system_time(self, sess, req, params):
        return C.bv_long(int(time.time() * 1000))

    # ---- auth ----
    def _ticket_for(self, sess, p):
        ticket = self.store.create_ticket(p["id"])
        sess.ticket_player = p["id"]
        sess.is_admin = bool(p.get("is_admin"))
        log.info(
            "issued ticket for player %s (%s)%s",
            p["id"],
            p["name"],
            " [admin]" if sess.is_admin else "",
        )
        return C.bv_str(ticket)

    def _issue_ticket(self, sess, key: str):
        return self._ticket_for(sess, self.store.player_by_token(key))

    def _try_admin_login(self, sess, token: str):
        if not token or not self.store.admin:
            return None
        nick = self.store.admin_nickname()
        password = token
        if ":" in token:
            left, password = token.split(":", 1)
            if nick and left != nick:
                return None
        if self.store.verify_admin(password):
            return self.store.admin_player()
        return None

    def auth_test(self, sess, req, params):
        # auth(gameId, gameVersion, platform, token)
        token = C.parse_str(params[3]) if len(params) > 3 else "test"
        admin = self._try_admin_login(sess, token or "")
        if admin is not None:
            log.info("admin login as %s", admin["name"])
            return self._ticket_for(sess, admin)
        return self._issue_ticket(sess, f"test:{token}")

    def auth_google(self, sess, req, params):
        # protoAuthSecured(AuthGoogle auth[, AppVerification verification]) / protoAuth(AuthGoogle) / auth(...)
        code = ""
        if params and params[0].one:
            try:
                a = bolt.AuthGoogle()
                a.ParseFromString(params[0].one)
                code = a.authCode
            except Exception:
                code = ""
        return self._issue_ticket(sess, f"google:{code}")

    def auth_facebook(self, sess, req, params):
        token = ""
        if params and params[0].one:
            try:
                a = bolt.AuthFacebook()
                a.ParseFromString(params[0].one)
                token = a.token
            except Exception:
                pass
        return self._issue_ticket(sess, f"fb:{token}")

    def auth_gamecenter(self, sess, req, params):
        pid = C.parse_str(params[3]) if len(params) > 3 else "gc"
        return self._issue_ticket(sess, f"gc:{pid}")

    def handshake(self, sess, req, params):
        ticket = None
        if params and not params[0].isNull:
            # Handshake(ticket) proto or Handshake(string ticket) wrapper
            try:
                hs = bolt.Handshake()
                hs.ParseFromString(params[0].one)
                ticket = hs.ticket
            except Exception:
                try:
                    ticket = C.parse_str(params[0])
                except Exception:
                    ticket = None
        p = self.store.player_by_ticket(ticket) if ticket else None
        if p is None and sess.ticket_player:
            p = self.store.get_player(sess.ticket_player)
        if p is None:
            # be permissive in prototype: bind to a default player
            p = self.store.player_by_token("default")
            log.warning(
                "handshake with unknown ticket %r -> default player %s", ticket, p["id"]
            )
        sess.player_id = p["id"]
        sess.authenticated = True
        sess.is_admin = bool(p.get("is_admin"))
        log.info(
            "handshake ok: player %s%s", p["id"], " [admin]" if sess.is_admin else ""
        )
        return C.bv_null()

    def logout(self, sess, req, params):
        sess.authenticated = False
        return C.bv_null()

    # ---- player ----
    def _player_msg(self, p):
        return bolt.Player(
            id=p["id"],
            uid=p.get("uid", ""),
            name=p.get("name", ""),
            avatarId=p.get("avatar_id", ""),
            timeInGame=int(p.get("time_in_game", 0)),
            playerStatus=bolt.PlayerStatus(
                playerId=p["id"], onlineStatus=int(p.get("online_status", 1))
            ),
            logoutDate=int(p.get("logout_date", 0)),
            registrationDate=int(p.get("registration_date", 0)),
        )

    def get_player(self, sess, req, params):
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p is None:
            p = self.store.player_by_token("default")
        return C.bv_msg(self._player_msg(p))

    def set_player_name(self, sess, req, params):
        name = C.parse_str(params[0]) if params else ""
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p and name and p.get("is_admin") and name != p.get("name"):
            log.info("admin %s rename blocked (requested %r)", p["id"], name)
        elif p and name:
            p["name"] = name[:32]
            self.store.save()
            log.info("player %s renamed to %r", p["id"], p["name"])
        return C.bv_null()

    def set_player_avatar(self, sess, req, params):
        data = C.parse_bytes(params[0]) if params else b""
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p:
            p["avatar_id"] = "custom_" + p["id"]
            p.setdefault("avatars", {})[p["avatar_id"]] = list(data or b"")
            self.store.save()
            return C.bv_str(p["avatar_id"])
        return C.bv_str("")

    def set_online_status(self, sess, req, params):
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p:
            p["online_status"] = 1
            self.store.save()
        return C.bv_null()

    def set_away_status(self, sess, req, params):
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p:
            p["online_status"] = 3
            self.store.save()
        return C.bv_null()

    # ---- game settings ----
    def _setting_string(self, key, value):
        return bolt.GameSetting(key=key, value=value, type=bolt.SettingType_String)

    def _regions_json(self):
        host = self.config.get("photon_host", "127.0.0.1")
        return json.dumps(
            {
                "Servers": [
                    {
                        "Dns": host,
                        "Location": "test",
                        "DisplayName": "Test",
                        "Ip": host,
                        "Online": True,
                        "Enabled": True,
                    },
                    {
                        "Dns": host,
                        "Location": "ams",
                        "DisplayName": "Europe East",
                        "Ip": host,
                        "Online": True,
                        "Enabled": True,
                    },
                ]
            }
        )

    def _matchmaking_config_json(self):
        return json.dumps(
            {
                "SearchRange": [0, 20, 40, 60, 100, 150, 200],
                "CalibrationMathces": 5,
                "PlayerTTL": 25000,
                "BanDurations": [60, 300, 600],
                "SearchRoomCreateInterval": 4,
                "SearchRoomSizeStep": 2,
                "SearchStepDelay": 1000,
                "RequiredLevel": 1,
            }
        )

    def get_game_settings(self, sess, req, params):
        settings = [
            self._setting_string("regions", self._regions_json()),
            self._setting_string(
                "ranked_client_matchmaking_config", self._matchmaking_config_json()
            ),
        ]
        return C.bv_msg_array(settings)

    # ---- stats ----
    def _stats_msg(self, p):
        stored = p.get("stats", {})
        stats = [
            bolt.PlayerStat(
                name=n, intValue=int(stored.get(n, 0)), type=bolt.StatDefType_Int
            )
            for n in DEFAULT_STAT_NAMES
        ]
        return bolt.Stats(stat=stats, achievement=[])

    def get_stats(self, sess, req, params):
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p is None:
            p = self.store.player_by_token("default")
        return C.bv_msg(self._stats_msg(p))

    def store_stats(self, sess, req, params):
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p is None:
            return C.bv_null()
        stats = p.setdefault("stats", {})
        for raw in C.parse_list(params[0]) if len(params) > 0 else []:
            s = bolt.StorePlayerStat()
            s.ParseFromString(raw)
            stats[s.name] = int(stats.get(s.name, 0)) + int(s.storeInt)
        for raw in C.parse_list(params[1]) if len(params) > 1 else []:
            a = bolt.StoreAchievement()
            a.ParseFromString(raw)
            if a.achieved:
                p.setdefault("achievements", {})[a.name] = True
        self.store.save()
        log.info("stats stored for %s: %s", p["id"], list(stats.items())[:5])
        return C.bv_null()

    def get_global_stats(self, sess, req, params):
        return C.bv_array([])

    def reset_stats(self, sess, req, params):
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p:
            p["stats"] = {}
            self.store.save()
        return C.bv_null()

    # ---- inventory ----
    def _inventory_msg(self, p):
        currencies = [
            bolt.CurrencyAmount(currencyId=int(cid), value=float(val))
            for cid, val in p.get("currencies", {}).items()
        ]
        items = []
        for it in p.get("items", []):
            items.append(
                bolt.InventoryItem(
                    id=int(it.get("id", 0)),
                    itemDefinitionId=int(it.get("def_id", 0)),
                    quantity=int(it.get("quantity", 1)),
                    flags=int(it.get("flags", 0)),
                    date=int(it.get("date", 0)),
                )
            )
        return bolt.PlayerInventory(currencies=currencies, inventoryItems=items)

    def get_inventory(self, sess, req, params):
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p is None:
            p = self.store.player_by_token("default")
        return C.bv_msg(self._inventory_msg(p))

    def get_item_definitions(self, sess, req, params):
        return C.bv_array([])

    def get_item_prop_defs(self, sess, req, params):
        return C.bv_array([])

    def get_other_items(self, sess, req, params):
        return C.bv_array([])

    # ---- storage ----
    def storage_read_all(self, sess, req, params):
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        files = []
        if p:
            for fn, b64 in p.get("storage", {}).items():
                import base64

                files.append(bolt.Storage(filename=fn, file=base64.b64decode(b64)))
        return C.bv_msg_array(files)

    def storage_read(self, sess, req, params):
        import base64

        fn = C.parse_str(params[0]) if params else ""
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p and fn in p.get("storage", {}):
            return C.bv_bytes(base64.b64decode(p["storage"][fn]))
        return C.bv_bytes(b"")

    def storage_write(self, sess, req, params):
        import base64

        fn = C.parse_str(params[0]) if params else ""
        data = C.parse_bytes(params[1]) if len(params) > 1 else b""
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p and fn:
            p.setdefault("storage", {})[fn] = base64.b64encode(data or b"").decode()
            self.store.save()
        return C.bv_null()

    def storage_delete(self, sess, req, params):
        fn = C.parse_str(params[0]) if params else ""
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p and fn in p.get("storage", {}):
            del p["storage"][fn]
            self.store.save()
        return C.bv_null()

    # ---- avatars / matchmaking ----
    def get_avatars(self, sess, req, params):
        return C.bv_array([])

    def mm_empty_invites(self, sess, req, params):
        return C.bv_array([])

    def mm_empty_lobbies(self, sess, req, params):
        return C.bv_array([])

    # ---- dispatch ----
    def dispatch(self, sess, req):
        key = (req.serviceName, req.methodName)
        fn = self.table.get(key)
        if fn is None:
            log.warning(
                "UNHANDLED %s.%s params=%s",
                req.serviceName,
                req.methodName,
                [p.one[:24].hex() for p in req.params],
            )
            return C.bv_null()
        try:
            ret = fn(sess, req, list(req.params))
        except Exception:
            log.exception("handler error for %s.%s", req.serviceName, req.methodName)
            raise
        if ret is None:
            ret = C.bv_null()
        return ret
