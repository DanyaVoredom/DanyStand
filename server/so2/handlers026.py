"""RPC handlers for Standoff 2 0.26.0 (RpcSupport transport)."""

import logging
from types import SimpleNamespace

from proto_gen.v0_26_0 import bolt_0_26_0_pb2 as b26
from proto_gen.v0_26_0 import rpc_compat_0_26_0_pb2 as rpc26
from proto_gen.v0_26_0 import rpc_support_0_26_0_pb2 as rs26

from . import rpc026
from .handlers import Handlers
from .rpc026_methods import METHODS as METHODS_026

log = logging.getLogger("so2.handlers026")


class RawMsg:
    def __init__(self, data: bytes):
        self.data = data

    def SerializeToString(self):
        return self.data


class Handlers026(Handlers):
    def __init__(self, store, config, version="0.26.0", schema=None):
        self.bolt26 = b26
        self.rs26 = rs26
        super().__init__(store, config, version=version, schema=schema)

    def _register(self):
        super()._register()
        t = self.table
        t[("HelloRemoteService", "hello")] = self.hello
        t[("TestAuthRemoteService", "encryptedAuth")] = self.auth_026
        t[("TestAuthRemoteService", "encryptedAuth2")] = self.auth_026
        t[("HandshakeRemoteService", "encryptedHandshake")] = self.enc_handshake
        t[("HandshakeRemoteService", "handshake")] = self.handshake
        t[("HandshakeRemoteService", "logout")] = self.logout
        t[("HandshakeRemoteService", "logout2")] = self.logout_026
        # player
        t[("PlayerRemoteService", "getPlayer2")] = self.get_player_026
        t[("PlayerRemoteService", "getPlayerById3")] = self.get_player_by_id_026
        t[("PlayerRemoteService", "getPlayerByUid")] = self.get_player_by_uid_026
        t[("PlayerRemoteService", "getOnlineStatus2")] = self.get_online_status_026
        t[("PlayerRemoteService", "setPlayerName2")] = self.set_player_name_026
        t[("PlayerRemoteService", "setAndGetPlayerName2")] = (
            self.set_and_get_player_name_026
        )
        t[("PlayerRemoteService", "setPlayerAvatar2")] = self.set_player_avatar_026
        t[("PlayerRemoteService", "setPlayerFirebaseToken2")] = self.empty_026(
            b26.AHCDBCCAAEDCEGB
        )
        t[("PlayerRemoteService", "setOnlineStatus2")] = self.set_online_status_026
        t[("PlayerRemoteService", "setAwayStatus2")] = self.set_away_status_026
        t[("PlayerRemoteService", "banMe2")] = self.empty_026(b26.BEBDABAEBHFGDAE)
        t[("PlayerRemoteService", "setDefaultAvatar")] = self.empty_026(
            b26.BCFAGDCDFGHGBDB
        )
        t[("PlayerRemoteService", "getPlayerSettings2")] = self.get_player_settings_026
        t[("PlayerRemoteService", "setPlayerSettings2")] = self.set_player_settings_026
        t[("PlayerRemoteService", "deleteAccountByPermission")] = self.empty_026(
            b26.HCFCHEEBBCFDFHD
        )
        # game settings
        t[("GameSettingsRemoteService", "getGameSettingsEncrypted2")] = (
            self.get_game_settings_encrypted
        )
        # inventory
        t[("InventoryRemoteService", "getPlayerInventoryEncrypted")] = (
            self.get_inventory_026
        )
        t[("InventoryRemoteService", "getInventoryItemDefinitionsEncrypted")] = (
            self.get_item_definitions_026
        )
        t[
            ("InventoryRemoteService", "getInventoryItemPropertyDefinitionsEncrypted")
        ] = self.get_item_prop_defs_026
        t[("InventoryRemoteService", "getOtherPlayerItemsEncrypted")] = (
            self.get_other_items_026
        )
        t[("InventoryRemoteService", "getRecipeState")] = self.get_recipe_state_026
        t[("InventoryRemoteService", "setInventoryItemsPropertiesEncrypted")] = (
            self.set_inventory_items_properties_026
        )
        t[("InventoryRemoteService", "buyInventoryItemEncrypted")] = (
            self.buy_inventory_item_026
        )
        t[("InventoryRemoteService", "sellInventoryItemEncrypted")] = (
            self.sell_inventory_item_026
        )
        t[("InventoryRemoteService", "consumeInventoryItemEncrypted")] = (
            self.consume_inventory_item_026
        )
        t[("InventoryRemoteService", "executeRecipeEncrypted2")] = (
            self.execute_recipe_026
        )
        t[("InventoryRemoteService", "setInventoryItemFlagsEncrypted")] = (
            self.set_inventory_item_flags_026
        )
        t[("InventoryRemoteService", "mountInventoryItemEncrypted")] = (
            self.mount_inventory_item_026
        )
        t[("InventoryRemoteService", "unmountInventoryItemEncrypted")] = (
            self.unmount_inventory_item_026
        )
        t[("InventoryRemoteService", "activateCouponEncrypted")] = self.empty_026(
            b26.BDDFGHHBCDEGHBC
        )
        t[("InventoryRemoteService", "getRecipeStatusEncrypted")] = (
            self.get_recipe_status_026
        )
        t[("InventoryRemoteService", "transferInventoryItemsEncrypted")] = (
            self.transfer_inventory_items_026
        )
        t[("InventoryRemoteService", "tradeInventoryItemsEncrypted")] = (
            self.trade_inventory_items_026
        )
        t[("InventoryRemoteService", "removeInventoryItemPropertyEncrypted")] = (
            self.remove_inventory_item_property_026
        )
        # stats
        t[("PlayerStatsRemoteService", "getStats")] = self.get_stats
        t[("PlayerStatsRemoteService", "getCurrentStats")] = self.get_current_stats_026
        t[("PlayerStatsRemoteService", "getGlobalStats2")] = self.get_global_stats_026
        t[("PlayerStatsRemoteService", "storeStats2")] = self.store_stats_026
        t[("PlayerStatsRemoteService", "resetStats2")] = self.reset_stats_026
        t[("PlayerStatsRemoteService", "getPlayerStats2")] = self.get_player_stats_026
        # storage
        t[("StorageRemoteService", "readAllFiles2")] = self.storage_read_all_026
        t[("StorageRemoteService", "readFile2")] = self.storage_read_026
        t[("StorageRemoteService", "writeFile2")] = self.storage_write_026
        t[("StorageRemoteService", "deleteFile2")] = self.storage_delete_026
        # bolt
        t[("BoltRemoteService", "subscribe2")] = self.empty_026(b26.DCGAHDAFHBGDDFF)
        t[("BoltRemoteService", "unsubscribe2")] = self.empty_026(b26.EGBFEHHAHBCFAGD)
        # avatars/friends
        t[("AvatarRemoteService", "getAvatars2")] = self.get_avatars_026
        t[("AvatarRemoteService", "getDefaultAvatars")] = self.get_default_avatars_026
        t[("FriendsRemoteService", "getPlayerFriendsIds2")] = (
            self.get_player_friends_ids_026
        )
        t[("FriendsRemoteService", "getPlayerFriends2")] = self.get_player_friends_026
        t[("FriendsRemoteService", "getPlayerFriendsCount2")] = (
            self.get_player_friends_count_026
        )
        t[("FriendsRemoteService", "getPlayersCount2")] = self.get_players_count_026
        t[("FriendsRemoteService", "getOnlineStatus2")] = self.get_online_status_026
        t[("FriendsRemoteService", "getPlayerFriendById2")] = (
            self.get_player_friend_by_id_026
        )
        t[("FriendsRemoteService", "getPlayerById2")] = self.get_player_by_id_026
        t[("FriendsRemoteService", "searchPlayers2")] = self.search_players_026
        # misc
        t[("AnalyticsRemoteService", "event2")] = self.empty_026(b26.EBADEADCDBHDADC)
        t[("AdsRemoteService", "giveAdReward2")] = self.empty_026(b26.DBAGFGEGHAGHBHG)
        # matchmaking
        mm = "MatchmakingRemoteService"
        t[(mm, "requestLobbyList2")] = self.mm_request_lobby_list_026
        t[(mm, "createLobby2")] = self.mm_create_lobby_026
        t[(mm, "createLobbyWithSpectators2")] = self.mm_create_lobby_spec_026
        t[(mm, "joinLobby2")] = self.mm_join_lobby_026
        t[(mm, "joinLobbyAs2")] = self.mm_join_lobby_as_026
        t[(mm, "leaveLobby2")] = self.mm_leave_lobby_026
        t[(mm, "getLobby2")] = self.mm_get_lobby_026
        t[(mm, "getLobbyMembers2")] = self.mm_get_lobby_members_026
        t[(mm, "getLobbyOwner2")] = self.mm_get_lobby_owner_026
        t[(mm, "setLobbyData2")] = self.mm_set_lobby_data_026
        t[(mm, "deleteLobbyData2")] = self.mm_delete_lobby_data_026
        t[(mm, "setLobbyName2")] = self.mm_set_lobby_name_026
        t[(mm, "setLobbyType2")] = self.mm_set_lobby_type_026
        t[(mm, "setLobbyJoinable2")] = self.mm_set_lobby_joinable_026
        t[(mm, "setLobbyMaxMembers2")] = self.mm_set_lobby_max_members_026
        t[(mm, "setLobbyMaxSpectators2")] = self.mm_set_lobby_max_spectators_026
        t[(mm, "setLobbyPhotonGame2")] = self.mm_set_lobby_photon_game_026
        t[(mm, "getLobbyPhotonGame2")] = self.mm_get_lobby_photon_game_026
        t[(mm, "setLobbyGameServer2")] = self.mm_set_lobby_game_server_026
        t[(mm, "getLobbyGameServer2")] = self.mm_get_lobby_game_server_026
        t[(mm, "invitePlayerToLobby2")] = self.mm_invite_player_026
        t[(mm, "invitePlayerToLobbyAs2")] = self.mm_invite_player_as_026
        t[(mm, "revokePlayerInvitationToLobby2")] = self.mm_revoke_invite_026
        t[(mm, "refuseInvitationToLobby2")] = self.mm_refuse_invite_026
        t[(mm, "changeLobbyPlayerType2")] = self.mm_change_player_type_026
        t[(mm, "changeLobbyOtherPlayerType2")] = self.mm_change_other_type_026
        t[(mm, "kickPlayerFromLobby2")] = self.mm_kick_player_026
        t[(mm, "setLobbyOwner2")] = self.mm_set_lobby_owner_026
        t[(mm, "sendLobbyChatMsg2")] = self.mm_send_lobby_chat_026
        t[(mm, "requestInternetServerList2")] = self.empty_026(
            b26.FCFGGAEAFBFFBFA
        )
        t[(mm, "getGameServerPlayers2")] = self.empty_026(
            b26.GDBAHFAEECHDEBF
        )
        t[(mm, "getGameServerDetails2")] = self.empty_026(
            b26.BCBBBHFGGDBCHDD
        )
        t[(mm, "getInvitesToLobby2")] = self.mm_invites_026
        t[(mm, "searchLobby")] = self.empty_026(b26.GGDHFHEBDHCEEBG)
        t[(mm, "start")] = self.mm_start_026
        t[(mm, "confirm")] = self.mm_confirm_026
        t[(mm, "cancel")] = self.mm_cancel_026
        # chat unread counters
        t[("ChatRemoteService", "getUnreadChatUsersCount2")] = self.zero_int_026(
            b26.FADFHEGHCDDAEBB
        )
        t[("ChatRemoteService", "getChatUsers2")] = self.empty_026(
            b26.DHGFDFDDABECGAC
        )
        t[("ChatRemoteService", "getChatUsersLite")] = self.empty_026(
            b26.CGDDGBDBBAGFFHG
        )
        t[("ClanMessagesRemoteService", "getUnreadChatMessagesCount2")] = (
            self.zero_int_026(b26.GBBCADBGEDEBADF)
        )
        t[("ClanMessagesRemoteService", "getUnreadLogMessagesCount2")] = (
            self.zero_int_026(b26.BHEGBAHDCCDCHAA)
        )
        # global chat
        t[("GlobalChatRemoteService", "sendGlobalChatMessage2")] = (
            self.global_chat_send_026
        )
        # clans
        t[("ClanRemoteService", "getClan2")] = self.get_clan_026
        t[("ClanRemoteService", "getClanByTag")] = self.get_clan_by_tag_026
        t[("ClanRemoteService", "getClanById2")] = self.get_clan_by_id_026
        t[("ClanRemoteService", "getClanMembers2")] = self.get_clan_members_026
        t[("ClanRemoteService", "getClanMembersById2")] = (
            self.get_clan_members_by_id_026
        )
        t[("ClanRemoteService", "getClanSettings2")] = self.get_clan_settings_026
        t[("ClanRemoteService", "getRoles2")] = self.get_clan_roles_026
        t[("ClanRemoteService", "getRecommendedClans2")] = (
            self.get_recommended_clans_026
        )
        t[("ClanRemoteService", "findClan2")] = self.find_clan_026
        t[("ClanRemoteService", "createClan2")] = self.create_clan_026
        t[("ClanRemoteService", "getClanJoinRequestsCount2")] = (
            self.zero_int_026(b26.CAHFHECCCHGBGHA)
        )
        t[("ClanRemoteService", "getClanClosedInviteRequestsCount2")] = (
            self.zero_int_026(b26.FFDGEFCABBFFABC)
        )
        t[("ClanRemoteService", "getPlayerInviteRequestsCount2")] = (
            self.zero_int_026(b26.ADBGFFEDEECBFHF)
        )
        t[("ClanRemoteService", "getPlayerClosedJoinRequestsCount2")] = (
            self.zero_int_026(b26.CGDFHBEEFFAGBBE)
        )
        t[("ClanMessagesRemoteService", "getClanChatMessages2")] = (
            self.get_clan_chat_messages_026
        )
        t[("ClanMessagesRemoteService", "getClanMessages2")] = (
            self.get_clan_chat_messages_026
        )
        t[("ClanMessagesRemoteService", "getClanLogMessages2")] = (
            self.get_clan_log_messages_026
        )
        t[("ClanMessagesRemoteService", "sendClanChatMessage2")] = (
            self.send_clan_chat_message_026
        )
        t[("ClanMessagesRemoteService", "readClanChatMessages2")] = self.empty_026(
            b26.EBEDEDFADCADDAE
        )
        t[("ClanMessagesRemoteService", "readClanLogMessages2")] = self.empty_026(
            b26.EEAFGHFFFFEECDB
        )
        # marketplace
        t[("MarketplaceRemoteService", "getMarketplaceSettings2")] = (
            self.get_marketplace_settings_026
        )
        t[("MarketplaceRemoteService", "getPlayerClosedRequestsCount2")] = (
            self.zero_int_026(b26.BBEAADEBEBDFEGG)
        )

    # ---- dispatch with RpcSupport encryption ----
    def _to_compat(self, bv):
        out = rpc26.BinaryValue()
        out.ParseFromString(bv.SerializeToString())
        return out

    def _crypt_bv(self, bv, key, iv, decrypt):
        out = rpc26.BinaryValue()
        out.isNull = bv.isNull
        if bv.one:
            out.one = (
                rpc026.aes_cbc_decrypt(key, iv, bv.one)
                if decrypt
                else rpc026.aes_cbc_encrypt(key, iv, bv.one)
            )
        for part in bv.array:
            out.array.append(
                rpc026.aes_cbc_decrypt(key, iv, part)
                if decrypt
                else rpc026.aes_cbc_encrypt(key, iv, part)
            )
        return out

    def dispatch(self, sess, req):
        key = (req.serviceName, req.methodName)
        params = [self._to_compat(p) for p in req.params]
        is_hello = key == ("HelloRemoteService", "hello")
        encrypted = key in rpc026.ENCRYPTED_METHODS or is_hello
        state = getattr(sess, "rpc026", None)
        if encrypted:
            if is_hello:
                key_bytes, iv_bytes = rpc026.INITIAL_KEY, rpc026.INITIAL_IV
            elif state:
                key_bytes, iv_bytes = state["key"], state["iv"]
            else:
                log.warning("encrypted %s.%s without hello state", *key)
                key_bytes, iv_bytes = rpc026.INITIAL_KEY, rpc026.INITIAL_IV
            params = [self._crypt_bv(p, key_bytes, iv_bytes, True) for p in params]
        fn = self.table.get(key)
        if fn is None:
            resp_name = (METHODS_026.get(key) or (None, None))[1]
            resp_cls = getattr(b26, resp_name, None) if resp_name else None
            if resp_cls is not None:
                log.debug("fallback empty response for %s.%s", *key)
                ret = self.codec.bv_msg(resp_cls())
            else:
                log.warning(
                    "UNHANDLED %s.%s params=%s",
                    req.serviceName,
                    req.methodName,
                    [p.one[:24].hex() for p in params],
                )
                ret = self.codec.bv_null()
        else:
            try:
                ret = fn(sess, req, params)
            except Exception:
                log.exception("handler error for %s.%s", *key)
                raise
        if ret is None:
            ret = self.codec.bv_null()
        if encrypted and not ret.isNull:
            ret = self._crypt_bv(ret, key_bytes, iv_bytes, False)
        return ret

    # ---- helpers ----
    def _parse(self, cls, params, idx=0):
        msg = cls()
        if params and idx < len(params) and not params[idx].isNull and params[idx].one:
            msg.ParseFromString(params[idx].one)
        return msg

    def _wrap_msg(self, bv, cls, field=1):
        w = cls()
        if bv is not None and not bv.isNull and bv.one:
            getattr(w, f"f_{field}").ParseFromString(bv.one)
        return self.codec.bv_msg(w)

    def _wrap_scalar(self, value, cls, field=1):
        w = cls()
        if value is not None:
            setattr(w, f"f_{field}", value)
        return self.codec.bv_msg(w)

    def _wrap_repeated(self, items, cls, field=1):
        w = cls()
        target = getattr(w, f"f_{field}")
        for raw in items:
            m = target.add()
            if raw:
                m.ParseFromString(raw)
        return self.codec.bv_msg(w)

    def empty_026(self, cls):
        def handler(sess, req, params):
            return self.codec.bv_msg(cls())

        return handler

    def zero_int_026(self, cls):
        def handler(sess, req, params):
            return self._wrap_scalar(0, cls)

        return handler

    # ---- hello/auth/handshake ----
    def hello(self, sess, req, params):
        msg = self._parse(rs26.FEAACCECCEAAHDC, params)
        modulus = bytes(msg.f_1)
        exponent = bytes(msg.f_2)
        iv = bytes(msg.f_3)
        if len(iv) != 16:
            log.warning("hello bad IV length %s", len(iv))
            iv = (iv + b"\x00" * 16)[:16]
        key = rpc026.os.urandom(16)
        resp = rs26.BHABCBCCABFHDDF()
        if modulus and exponent:
            try:
                resp.f_1 = rpc026.rsa_encrypt_pkcs1(modulus, exponent, key)
            except Exception:
                log.exception("hello RSA encryption failed")
                return self.codec.bv_null()
        else:
            log.warning("hello missing client RSA key")
            return self.codec.bv_null()
        resp.f_2 = "DanyStand"
        sess.rpc026 = {"key": key, "iv": iv}
        log.info("0.26 hello ok: ip=%s", sess.peer)
        return self.codec.bv_msg(resp)

    def auth_026(self, sess, req, params):
        req_msg = self._parse(b26.GAEBAEBHCEBAAED, params)
        token = req_msg.f_1.f_4 or "test"
        mod = bytes(req_msg.f_2.f_7)
        exp = bytes(req_msg.f_2.f_8)
        log.info("0.26 encryptedAuth token=%r rsa=%s/%s", token, len(mod), len(exp))
        ticket_bv = self._login_token(sess, token)
        ticket = self.codec.parse_str(ticket_bv) or ""
        resp = b26.BHHECFBABDHGBHC()
        if mod and exp:
            try:
                resp.f_2 = rpc026.rsa_encrypt_pkcs1(mod, exp, ticket.encode())
            except Exception:
                log.exception("auth RSA encryption failed")
                return self.codec.bv_null()
        else:
            log.warning("encryptedAuth without client RSA key")
            return self.codec.bv_null()
        if getattr(sess, "rpc026", None) is not None:
            sess.rpc026["auth_ticket"] = ticket
        return self.codec.bv_msg(resp)

    def _bind_ticket(self, sess, ticket):
        p = self.store.player_by_ticket(ticket) if ticket else None
        if p is None and sess.ticket_player:
            p = self.store.get_player(sess.ticket_player)
        if p is None:
            p = self.store.player_by_token("default")
            log.warning("0.26 handshake unknown ticket %r -> default", ticket)
        if p is not None:
            sess.player_id = p["id"]
            sess.authenticated = True
            sess.is_admin = bool(p.get("is_admin"))
            sess.ticket_player = p["id"]
            log.info("0.26 handshake ok player %s", p["id"])
        return p

    def enc_handshake(self, sess, req, params):
        msg = self._parse(b26.GCDGDHAGABEFBHH, params)
        ticket = msg.f_1
        self._bind_ticket(sess, ticket)
        resp = b26.HHGHEGHFHHCHCBC()
        resp.f_1 = ticket
        return self.codec.bv_msg(resp)

    def logout_026(self, sess, req, params):
        sess.authenticated = False
        return self.codec.bv_msg(b26.DHACFFFGECGDBGG())

    # ---- player ----
    def get_player_026(self, sess, req, params):
        return self._wrap_msg(self.get_player(sess, req, []), b26.FDAFCFDGHABFHAD, 1)

    def get_player_by_id_026(self, sess, req, params):
        msg = self._parse(b26.BDHEDHECBEGADEG, params)
        out = self.get_player_by_id(sess, req, [self.codec.bv_str(msg.f_1)])
        return self._wrap_msg(out, b26.GADCDGEDFDAHDED, 1)

    def get_player_by_uid_026(self, sess, req, params):
        msg = self._parse(b26.ACCHCAGGGCHGGBG, params)
        out = self.get_player_by_id(sess, req, [self.codec.bv_str(msg.f_1)])
        return self._wrap_msg(out, b26.FDAHCFDDDGABHDD, 1)

    def get_online_status_026(self, sess, req, params):
        msg = self._parse(b26.HGHBBBGEDFDACCF, params)
        out = self.get_online_status(sess, req, [self.codec.bv_str(msg.f_1)])
        status = self.codec.parse_int(out)
        if status is None:
            status = 0
        return self._wrap_scalar(int(status), b26.EFHCGCEGGAGHHHD, 1)

    def set_player_name_026(self, sess, req, params):
        msg = self._parse(b26.HBCBHHADBFBCEEH, params)
        self.set_player_name(sess, req, [self.codec.bv_str(msg.f_1)])
        return self.codec.bv_msg(b26.BHHFFAEFDADACEC())

    def set_and_get_player_name_026(self, sess, req, params):
        msg = self._parse(b26.FFCFECEBGFAECFF, params)
        out = self.set_and_get_player_name(sess, req, [self.codec.bv_str(msg.f_1)])
        name = self.codec.parse_str(out) or ""
        return self._wrap_scalar(name, b26.AEFAHCCBFBCADGF, 1)

    def set_player_avatar_026(self, sess, req, params):
        msg = self._parse(b26.FGECBCGGGFABEEC, params)
        out = self.set_player_avatar(sess, req, [self.codec.bv_bytes(msg.f_1)])
        avatar = self.codec.parse_str(out) or ""
        return self._wrap_scalar(avatar, b26.EBFAEGHEFACAHFA, 1)

    def set_online_status_026(self, sess, req, params):
        self.set_online_status(sess, req, [])
        return self.codec.bv_msg(b26.FAEGFHEAECAEAAG())

    def set_away_status_026(self, sess, req, params):
        self.set_away_status(sess, req, [])
        return self.codec.bv_msg(b26.EBHGEHDDBCFAEAG())

    def get_player_settings_026(self, sess, req, params):
        out = self.get_player_settings(sess, req, [])
        return self._wrap_msg(out, b26.DEFEHHBGADHAFBA, 1)

    def set_player_settings_026(self, sess, req, params):
        msg = self._parse(b26.GHCEHFFFAEFFCAF, params)
        inner = self.codec.bv_msg(RawMsg(msg.f_1.SerializeToString()))
        self.set_player_settings(sess, req, [inner])
        return self.codec.bv_msg(b26.AGHBBDGCDAEBBFF())

    # ---- game settings ----
    # getGameSettingsEncrypted2 response is wire-compatible with 0.15.6
    # GetGameSettingsResponse; the base handler returns it directly.

    # ---- inventory ----
    def get_inventory_026(self, sess, req, params):
        out = self.get_inventory(sess, req, [])
        return self._wrap_msg(out, b26.GCFCABCCFCHHEGA, 1)

    def _raw_wrap_array(self, bv, cls, field=1):
        items = list(bv.array)
        return self._wrap_repeated(items, cls, field)

    def get_item_definitions_026(self, sess, req, params):
        out = self.get_item_definitions(sess, req, [])
        w = self._raw_wrap_array(out, b26.BCDBEAFEFEGBCFH, 1)
        # optional f2: default string/locale, leave empty
        return w

    def get_item_prop_defs_026(self, sess, req, params):
        return self.codec.bv_msg(b26.AECFCFEDGFBACCH())

    def get_other_items_026(self, sess, req, params):
        return self.codec.bv_msg(b26.GBFFGGEBCECGFGA())

    def get_recipe_state_026(self, sess, req, params):
        return self.codec.bv_msg(b26.FFBDDEDFCBHGACF())

    def get_recipe_status_026(self, sess, req, params):
        resp = b26.GDDGBFFEHGHGGGF()
        return (
            self._wrap_scalar(0, b26.GDDGBFFEHGHGGGF, 1)
            if False
            else self.codec.bv_msg(resp)
        )

    def set_inventory_items_properties_026(self, sess, req, params):
        msg = self._parse(b26.EAGCGFFEECAEEEH, params)
        # 0.26 request: repeated field 1 wraps InventoryItemProperties.
        raw = [m.SerializeToString() for m in msg.f_1]
        bv = self.codec.bv_array(raw)
        self.set_inventory_items_properties(sess, req, [bv])
        return self.codec.bv_msg(b26.EHBCEGCAFBEHAAH())

    def set_inventory_item_flags_026(self, sess, req, params):
        msg = self._parse(b26.EGDEDHGDEDEFEGH, params)
        bv = self._to_old_msg(msg.f_1.SerializeToString())
        self.set_inventory_item_flags(sess, req, [bv])
        return self.codec.bv_msg(b26.HGHEHECCAHCHEGC())

    def _to_old_msg(self, data: bytes):
        # Base handlers parse 0.15.6 messages via codec.parse_msg; pass raw bytes.
        bv = self.codec.bv_null()
        if data:
            bv = self.codec.bv_msg(RawMsg(data))
        return bv

    def buy_inventory_item_026(self, sess, req, params):
        msg = self._parse(b26.FAHDFDGBHFAECGB, params)
        out = self.buy_inventory_item(
            sess,
            req,
            [
                self.codec.bv_int(msg.f_1),
                self.codec.bv_int(msg.f_2),
                self.codec.bv_int(msg.f_3),
                self.codec.bv_bool(msg.f_4),
            ],
        )
        return self._raw_wrap_array(out, b26.DADCDGHBHEGHAEB, 1)

    def sell_inventory_item_026(self, sess, req, params):
        msg = self._parse(b26.DFHHGHDAGBBEGHE, params)
        out = self.sell_inventory_item(
            sess,
            req,
            [
                self.codec.bv_int(msg.f_1),
                self.codec.bv_int(msg.f_2),
                self.codec.bv_int(msg.f_3),
            ],
        )
        return self._wrap_msg(out, b26.DCFECEAHFDFCDHD, 1)

    def consume_inventory_item_026(self, sess, req, params):
        msg = self._parse(b26.DDCEAGEBACGDADG, params)
        out = self.consume_inventory_item(
            sess, req, [self.codec.bv_int(msg.f_1), self.codec.bv_int(msg.f_2)]
        )
        return self._wrap_msg(out, b26.FDGCGHHDEFCECHG, 1)

    def execute_recipe_026(self, sess, req, params):
        msg = self._parse(b26.HBHFHBBBFHFFEDH, params)
        # recipeCode field1, currencies field2(repeated), inventoryItemIds field3
        currencies = [m.SerializeToString() for m in msg.f_2]
        ids = list(msg.f_3)
        out = self.exchange_inventory_items(
            sess,
            req,
            [
                self.codec.bv_str(msg.f_1),
                self.codec.bv_array(currencies),
                self.codec.bv_array([self.codec.bv_int(i).one for i in ids]),
            ],
        )
        return self._wrap_msg(out, b26.CDEBCAEDDBABDEH, 1)

    def mount_inventory_item_026(self, sess, req, params):
        msg = self._parse(b26.HDDCGAEFGHGEAHD, params)
        # request fields: 1 int32 itemId, 2 int32?/currency?, 3 string propertyName
        out = self.mount_inventory_item(
            sess,
            req,
            [self.codec.bv_int(msg.f_1), self.codec.bv_str(msg.f_3)],
        )
        return self._wrap_msg(out, b26.CDCFGDGHABGDFBB, 1)

    def unmount_inventory_item_026(self, sess, req, params):
        msg = self._parse(b26.CCDHCEFBDABAFEF, params)
        bv = self._to_old_msg(msg.f_1.SerializeToString())
        out = self.unmount_inventory_item(sess, req, [bv])
        return self._wrap_msg(out, b26.EEDFFCEAAHACHAB, 1)

    def transfer_inventory_items_026(self, sess, req, params):
        msg = self._parse(b26.CCBAABFEBDAAFDC, params)
        out = self.transfer_inventory_items(
            sess,
            req,
            [
                self.codec.bv_int(msg.f_1),
                self.codec.bv_int(msg.f_2),
                self.codec.bv_int(msg.f_3),
            ],
        )
        return self._raw_wrap_array(out, b26.ACHGFFBBCHFGHCA, 1)

    def trade_inventory_items_026(self, sess, req, params):
        msg = self._parse(b26.ABDEEDABAHFDAGF, params)
        out = self.trade_inventory_items(
            sess,
            req,
            [
                self.codec.bv_int_array(msg.f_1),
                self.codec.bv_array([m.SerializeToString() for m in msg.f_2]),
                self.codec.bv_long(msg.f_3),
                self.codec.bv_int_array(msg.f_4),
                self.codec.bv_array([m.SerializeToString() for m in msg.f_5]),
            ],
        )
        return self._raw_wrap_array(out, b26.CHBADADFEBADEDF, 1)

    def remove_inventory_item_property_026(self, sess, req, params):
        msg = self._parse(b26.HBHCGGAEEDFFDBC, params)
        out = self.remove_inventory_item_property(
            sess, req, [self.codec.bv_int(msg.f_1), self.codec.bv_str(msg.f_2)]
        )
        return self._wrap_msg(out, b26.ACBBBECDFCFBDCH, 1)

    # ---- stats ----
    def get_current_stats_026(self, sess, req, params):
        out = self._stats_msg(self._sess_player(sess))
        return self._wrap_msg(self.codec.bv_msg(out), b26.CCGGGBHDHCGGAEC, 1)

    def get_global_stats_026(self, sess, req, params):
        return self.codec.bv_msg(b26.GHHFABEABEEFEGE())

    def store_stats_026(self, sess, req, params):
        return self.codec.bv_msg(b26.HFHGBFCHBABHCHA())

    def reset_stats_026(self, sess, req, params):
        self.reset_stats(sess, req, [])
        return self.codec.bv_msg(b26.ECFFDFBGDBEADGF())

    def get_player_stats_026(self, sess, req, params):
        p = self._sess_player(sess)
        stats = self._stats_msg(p)
        # response wrapper f1 appears to be a stats-like message
        return self._wrap_msg(self.codec.bv_msg(stats), b26.GDEGABGCEDECFGH, 1)

    # ---- storage ----
    def storage_read_all_026(self, sess, req, params):
        out = self.storage_read_all(sess, req, [])
        return self._raw_wrap_array(out, b26.EHAADFEBBGCEGDH, 1)

    def storage_read_026(self, sess, req, params):
        msg = self._parse(b26.AGBGEAFCGACBBFF, params)
        out = self.storage_read(sess, req, [self.codec.bv_str(msg.f_1)])
        data = self.codec.parse_bytes(out)
        if data is None:
            data = b""
        return self._wrap_scalar(data, b26.GCABHCDGGEDEGDC, 1)

    def storage_write_026(self, sess, req, params):
        msg = self._parse(b26.EEDFHECADAAFGAA, params)
        self.storage_write(
            sess,
            req,
            [self.codec.bv_str(msg.f_1), self.codec.bv_bytes(msg.f_2)],
        )
        return self.codec.bv_msg(b26.DDAFAFGHBGCHDGC())

    def storage_delete_026(self, sess, req, params):
        msg = self._parse(b26.AEHBAABECDDFCGH, params)
        self.storage_delete(sess, req, [self.codec.bv_str(msg.f_1)])
        return self.codec.bv_msg(b26.EHADFFAFEDAGGDC())

    # ---- avatars / friends ----
    def get_avatars_026(self, sess, req, params):
        return self.codec.bv_msg(b26.CBGGAGDCEBCAHEA())

    def get_default_avatars_026(self, sess, req, params):
        return self.codec.bv_msg(b26.AFCAFDHECCACDEA())

    def get_player_friends_ids_026(self, sess, req, params):
        return self.codec.bv_msg(b26.FBHAAGEBAHDBDEG())

    def get_player_friends_026(self, sess, req, params):
        return self.codec.bv_msg(b26.CEDBFFCGGAEBFBA())

    def get_player_friends_count_026(self, sess, req, params):
        return (
            self._wrap_scalar(0, b26.CEDBFFCGGAEBFBA)
            if False
            else self.codec.bv_msg(b26.BEABAHDFFBGCAEH())
        )

    def get_players_count_026(self, sess, req, params):
        count = len(self.store.all_players())
        return self._wrap_scalar(count, b26.FABHCDBFGEADGAG, 1)

    def get_player_friend_by_id_026(self, sess, req, params):
        msg = self._parse(b26.HFAAFCDDHFDCCGD, params)
        out = self.get_player_friend_by_id(sess, req, [self.codec.bv_str(msg.f_1)])
        return self._wrap_msg(out, b26.HAGHGHHFDBCHBCD, 1)

    def search_players_026(self, sess, req, params):
        msg = self._parse(b26.ABEHEGADAAHGFGA, params)
        out = self.search_players(sess, req, [self.codec.bv_str(msg.f_1)])
        return self._raw_wrap_array(out, b26.AEAGAFGCEECHHGG, 1)

    # ---- matchmaking ----
    def mm_request_lobby_list_026(self, sess, req, params):
        out = self.mm_lobby_list(sess, req, [])
        return self._raw_wrap_array(out, b26.EGACEHDFCFCFGDG, 1)

    def mm_create_lobby_026(self, sess, req, params):
        msg = self._parse(b26.FDGGCACHHHDEGHB, params)
        out = self.mm_create_lobby(
            sess,
            req,
            [self.codec.bv_str(msg.f_1), self.codec.bv_int(msg.f_2), self.codec.bv_int(msg.f_3)],
        )
        return self._wrap_msg(out, b26.FHCGFBEDFDADEFC, 1)

    def mm_create_lobby_spec_026(self, sess, req, params):
        msg = self._parse(b26.GFDGDBGCCAEGDFG, params)
        out = self.mm_create_lobby_with_spectators(
            sess,
            req,
            [
                self.codec.bv_str(msg.f_1),
                self.codec.bv_int(msg.f_2),
                self.codec.bv_int(msg.f_3),
                self.codec.bv_int(msg.f_4),
            ],
        )
        return self._wrap_msg(out, b26.FEHEECHDACCAGEA, 1)

    def mm_join_lobby_026(self, sess, req, params):
        msg = self._parse(b26.GADFDEFBBHDAGHB, params)
        out = self.mm_join_lobby(sess, req, [self.codec.bv_str(msg.f_1)])
        return self._wrap_msg(out, b26.ADHDBBADAGCAGHF, 1)

    def mm_join_lobby_as_026(self, sess, req, params):
        msg = self._parse(b26.DDBAAACCEBDBEAH, params)
        out = self.mm_join_lobby_as(
            sess, req, [self.codec.bv_str(msg.f_1), self.codec.bv_int(msg.f_2)]
        )
        return self._wrap_msg(out, b26.DDEHABBFGFDCEFE, 1)

    def mm_leave_lobby_026(self, sess, req, params):
        self.mm_leave_lobby(sess, req, [])
        return self.codec.bv_msg(b26.DBGCBCAACGCABGD())

    def mm_get_lobby_026(self, sess, req, params):
        msg = self._parse(b26.ADHCHCBDBHBCGGB, params)
        out = self.mm_get_lobby(sess, req, [self.codec.bv_str(msg.f_1)])
        return self._wrap_msg(out, b26.GDFGEDCBHBHGCBA, 1)

    def mm_get_lobby_members_026(self, sess, req, params):
        msg = self._parse(b26.CABAFHCFCEBEAEA, params)
        out = self.mm_get_lobby_members(sess, req, [self.codec.bv_str(msg.f_1)])
        return self._raw_wrap_array(out, b26.FBHFDECCFFCAEBH, 1)

    def mm_get_lobby_owner_026(self, sess, req, params):
        msg = self._parse(b26.CDEAACGCCHBGFDD, params)
        out = self.mm_get_lobby_owner(sess, req, [self.codec.bv_str(msg.f_1)])
        return self._wrap_msg(out, b26.HCECGGADFEDHDEE, 1)

    def mm_set_lobby_data_026(self, sess, req, params):
        msg = self._parse(b26.CDABDGEGAAFFBAD, params)
        inner = self.codec.bv_msg(RawMsg(msg.f_1.SerializeToString()))
        self.mm_set_lobby_data(sess, req, [inner])
        return self.codec.bv_msg(b26.CEDCEGCFEAAEDHF())

    def mm_delete_lobby_data_026(self, sess, req, params):
        msg = self._parse(b26.ACACHBBBFCEHDFB, params)
        arr = [self.codec.bv_str(k).one for k in msg.f_1]
        self.mm_delete_lobby_data(sess, req, [self.codec.bv_array(arr)])
        return self.codec.bv_msg(b26.BAACHGAHHGBCHHH())

    def mm_set_lobby_name_026(self, sess, req, params):
        msg = self._parse(b26.CCBDBCGGCEGBEHG, params)
        self.mm_set_lobby_name(sess, req, [self.codec.bv_str(msg.f_1)])
        return self.codec.bv_msg(b26.CCABBEADDGEEBEB())

    def mm_set_lobby_type_026(self, sess, req, params):
        msg = self._parse(b26.HCBCBFEDCHFHAHB, params)
        self.mm_set_lobby_type(sess, req, [self.codec.bv_int(msg.f_1)])
        return self.codec.bv_msg(b26.EDEHCEHACEFHAAG())

    def mm_set_lobby_joinable_026(self, sess, req, params):
        msg = self._parse(b26.CFDHEBAGFAFECGC, params)
        self.mm_set_lobby_joinable(sess, req, [self.codec.bv_bool(msg.f_1)])
        return self.codec.bv_msg(b26.GBAHEEGGCGEBDHG())

    def mm_set_lobby_max_members_026(self, sess, req, params):
        msg = self._parse(b26.EFFHGGEEBFBFHAH, params)
        self.mm_set_lobby_max_members(sess, req, [self.codec.bv_int(msg.f_1)])
        return self.codec.bv_msg(b26.DFBHFGGEHFBCEDG())

    def mm_set_lobby_max_spectators_026(self, sess, req, params):
        msg = self._parse(b26.ECCAEBGBAHBGGAE, params)
        self.mm_set_lobby_max_spectators(sess, req, [self.codec.bv_int(msg.f_1)])
        return self.codec.bv_msg(b26.AFBDGBCEABDEGDF())

    def mm_set_lobby_photon_game_026(self, sess, req, params):
        msg = self._parse(b26.FHBCCHDBBAHCGBD, params)
        inner = self.codec.bv_msg(RawMsg(msg.f_1.SerializeToString()))
        self.mm_set_lobby_photon_game(sess, req, [inner])
        return self.codec.bv_msg(b26.CCGGGBABDEFBDBG())

    def mm_get_lobby_photon_game_026(self, sess, req, params):
        msg = self._parse(b26.AECAAFGBCGABBHB, params)
        out = self.mm_get_lobby_photon_game(
            sess, req, [self.codec.bv_str(msg.f_1)]
        )
        return self._wrap_msg(out, b26.HEGBDGABGGECDGG, 1)

    def mm_set_lobby_game_server_026(self, sess, req, params):
        msg = self._parse(b26.GAGEGBCHEDACGBD, params)
        self.mm_set_lobby_game_server(
            sess, req, [self.codec.bv_str(msg.f_1)]
        )
        return self.codec.bv_msg(b26.GBGDBGEHGHABBHH())

    def mm_get_lobby_game_server_026(self, sess, req, params):
        msg = self._parse(b26.EHGBGFHEDGHEECC, params)
        out = self.mm_get_lobby_game_server(
            sess, req, [self.codec.bv_str(msg.f_1)]
        )
        return self._wrap_msg(out, b26.EHCDEGEGCACDCGG, 1)

    def mm_invite_player_026(self, sess, req, params):
        msg = self._parse(b26.AHGCDDDBGDABEGH, params)
        self.mm_invite_player(sess, req, [self.codec.bv_str(msg.f_1)])
        return self.codec.bv_msg(b26.FGCGHAGGDAHAAAB())

    def mm_invite_player_as_026(self, sess, req, params):
        msg = self._parse(b26.FBECAGHHFHBBHDD, params)
        self.mm_invite_player_as(
            sess, req, [self.codec.bv_str(msg.f_1), self.codec.bv_int(msg.f_2)]
        )
        return self.codec.bv_msg(b26.CDFGCEABBBACHHB())

    def mm_revoke_invite_026(self, sess, req, params):
        msg = self._parse(b26.AHEEEBHFFEEBDGD, params)
        self.mm_revoke_invite(sess, req, [self.codec.bv_str(msg.f_1)])
        return self.codec.bv_msg(b26.GCEDHCDHHGCHCEE())

    def mm_refuse_invite_026(self, sess, req, params):
        msg = self._parse(b26.FCDFDCGDAEFGABE, params)
        self.mm_refuse_invite(sess, req, [self.codec.bv_str(msg.f_1)])
        return self.codec.bv_msg(b26.AGFCAADAEBAADGG())

    def mm_change_player_type_026(self, sess, req, params):
        msg = self._parse(b26.EAAGEBCBFAAFDHD, params)
        self.mm_change_lobby_player_type(sess, req, [self.codec.bv_int(msg.f_1)])
        return self.codec.bv_msg(b26.HAHEBGHCEFFAACH())

    def mm_change_other_type_026(self, sess, req, params):
        msg = self._parse(b26.FCFEBAECABEHFDD, params)
        self.mm_change_lobby_other_player_type(
            sess, req, [self.codec.bv_str(msg.f_1), self.codec.bv_int(msg.f_2)]
        )
        return self.codec.bv_msg(b26.EBGHGEAAACCDAGH())

    def mm_kick_player_026(self, sess, req, params):
        msg = self._parse(b26.EFCHEFABFAGEBHB, params)
        self.mm_kick_player(sess, req, [self.codec.bv_str(msg.f_1)])
        return self.codec.bv_msg(b26.CCCFCAFFFHHGAGH())

    def mm_set_lobby_owner_026(self, sess, req, params):
        msg = self._parse(b26.DADCAECHBDCHEFH, params)
        self.mm_set_lobby_owner(sess, req, [self.codec.bv_str(msg.f_1)])
        return self.codec.bv_msg(b26.HDHEAAFDHFCABGC())

    def mm_send_lobby_chat_026(self, sess, req, params):
        msg = self._parse(b26.GGDGFFEGABHDBAH, params)
        self.mm_send_lobby_chat(sess, req, [self.codec.bv_str(msg.f_1)])
        return self.codec.bv_msg(b26.BBFBCHFBDCBEAFG())

    def mm_invites_026(self, sess, req, params):
        return self.codec.bv_msg(b26.AGFCHAGAHBADAHD())

    def mm_start_026(self, sess, req, params):
        msg = self._parse(b26.FDAGDDCDACCBDDC, params)
        p = self._sess_player(sess)
        if p is None:
            return self.codec.bv_null()
        profile = msg.f_1
        group_id = msg.f_3 or p["id"]
        groups = self.store.data.setdefault("mm_v2", {})
        task_id = int(groups.get("next_task", 1))
        groups["next_task"] = task_id + 1
        match_id = f"mm_{p['id']}_{task_id}"
        groups[task_id] = {
            "player_id": p["id"],
            "match_id": match_id,
            "profile": profile,
        }
        self.store.save()
        listener = "MatchmakingRemoteListener"
        try:
            progress = self.bolt.OnMatchmakingProgressEvent(
                taskId=task_id,
                matchGroup=self.bolt.MmMatchGroup(filterCondition=profile),
            )
            self._emit(
                [p["id"]],
                listener,
                "onMatchmakingProgress",
                [self.codec.bv_msg(progress)],
            )
        except Exception:
            log.exception("0.26 matchmaking progress event failed")
        try:
            team = self.bolt.MmTeamGroup(
                groups=[self.bolt.MmGroup(players=[self._mm_v2_player_proto(p)])]
            )
            mg = self.bolt.MmMatchGroup(teams=[team], filterCondition=profile)
            done = self.bolt.OnMatchmakingDoneEvent(id=match_id, matchGroup=mg)
            self._emit(
                [p["id"]], listener, "onMatchmakingDone", [self.codec.bv_msg(done)]
            )
        except Exception:
            log.exception("0.26 matchmaking done event failed")
        log.info(
            "0.26 mm start player=%s task=%s match=%s group=%s",
            p["id"],
            task_id,
            match_id,
            group_id,
        )
        return self.codec.bv_null()

    def mm_confirm_026(self, sess, req, params):
        return self.mm_v2_confirm(sess, req, [])

    def mm_cancel_026(self, sess, req, params):
        return self.mm_v2_cancel(sess, req, [])

    def global_chat_send_026(self, sess, req, params):
        msg = self._parse(b26.FBFCFFDACCCEGHB, params)
        self.global_chat_send(
            sess, req, [self.codec.bv_str(msg.f_1), self.codec.bv_str(msg.f_2)]
        )
        return self.codec.bv_msg(b26.FEGACEDGAHEACEE())

    def get_clan_026(self, sess, req, params):
        out = self.get_clan(sess, req, [])
        return self._wrap_msg(out, b26.EEEEFEABEDBFGHF, 1)

    def get_clan_by_tag_026(self, sess, req, params):
        msg = self._parse(b26.AHGHHEHBGBBCBCA, params)
        tag = msg.f_1.strip().lower()
        w = b26.HBBGEADBBBCDEFD()
        for c in self.store.data.get("clans", {}).values():
            if str(c.get("tag", "")).lower() == tag:
                w.f_1.CopyFrom(b26.AFACAHHEEECGACB.FromString(self._clan_proto(c).SerializeToString()))
                break
        return self.codec.bv_msg(w)

    def get_clan_by_id_026(self, sess, req, params):
        msg = self._parse(b26.AFGBDGHDFDACEAC, params)
        out = self.get_clan_by_id(sess, req, [self.codec.bv_str(msg.f_1)])
        return self._wrap_msg(out, b26.GBDDBEGGCCGDDAD, 1)

    def get_clan_members_026(self, sess, req, params):
        out = self.get_clan_members(sess, req, [])
        return self._raw_wrap_array(out, b26.HGCHCFGBABBBBCE, 1)

    def get_clan_members_by_id_026(self, sess, req, params):
        msg = self._parse(b26.GEEEBGGBGBBEGEE, params)
        out = self.get_clan_members_by_id(
            sess, req, [self.codec.bv_str(msg.f_1)]
        )
        return self._raw_wrap_array(out, b26.FGHHAAACAHHHGFB, 1)

    def get_clan_settings_026(self, sess, req, params):
        out = self.get_clan_settings(sess, req, [])
        return self._wrap_msg(out, b26.EDAFGCEECCFBEHE, 1)

    def get_clan_roles_026(self, sess, req, params):
        out = self.get_clan_roles(sess, req, [])
        return self._raw_wrap_array(out, b26.DFBAACHCBEEHCDH, 1)

    def get_recommended_clans_026(self, sess, req, params):
        msg = self._parse(b26.BEBGGEGEAABEEBE, params)
        out = self.get_recommended_clans(
            sess, req, [self.codec.bv_int(msg.f_1)]
        )
        return self._raw_wrap_array(out, b26.HHHHHCDCCFAAGFG, 1)

    def find_clan_026(self, sess, req, params):
        msg = self._parse(b26.CFBAGACHBFAEDCB, params)
        out = self.find_clan(
            sess,
            req,
            [
                self.codec.bv_str(msg.f_1),
                self.codec.bv_int(msg.f_2),
                self.codec.bv_int(msg.f_3),
            ],
        )
        return self._raw_wrap_array(out, b26.EFBEFABDBECBEDH, 1)

    def create_clan_026(self, sess, req, params):
        msg = self._parse(b26.CFHCGDBBFBBBCHD, params)
        out = self.create_clan(
            sess,
            req,
            [
                self.codec.bv_str(msg.f_1),
                self.codec.bv_str(msg.f_2),
                self.codec.bv_int(msg.f_3),
            ],
        )
        return self._wrap_msg(out, b26.BBEBHCBBGCCCHHA, 1)

    def get_clan_chat_messages_026(self, sess, req, params):
        cls = (
            b26.CCFHCDBDHEEHHDE
            if req.methodName == "getClanChatMessages2"
            else b26.GDDFFBHAGGFFFBB
        )
        msg = b26.DBDGBGFDCGHEBBD()
        if params and not params[0].isNull and params[0].one:
            msg.ParseFromString(params[0].one)
        out = self.get_clan_chat_messages(
            sess, req, [self.codec.bv_int(msg.f_1), self.codec.bv_int(msg.f_2)]
        )
        return self._raw_wrap_array(out, cls, 1)

    def get_clan_log_messages_026(self, sess, req, params):
        out = self.get_clan_log_messages(sess, req, [])
        return self._raw_wrap_array(out, b26.EHEBAABDGDHHBFD, 1)

    def send_clan_chat_message_026(self, sess, req, params):
        msg = self._parse(b26.GFFHHGADCGCBHHB, params)
        self.send_clan_chat_message(sess, req, [self.codec.bv_str(msg.f_1)])
        return self.codec.bv_msg(b26.FGHCGBFAEECBCHD())

    def get_marketplace_settings_026(self, sess, req, params):
        out = self.get_marketplace_settings(sess, req, [])
        return self._wrap_msg(out, b26.CEGBEHFGBABBGDC, 1)
