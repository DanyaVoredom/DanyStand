"""RPC service handlers for Standoff 2 0.11.0 prototype server."""

import json
import logging
import time
import uuid

from . import rpc026
from .items_0156 import ITEMS as ITEMS_0156
from .schema import load_schema
from .skins import skins_for_version

log = logging.getLogger("so2.handlers")

# 0.15.6 marks these RpcAttribute methods as encrypted. The same fixed
# AES-128-CBC key/IV baked into the client is used for every request/response
# BinaryValue; there is no hello/session key in 0.15.6.
ENCRYPTED_METHODS_0156 = frozenset(
    {
        ("TestAuthRemoteService", "encryptedAuth"),
        ("GoogleAuthRemoteService", "encryptedAuth"),
        ("FacebookAuthRemoteService", "encryptedAuth"),
        ("GameCenterAuthRemoteService", "encryptedAuth"),
        ("HuaweiAuthRemoteService", "encryptedAuth"),
        ("AppleIdAuthRemoteService", "encryptedAuth"),
        ("GameSettingsRemoteService", "getGameSettingsEncrypted"),
    }
)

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


# InventoryId constants present in the 0.11.0 enum but missing from the OBB
# SkinDefinition assets; map them to real assets so the client never looks up a
# missing definition.
_MISSING_SKIN_ALIASES = {
    11003: 11001,
    11004: 11005,
    41602: 41601,
    41604: 41601,
    43501: 43502,
    45201: 52001,
    46004: 46001,
    46005: 46002,
    51005: 51007,
    72001: 72002,
    72005: 72002,
}


_EXTRA_0156_NAMES = {
    100: "Medal Assistance Bronze",
    101: "Medal Assistance Silver",
    102: "Medal Assistance Gold",
    103: "Medal Assistance Platinum",
    104: "Medal Assistance Brilliant",
    305: "Scorpion Case",
    405: "Scorpion Box",
    501: "Gift New Year 2019",
    601: "2 Years Event Gold Pass",
    602: "New Year Madness 2020 Gold Pass",
    603: "Project Z9 Gold Pass",
    604: "Revival Gold Pass",
    605: "New Year 2021 Gold Pass",
    606: "Four Year Gold Pass",
    701: "Halloween 2019 Stickers Pack",
    702: "Rainbow Stickers Pack",
    801: "500 XP",
    802: "1000 XP",
    901: "Halloween 2020 Charms Pack",
}


def _extra_0156_items():
    """All InventoryId entries from 0.15.6 enum, with readable names for key items."""
    return [
        (def_id, _EXTRA_0156_NAMES.get(def_id, name))
        for def_id, name in ITEMS_0156
    ]


class Handlers:
    def __init__(self, store, config, version="0.11.0", schema=None):
        self.store = store
        self.config = config
        self.version = version
        self.schema = schema or load_schema(version)
        self.rpc = self.schema.rpc
        self.bolt = self.schema.bolt
        self.codec = self.schema.codec
        self.skins = skins_for_version(version)
        self.table = {}
        self._register()
        try:
            self._ensure_dev_setup()
        except Exception:
            log.exception("dev setup failed")

    def reg(self, service, method):
        def deco(fn):
            self.table[(service, method)] = fn
            return fn

        return deco

    def _register(self):
        t = self.table
        t[("TestAuthRemoteService", "auth")] = self.auth_test
        t[("TestAuthRemoteService", "authSecured")] = self.auth_test_secured
        t[("TestAuthRemoteService", "authSecuredLocalized")] = (
            self.auth_test_secured_localized
        )
        t[("TestAuthRemoteService", "encryptedAuth")] = self.auth_test_encrypted
        t[("GoogleAuthRemoteService", "protoAuthSecured")] = self.auth_google
        t[("GoogleAuthRemoteService", "protoAuth")] = self.auth_google
        t[("GoogleAuthRemoteService", "auth")] = self.auth_google
        t[("GoogleAuthRemoteService", "encryptedAuth")] = self.auth_google_encrypted
        t[("FacebookAuthRemoteService", "protoAuthSecured")] = self.auth_facebook
        t[("FacebookAuthRemoteService", "protoAuth")] = self.auth_facebook
        t[("FacebookAuthRemoteService", "auth")] = self.auth_facebook
        t[("TwitterAuthRemoteService", "encryptedAuth")] = self.auth_facebook
        t[("GameCenterAuthRemoteService", "auth")] = self.auth_gamecenter
        t[("GameCenterAuthRemoteService", "authLocalized")] = self.auth_gamecenter
        t[("GameCenterAuthRemoteService", "protoAuthSecured")] = self.auth_gamecenter
        t[("GameCenterAuthRemoteService", "encryptedAuth")] = (
            self.auth_gamecenter_encrypted
        )
        t[("HandshakeRemoteService", "protoHandshake")] = self.handshake
        t[("HandshakeRemoteService", "handshake")] = self.handshake
        t[("HandshakeRemoteService", "logout")] = self.logout
        t[("PlayerRemoteService", "getPlayer")] = self.get_player
        t[("PlayerRemoteService", "getPlayerById")] = self.get_player_by_id
        t[("PlayerRemoteService", "getOnlineStatus")] = self.get_online_status
        t[("PlayerRemoteService", "setPlayerName")] = self.set_player_name
        t[("PlayerRemoteService", "setAndGetPlayerName")] = self.set_and_get_player_name
        t[("PlayerRemoteService", "getPlayerSettings")] = self.get_player_settings
        t[("PlayerRemoteService", "setPlayerSettings")] = self.set_player_settings
        t[("PlayerRemoteService", "setPlayerAvatar")] = self.set_player_avatar
        t[("PlayerRemoteService", "setPlayerFirebaseToken")] = self.ok_null
        t[("PlayerRemoteService", "setOnlineStatus")] = self.set_online_status
        t[("PlayerRemoteService", "setAwayStatus")] = self.set_away_status
        t[("PlayerRemoteService", "banMe")] = self.ok_null
        t[("GameSettingsRemoteService", "getGameSettings")] = self.get_game_settings
        t[("GameSettingsRemoteService", "getGameSettingsEncrypted")] = (
            self.get_game_settings_encrypted
        )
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
        t[("InventoryRemoteService", "setInventoryItemFlags")] = (
            self.set_inventory_item_flags
        )
        t[("InventoryRemoteService", "setInventoryItemsProperties")] = (
            self.set_inventory_items_properties
        )
        t[("InventoryRemoteService", "buyInventoryItem")] = self.buy_inventory_item
        t[("InventoryRemoteService", "sellInventoryItem")] = self.sell_inventory_item
        t[("InventoryRemoteService", "consumeInventoryItem")] = (
            self.consume_inventory_item
        )
        t[("InventoryRemoteService", "exchangeInventoryItems")] = (
            self.exchange_inventory_items
        )
        t[("InventoryRemoteService", "executeRecipe")] = self.exchange_inventory_items
        t[("StorageRemoteService", "readAllFiles")] = self.storage_read_all
        t[("StorageRemoteService", "readFile")] = self.storage_read
        t[("StorageRemoteService", "writeFile")] = self.storage_write
        t[("StorageRemoteService", "deleteFile")] = self.storage_delete
        t[("BoltRemoteService", "systemTime")] = self.system_time
        t[("BoltRemoteService", "subscribe")] = self.ok_null
        t[("BoltRemoteService", "unsubscribe")] = self.ok_null
        t[("GlobalChatRemoteService", "sendGlobalChatMessage")] = self.global_chat_send
        t[("HackDetectionRemoteService", "hackDetection")] = self.ok_null
        t[("HackDetectionRemoteService", "systemTime")] = self.system_time
        t[("AnalyticsRemoteService", "event")] = self.ok_null
        t[("AdsRemoteService", "giveAdReward")] = self.ok_null
        t[("AvatarRemoteService", "getAvatars")] = self.get_avatars
        t[("ChatRemoteService", "getUnreadChatUsersCount")] = self.zero_int
        t[("ChatRemoteService", "getChatUsers")] = self.empty_array
        t[("ClanMessagesRemoteService", "getUnreadChatMessagesCount")] = self.zero_int
        t[("ClanMessagesRemoteService", "getUnreadLogMessagesCount")] = self.zero_int
        t[("ClanMessagesRemoteService", "getClanChatMessages")] = (
            self.get_clan_chat_messages
        )
        t[("ClanMessagesRemoteService", "getClanMessages")] = (
            self.get_clan_chat_messages
        )
        t[("ClanMessagesRemoteService", "getClanLogMessages")] = (
            self.get_clan_log_messages
        )
        t[("ClanMessagesRemoteService", "sendClanChatMessage")] = (
            self.send_clan_chat_message
        )
        t[("ClanMessagesRemoteService", "readClanChatMessages")] = self.ok_null
        t[("ClanMessagesRemoteService", "readClanLogMessages")] = self.ok_null
        t[("ClanRemoteService", "getClanSettings")] = self.get_clan_settings
        t[("ClanRemoteService", "getClan")] = self.get_clan
        t[("ClanRemoteService", "getClanById")] = self.get_clan_by_id
        t[("ClanRemoteService", "getRoles")] = self.get_clan_roles
        t[("ClanRemoteService", "getPlayerInviteRequestsCount")] = self.zero_int
        t[("ClanRemoteService", "getPlayerClosedJoinRequestsCount")] = self.zero_int
        t[("ClanRemoteService", "getClanJoinRequestsCount")] = self.zero_int
        t[("ClanRemoteService", "getClanClosedInviteRequestsCount")] = self.zero_int
        t[("ClanRemoteService", "getClanMembers")] = self.get_clan_members
        t[("ClanRemoteService", "getClanMembersById")] = self.get_clan_members_by_id
        t[("ClanRemoteService", "getClanInviteRequests")] = self.empty_array
        t[("ClanRemoteService", "getClanJoinRequests")] = self.empty_array
        t[("ClanRemoteService", "getPlayerInviteRequests")] = self.empty_array
        t[("ClanRemoteService", "getPlayerJoinRequests")] = self.empty_array
        t[("ClanRemoteService", "getRecommendedClans")] = self.get_recommended_clans
        t[("ClanRemoteService", "findClan")] = self.find_clan
        t[("ClanRemoteService", "createClan")] = self.create_clan
        t[("ClanRemoteService", "validateClanTag")] = self.validate_clan_tag
        t[("ClanRemoteService", "validateClanName")] = self.validate_clan_name
        t[("ClanRemoteService", "leaveClan")] = self.leave_clan
        t[("ClanRemoteService", "setClanDescription")] = self.set_clan_description
        t[("ClanRemoteService", "changeClanType")] = self.change_clan_type
        t[("ClanRemoteService", "renameClan")] = self.rename_clan
        t[("ClanRemoteService", "setClanAvatar")] = self.set_clan_avatar
        t[("ClanRemoteService", "requestToJoinClan")] = self.ok_null
        t[("ClanRemoteService", "declineJoinRequest")] = self.ok_null
        t[("ClanRemoteService", "cancelJoinRequest")] = self.ok_null
        t[("ClanRemoteService", "declineInviteRequest")] = self.ok_null
        t[("ClanRemoteService", "cancelInviteRequest")] = self.ok_null
        t[("ClanRemoteService", "DeleteClosedJoinRequest")] = self.ok_null
        t[("ClanRemoteService", "DeleteClosedInviteRequest")] = self.ok_null
        t[("ClanRemoteService", "kickMember")] = self.kick_clan_member
        t[("ClanRemoteService", "inviteToClan")] = self.ok_null
        t[("ClanRemoteService", "assignRoleToMember")] = self.ok_null
        t[("ClanRemoteService", "assignLeaderRole")] = self.ok_null
        t[("ClanRemoteService", "increaseMaxMembersCount")] = (
            self.increase_max_members_count
        )
        t[("FriendsRemoteService", "getPlayerFriendsIds")] = self.empty_array
        t[("FriendsRemoteService", "getPlayerFriends")] = self.empty_array
        t[("FriendsRemoteService", "getPlayerFriendsCount")] = self.zero_long
        t[("FriendsRemoteService", "getAvatars")] = self.empty_array
        t[("FriendsRemoteService", "getPlayerById")] = self.get_player_by_id
        t[("FriendsRemoteService", "getPlayer")] = self.get_player_by_id
        t[("FriendsRemoteService", "getPlayerFriendById")] = (
            self.get_player_friend_by_id
        )
        t[("FriendsRemoteService", "getPlayerFriend")] = self.get_player_friend_by_id
        t[("FriendsRemoteService", "getOnlineStatus")] = self.get_online_status
        t[("FriendsRemoteService", "searchPlayers")] = self.search_players
        t[("FriendsRemoteService", "getPlayersCount")] = self.zero_long
        t[("MarketplaceRemoteService", "getMarketplaceSettings")] = (
            self.get_marketplace_settings
        )
        t[("MarketplaceRemoteService", "getPlayerOpenRequests")] = self.empty_array
        t[("MarketplaceRemoteService", "getPlayerProcessingRequest")] = self.empty_array
        t[("MarketplaceRemoteService", "getPlayerClosedRequestsCount")] = self.zero_int
        t[("MarketplaceRemoteService", "getPlayerClosedRequests")] = self.empty_array
        t[("MarketplaceRemoteService", "getTrades")] = self.empty_array
        t[("MarketplaceRemoteService", "getTrade")] = self.ok_null
        t[("MarketplaceRemoteService", "getTradeOpenPurchaseRequests")] = (
            self.empty_array
        )
        t[("MarketplaceRemoteService", "getTradeOpenSaleRequests")] = self.empty_array
        t[("MarketplaceRemoteService", "cancelRequest")] = self.ok_null
        t[("MarketplaceRemoteService", "createPurchaseRequest")] = self.empty_str
        t[("MarketplaceRemoteService", "createPurchaseRequestBySale")] = self.empty_str
        t[("MarketplaceRemoteService", "createSaleRequest")] = self.empty_str
        t[("MatchmakingRemoteService", "getInvitesToLobby")] = self.mm_invites_to_lobby
        t[("MatchmakingRemoteService", "requestLobbyList")] = self.mm_lobby_list
        t[("MatchmakingRemoteService", "createLobby")] = self.mm_create_lobby
        t[("MatchmakingRemoteService", "createLobbyWithSpectators")] = (
            self.mm_create_lobby_with_spectators
        )
        t[("MatchmakingRemoteService", "getLobby")] = self.mm_get_lobby
        t[("MatchmakingRemoteService", "joinLobby")] = self.mm_join_lobby
        t[("MatchmakingRemoteService", "joinLobbyAs")] = self.mm_join_lobby_as
        t[("MatchmakingRemoteService", "leaveLobby")] = self.mm_leave_lobby
        t[("MatchmakingRemoteService", "setLobbyData")] = self.mm_set_lobby_data
        t[("MatchmakingRemoteService", "deleteLobbyData")] = self.mm_delete_lobby_data
        t[("MatchmakingRemoteService", "getLobbyMembers")] = self.mm_get_lobby_members
        t[("MatchmakingRemoteService", "getLobbyOwner")] = self.mm_get_lobby_owner
        t[("MatchmakingRemoteService", "setLobbyOwner")] = self.mm_set_lobby_owner
        t[("MatchmakingRemoteService", "setLobbyName")] = self.mm_set_lobby_name
        t[("MatchmakingRemoteService", "setLobbyType")] = self.mm_set_lobby_type
        t[("MatchmakingRemoteService", "setLobbyJoinable")] = self.mm_set_lobby_joinable
        t[("MatchmakingRemoteService", "setLobbyMaxMembers")] = (
            self.mm_set_lobby_max_members
        )
        t[("MatchmakingRemoteService", "setLobbyMaxSpectators")] = (
            self.mm_set_lobby_max_spectators
        )
        t[("MatchmakingRemoteService", "setLobbyPhotonGame")] = (
            self.mm_set_lobby_photon_game
        )
        t[("MatchmakingRemoteService", "getLobbyPhotonGame")] = (
            self.mm_get_lobby_photon_game
        )
        t[("MatchmakingRemoteService", "setLobbyGameServer")] = (
            self.mm_set_lobby_game_server
        )
        t[("MatchmakingRemoteService", "getLobbyGameServer")] = (
            self.mm_get_lobby_game_server
        )
        t[("MatchmakingRemoteService", "invitePlayerToLobby")] = self.mm_invite_player
        t[("MatchmakingRemoteService", "invitePlayerToLobbyAs")] = (
            self.mm_invite_player_as
        )
        t[("MatchmakingRemoteService", "refuseInvitationToLobby")] = (
            self.mm_refuse_invite
        )
        t[("MatchmakingRemoteService", "revokePlayerInvitationToLobby")] = (
            self.mm_revoke_invite
        )
        t[("MatchmakingRemoteService", "changeLobbyPlayerType")] = (
            self.mm_change_lobby_player_type
        )
        t[("MatchmakingRemoteService", "changeLobbyOtherPlayerType")] = (
            self.mm_change_lobby_other_player_type
        )
        t[("MatchmakingRemoteService", "kickPlayerFromLobby")] = self.mm_kick_player
        t[("MatchmakingRemoteService", "sendLobbyChatMsg")] = self.mm_send_lobby_chat
        t[("MatchmakingRemoteService", "getGameServerDetails")] = self.ok_null
        t[("MatchmakingRemoteService", "getGameServerPlayers")] = self.empty_array
        t[("MatchmakingRemoteService", "requestInternetServerList")] = self.empty_array
        t[("MatchmakingRemoteService", "start")] = self.mm_v2_start
        t[("MatchmakingRemoteService", "confirm")] = self.mm_v2_confirm
        t[("MatchmakingRemoteService", "cancel")] = self.mm_v2_cancel

        game_event_handlers = (
            ("GameEventRemoteService", "saveChallenge", None),
            ("GameEventRemoteService", "saveChallenge2", None),
            (
                "GameEventRemoteService",
                "getCurrentGameEvents",
                "GetCurrentGameEventsResponse",
            ),
            (
                "GameEventRemoteService",
                "getPlayerCurrentGameEvents",
                "GetCurrentGameEventsResponse",
            ),
            (
                "GameEventRemoteService",
                "progressGameEvent",
                "ProgressGameEventResponse",
            ),
            (
                "GameEventRemoteService",
                "getCurrentChallenges",
                "GetCurrentChallengesResponse",
            ),
            (
                "GameEventRemoteService",
                "getAllChallenges",
                "GetAllChallengesResponse",
            ),
            (
                "GameEventRemoteService",
                "setChallengeProgress",
                "ProgressChallengeResponse",
            ),
            (
                "GamePassRemoteService",
                "getCurrentGameEvents",
                "GetCurrentGameEventsResponse",
            ),
            (
                "GamePassRemoteService",
                "progressGameEvent",
                "ProgressGameEventResponse",
            ),
            ("GameSeasonRemoteService", "getGameSeasons", "GetGameSeasonsResponse"),
        )
        for service, method, msg_name in game_event_handlers:
            if msg_name is None:
                t[(service, method)] = self.ok_null
            elif hasattr(self.bolt, msg_name):
                t[(service, method)] = self._empty_msg_handler(msg_name)

        t[("PlayerRemoteService", "getCurrentPlayer")] = self.get_player
        t[("NewsFeedRemoteService", "getItems")] = self.empty_array
        t[("NewsFeedRemoteService", "sendNews")] = self.ok_null
        for service, method, msg_name in (
            ("RateGameRemoteService", "getLastRateGame", "GetLastRateGameResponse"),
            ("RateGameRemoteService", "askLater", "AskLaterResponse"),
            ("RateGameRemoteService", "dontAskLater", "DontAskLaterResponse"),
            ("RateGameRemoteService", "rateGame", "RateGameResponse"),
            (
                "SeasonalStatsRemoteService",
                "getStatsForSeason",
                "GetPlayerStatsForSeasonResponse",
            ),
            (
                "SeasonalStatsRemoteService",
                "getPlayerStatsForSeason",
                "GetPlayerStatsForSeasonResponse",
            ),
            (
                "SpecialOffersRemoteService",
                "getSpecialOffers",
                "GetSpecialOffersResponse",
            ),
            (
                "OffersRemoteService",
                "getSpecialOffers",
                "GetSpecialOffersResponse",
            ),
            (
                "ClanMemberStatsRemoteService",
                "getCurrentClanMemberStats",
                "GetCurrentClanMemberStatsResponse",
            ),
            (
                "ClanMemberStatsRemoteService",
                "getClanMembersStats",
                "GetClanMembersStatsResponse",
            ),
            (
                "ClanMemberStatsRemoteService",
                "saveCurrentClanMemberStats",
                "SaveCurrentClanMemberStatsResponse",
            ),
            (
                "ClanStatsRemoteService",
                "getCurrentClanStats",
                "GetCurrentClanStatsResponse",
            ),
            ("ClanStatsRemoteService", "getClanStats", "GetClanStatsResponse"),
            (
                "LeaderboardRemoteService",
                "getClanLeaderboard",
                "GetClanLeaderboardResponse",
            ),
            ("LeaderboardRemoteService", "getClanRank", "GetClanRankResponse"),
            (
                "LeaderboardRemoteService",
                "getPlayerLeaderboard",
                "GetPlayerLeaderboardResponse",
            ),
            ("LeaderboardRemoteService", "getPlayerRank", "GetPlayerRankResponse"),
            ("MatchesRemoteService", "getClanMatches", "GetClanMatchesResponse"),
            ("MatchesRemoteService", "getMatch", "GetMatchResponse"),
            (
                "MatchesRemoteService",
                "getCurrentPlayerLastMatch",
                "GetCurrentPlayerLastMatchResponse",
            ),
            ("MatchesRemoteService", "getClanLastMatch", "GetClanLastMatchResponse"),
            ("MatchesRemoteService", "getPlayerMatches", "GetPlayerMatchesResponse"),
            (
                "MatchesRemoteService",
                "getPlayerLastMatch",
                "GetPlayerLastMatchResponse",
            ),
        ):
            if hasattr(self.bolt, msg_name):
                t[(service, method)] = self._empty_msg_handler(msg_name)

    # ---- helpers ----
    def _empty_msg_handler(self, msg_name):
        msg_cls = getattr(self.bolt, msg_name)

        def handler(sess, req, params):
            return self.codec.bv_msg(msg_cls())

        return handler

    def ok_null(self, sess, req, params):
        return self.codec.bv_null()

    def zero_int(self, sess, req, params):
        return self.codec.bv_int(0)

    def zero_long(self, sess, req, params):
        return self.codec.bv_long(0)

    def empty_array(self, sess, req, params):
        return self.codec.bv_array([])

    def empty_str(self, sess, req, params):
        return self.codec.bv_str("")

    def system_time(self, sess, req, params):
        return self.codec.bv_long(int(time.time() * 1000))

    def _sess_player(self, sess):
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p is None:
            p = self.store.player_by_token("default")
        return p

    def _emit(self, player_ids, listener, event, params):
        if listener == "MatchmakingRemoteEventListener":
            log.info("lobby event %s -> %s", event, list(player_ids or []))
        srv = getattr(self, "rpc_server", None)
        if srv is not None:
            srv.push_event(player_ids, listener, event, params, version=self.version)

    def _emit_all(self, listener, event, params):
        srv = getattr(self, "rpc_server", None)
        if srv is not None:
            srv.push_event_to_all(listener, event, params, version=self.version)

    def _lobby_participant_ids(self, lob):
        ids = []
        for pid in (
            [lob.get("owner_player_id")]
            + list(lob.get("members", []))
            + list(lob.get("spectators", []))
        ):
            if pid and pid not in ids:
                ids.append(pid)
        return ids

    def _bv_byte(self, value):
        return self.rpc.BinaryValue(
            isNull=False,
            one=self.rpc.Byte(value=bytes([int(value) & 0xFF])).SerializeToString(),
        )

    def _play_in_game_msg(self, lobby_id=""):
        return self.bolt.PlayInGame(
            gameCode="standoff2",
            gameVersion=self.version,
            lobbyId=str(lobby_id or ""),
        )

    def _player_friend_msg(self, p, status=0, play_in_game=None):
        return self.bolt.PlayerFriend(
            player=self._player_msg(p, play_in_game=play_in_game),
            relationshipStatus=int(status),
            lastRelationshipUpdate=0,
        )

    def _grant_all_skins(self, p):
        items = p.setdefault("items", [])
        changed = False
        for it in items:
            d = int(it.get("def_id", 0))
            if d in _MISSING_SKIN_ALIASES:
                it["def_id"] = _MISSING_SKIN_ALIASES[d]
                changed = True
        owned = {int(it.get("def_id", 0)) for it in items}
        missing = [skin for skin in self.skins if skin[0] not in owned]
        if not missing:
            if changed:
                self.store.save()
            return
        now = int(time.time() * 1000)
        for skin_id, _name, _weapon, _coll, _rarity, _st in missing:
            item_id = int(self.store.data.get("next_item", 1))
            self.store.data["next_item"] = item_id + 1
            items.append(
                {
                    "id": item_id,
                    "def_id": int(skin_id),
                    "quantity": 1,
                    "flags": 0,
                    "date": now,
                }
            )
        self.store.save()

    def _grant_dev_privileges(self, p):
        if not p:
            return
        cur = p.setdefault("currencies", {})
        cur["101"] = max(int(float(cur.get("101", 0))), 999999999)
        cur["102"] = max(int(float(cur.get("102", 0))), 999999999)
        p["is_admin"] = True
        if p.get("name") == "dev" or p.get("id") == "dev":
            p["is_dev"] = True
        p.setdefault("stats", {})
        self._grant_all_skins(p)
        self.store.save()

    def _ensure_dev_setup(self):
        with self.store.lock:
            players = self.store.data["players"]
            admin_p = self.store.admin_player() if self.store.admin else None
            if admin_p is None:
                return
            old_id = admin_p.get("id")
            existing_dev = players.get("dev")
            if existing_dev is not None and existing_dev is not admin_p:
                players.pop("dev", None)
            if old_id != "dev":
                players.pop(old_id, None)
                admin_p["id"] = "dev"
                players["dev"] = admin_p
            admin_p["id"] = "dev"
            admin_p["uid"] = "dev"
            admin_p["name"] = self.store.admin_nickname() or admin_p.get(
                "name", "DanyaVoredom"
            )
            admin_p["clan_id"] = "c_dev"
            self._grant_dev_privileges(admin_p)
            admin_p.pop("is_dev", None)
            for t in self.store.data.get("tickets", {}).values():
                if t.get("player_id") == old_id:
                    t["player_id"] = "dev"
            clans = self.store.data.setdefault("clans", {})
            now = int(time.time() * 1000)
            for cid in list(clans.keys()):
                c = clans[cid]
                members = c.get("members", [])
                for m in members:
                    if m.get("player_id") == old_id:
                        m["player_id"] = "dev"
                seen = set()
                newm = []
                for m in members:
                    pid = m.get("player_id")
                    if pid not in players or pid in seen:
                        continue
                    seen.add(pid)
                    newm.append(m)
                c["members"] = newm
                if not newm:
                    clans.pop(cid, None)
            clan = clans.get("c_dev")
            if clan is None:
                clans["c_dev"] = {
                    "id": "c_dev",
                    "name": "dev",
                    "tag": "dev",
                    "clan_type": 2,
                    "avatar_id": "",
                    "create_date": now,
                    "max_member_count": 50,
                    "description": "DanyStand dev clan",
                    "members": [{"player_id": "dev", "role_id": 1, "create_date": now}],
                }
            else:
                clan["name"] = "dev"
                clan["tag"] = "dev"
                clan["clan_type"] = 2
                clan["max_member_count"] = max(
                    int(clan.get("max_member_count", 50)), 50
                )
                if not any(
                    m.get("player_id") == "dev" for m in clan.get("members", [])
                ):
                    clan.setdefault("members", []).append(
                        {"player_id": "dev", "role_id": 1, "create_date": now}
                    )
                for m in clan["members"]:
                    if m.get("player_id") == "dev":
                        m["role_id"] = 1
            # migrate old synthetic definition ids from the first test build
            for it in admin_p.get("items", []):
                d = int(it.get("def_id", 0))
                if 10001 <= d <= 10025:
                    it["def_id"] = 11001 + ((d - 10001) % 5) * 1000
            self.store.save()

    # ---- auth ----
    def _ticket_for(self, sess, p):
        self._grant_all_skins(p)
        ticket = self.store.create_ticket(p["id"])
        sess.ticket_player = p["id"]
        sess.is_admin = bool(p.get("is_admin"))
        log.info(
            "issued ticket for player %s (%s)%s",
            p["id"],
            p["name"],
            " [admin]" if sess.is_admin else "",
        )
        return self.codec.bv_str(ticket)

    def _issue_ticket(self, sess, key: str):
        return self._ticket_for(sess, self.store.player_by_token(key))

    def _try_admin_login(self, sess, token: str):
        if not token or not self.store.admin:
            return None
        nick = self.store.admin_nickname()
        password = token
        if ":" in token:
            left, password = token.split(":", 1)
            if left != nick:
                return None
        if self.store.verify_admin(password):
            self._ensure_dev_setup()
            p = self.store.admin_player()
            if p is not None:
                self._grant_dev_privileges(p)
                return p
        return None

    def _try_password_login(self, sess, token: str):
        """token = "nickname:password" -> login or register by nickname/password."""
        if not token or ":" not in token:
            return None
        nick, password = token.split(":", 1)
        if self.store.admin and nick == self.store.admin_nickname():
            if self.store.verify_admin(password):
                self._ensure_dev_setup()
                p = self.store.admin_player()
                if p is not None:
                    self._grant_dev_privileges(p)
                    return p
            return ""
        p = self.store.login_or_register(nick, password)
        if p is None:
            return ""
        log.info("password login/register: %s (%s)", p["id"], p["name"])
        return p

    def _login_token(self, sess, token):
        token = token or ""
        admin = self._try_admin_login(sess, token)
        if admin is not None:
            log.info("admin login as %s", admin["name"])
            return self._ticket_for(sess, admin)
        pw_player = self._try_password_login(sess, token)
        if pw_player == "":
            log.warning("password login failed for token %r", token)
            return self.codec.bv_str("")
        if pw_player is not None:
            return self._ticket_for(sess, pw_player)
        return self._issue_ticket(sess, f"test:{token}")

    def auth_test(self, sess, req, params):
        # auth(gameId, gameVersion, platform, token)
        token = self.codec.parse_str(params[3]) if len(params) > 3 else "test"
        return self._login_token(sess, token)

    def auth_test_secured(self, sess, req, params):
        # 0.12: authSecured(gameId, gameVersion, platform, token, verification)
        token = self.codec.parse_str(params[3]) if len(params) > 3 else "test"
        return self._login_token(sess, token)

    def auth_test_secured_localized(self, sess, req, params):
        # 0.12: authSecuredLocalized(gameId, gameVersion, locale, platform, token, verification)
        token = self.codec.parse_str(params[4]) if len(params) > 4 else "test"
        return self._login_token(sess, token)

    def auth_test_encrypted(self, sess, req, params):
        # 0.15.6: encryptedAuth(TestAuthRequest{authTest{...}, ...}) -> TestAuthResponse{ticket}
        token = "test"
        if params and not params[0].isNull:
            try:
                r = self.bolt.TestAuthRequest()
                r.ParseFromString(params[0].one)
                token = r.authTest.token
            except Exception:
                log.exception("cannot parse TestAuthRequest")
        tok_bv = self._login_token(sess, token)
        ticket = self.codec.parse_str(tok_bv) or ""
        msg = self.bolt.TestAuthResponse()
        setattr(msg, "ticket", ticket)
        return self.codec.bv_msg(msg)

    def auth_google(self, sess, req, params):
        # protoAuthSecured(AuthGoogle auth[, AppVerification verification]) / protoAuth(AuthGoogle) / auth(...)
        code = ""
        if params and params[0].one:
            try:
                a = self.bolt.AuthGoogle()
                a.ParseFromString(params[0].one)
                code = a.authCode
            except Exception:
                code = ""
        return self._issue_ticket(sess, f"google:{code}")

    def auth_google_encrypted(self, sess, req, params):
        ticket = ""
        try:
            if params and not params[0].isNull:
                r = self.bolt.GoogleAuthRequest()
                r.ParseFromString(params[0].one)
                code = r.authGoogle.authCode
                bv = self._issue_ticket(sess, f"google:{code}")
                ticket = self.codec.parse_str(bv) or ""
        except Exception:
            log.exception("cannot parse GoogleAuthRequest")
        msg = self.bolt.GoogleAuthResponse()
        setattr(msg, "ticket", ticket)
        return self.codec.bv_msg(msg)

    def auth_facebook(self, sess, req, params):
        token = ""
        if params and params[0].one:
            try:
                a = self.bolt.AuthFacebook()
                a.ParseFromString(params[0].one)
                token = a.token
            except Exception:
                pass
        return self._issue_ticket(sess, f"fb:{token}")

    def auth_gamecenter(self, sess, req, params):
        pid = self.codec.parse_str(params[3]) if len(params) > 3 else "gc"
        if params and len(params) <= 3 and params[0].one:
            try:
                a = self.bolt.AuthGameCenter()
                a.ParseFromString(params[0].one)
                pid = a.playerId or "gc"
            except Exception:
                pass
        return self._issue_ticket(sess, f"gc:{pid}")

    def auth_gamecenter_encrypted(self, sess, req, params):
        ticket = ""
        try:
            if params and not params[0].isNull:
                r = self.bolt.GameCenterAuthRequest()
                r.ParseFromString(params[0].one)
                pid = r.authGameCenter.playerId or "gc"
                bv = self._issue_ticket(sess, f"gc:{pid}")
                ticket = self.codec.parse_str(bv) or ""
        except Exception:
            log.exception("cannot parse GameCenterAuthRequest")
        msg = self.bolt.GameCenterAuthResponse()
        setattr(msg, "ticket", ticket)
        return self.codec.bv_msg(msg)

    def handshake(self, sess, req, params):
        ticket = None
        if params and not params[0].isNull:
            # Handshake(ticket) proto or Handshake(string ticket) wrapper
            try:
                hs = self.bolt.Handshake()
                hs.ParseFromString(params[0].one)
                ticket = hs.ticket
            except Exception:
                try:
                    ticket = self.codec.parse_str(params[0])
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
        return self.codec.bv_null()

    def logout(self, sess, req, params):
        sess.authenticated = False
        return self.codec.bv_null()

    # ---- player ----
    def _player_msg(self, p, play_in_game=None):
        status = self.bolt.PlayerStatus(
            playerId=p["id"], onlineStatus=int(p.get("online_status", 1))
        )
        if play_in_game is not None:
            status.playInGame.CopyFrom(play_in_game)
        return self.bolt.Player(
            id=p["id"],
            uid=p.get("uid", ""),
            name=p.get("name", ""),
            avatarId=p.get("avatar_id", ""),
            timeInGame=int(p.get("time_in_game", 0)),
            playerStatus=status,
            logoutDate=int(p.get("logout_date", 0)),
            registrationDate=int(p.get("registration_date", 0)),
        )

    def get_player(self, sess, req, params):
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p is None:
            p = self.store.player_by_token("default")
        return self.codec.bv_msg(self._player_msg(p))

    def set_player_name(self, sess, req, params):
        name = self.codec.parse_str(params[0]) if params else ""
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p and name and p.get("is_admin") and name != p.get("name"):
            log.info("admin %s rename blocked (requested %r)", p["id"], name)
        elif p and name:
            if self.store.rename_account(p, name[:32]):
                log.info("player %s renamed to %r", p["id"], p["name"])
        return self.codec.bv_null()

    def set_and_get_player_name(self, sess, req, params):
        name = self.codec.parse_str(params[0]) if params else ""
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p and name and not p.get("is_admin"):
            self.store.rename_account(p, name[:32])
        return self.codec.bv_str(p.get("name", "") if p else "")

    def get_player_settings(self, sess, req, params):
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        settings = dict((p or {}).get("client_settings", {}))
        try:
            return self.codec.bv_msg(self.bolt.PlayerSettings(settings=settings))
        except Exception:
            return self.codec.bv_msg(self.bolt.PlayerSettings())

    def set_player_settings(self, sess, req, params):
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p is not None and params and not params[0].isNull:
            try:
                msg = self.bolt.PlayerSettings()
                msg.ParseFromString(params[0].one)
                p["client_settings"] = dict(msg.settings)
                self.store.save()
            except Exception:
                log.exception("cannot parse PlayerSettings")
        return self.codec.bv_null()

    def set_player_avatar(self, sess, req, params):
        data = self.codec.parse_bytes(params[0]) if params else b""
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p:
            p["avatar_id"] = "custom_" + p["id"]
            p.setdefault("avatars", {})[p["avatar_id"]] = list(data or b"")
            self.store.save()
            return self.codec.bv_str(p["avatar_id"])
        return self.codec.bv_str("")

    def set_online_status(self, sess, req, params):
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p:
            p["online_status"] = 1
            self.store.save()
        return self.codec.bv_null()

    def set_away_status(self, sess, req, params):
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p:
            p["online_status"] = 3
            self.store.save()
        return self.codec.bv_null()

    # ---- game settings ----
    def _setting_string(self, key, value):
        fields = self.bolt.GameSetting.DESCRIPTOR.fields_by_name
        kw = {"key": key, "value": str(value)}
        if "type" in fields and hasattr(self.bolt, "SettingType_String"):
            kw["type"] = self.bolt.SettingType_String
        return self.bolt.GameSetting(**kw)

    def _setting_int(self, key, value):
        fields = self.bolt.GameSetting.DESCRIPTOR.fields_by_name
        if "intValue" not in fields:
            return self._setting_string(key, value)
        kw = {"key": key, "intValue": int(value)}
        if "type" in fields and hasattr(self.bolt, "SettingType_Integer"):
            kw["type"] = self.bolt.SettingType_Integer
        return self.bolt.GameSetting(**kw)

    def _regions_json(self):
        host = self.config.get("photon_host", "127.0.0.1")

        def server(location, name):
            item = {
                "Dns": host,
                "Location": location,
                "DisplayName": name,
                "Ip": host,
                "Online": True,
                "Enabled": True,
            }
            if self.version == "0.26.0":
                item["PingEndpoint"] = host
            return item

        return json.dumps(
            {
                "Servers": [
                    server("test", "Test"),
                    server("ams", "Europe East"),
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

    def _game_settings_list(self):
        settings = [
            self._setting_string("regions", self._regions_json()),
            self._setting_string(
                "ranked_client_matchmaking_config", self._matchmaking_config_json()
            ),
            self._setting_int("global_chat_rooms_count", 1),
        ]
        if self.version == "0.10.11":
            # EventProfileManager.OnInit reads these via
            # BoltSettingsService.GetSetting and calls Single.Parse directly;
            # missing values return null and throw MainInitError.
            settings.extend(
                [
                    self._setting_string("event_2years_capture_the_flag_k", "1.0"),
                    self._setting_string("event_2years_sniper_duel_k", "1.0"),
                    self._setting_string("event_2years_rampage_k", "1.0"),
                    self._setting_string(
                        "event_2years_end_date_android",
                        str(int(time.time()) + 30 * 86400),
                    ),
                ]
            )
        return settings

    def get_game_settings(self, sess, req, params):
        return self.codec.bv_msg_array(self._game_settings_list())

    def get_game_settings_encrypted(self, sess, req, params):
        msg = self.bolt.GetGameSettingsResponse(gameSettings=self._game_settings_list())
        return self.codec.bv_msg(msg)

    # ---- stats ----
    def _stats_msg(self, p):
        stored = p.get("stats", {})
        names = DEFAULT_STAT_NAMES
        if self.version == "0.10.11":
            # Event2YearsController.Init looks up the event stat by API name.
            names = DEFAULT_STAT_NAMES + ["event_2years_score"]
        stats = [
            self.bolt.PlayerStat(
                name=n, intValue=int(stored.get(n, 0)), type=self.bolt.StatDefType_Int
            )
            for n in names
        ]
        return self.bolt.Stats(stat=stats, achievement=[])

    def get_stats(self, sess, req, params):
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p is None:
            p = self.store.player_by_token("default")
        return self.codec.bv_msg(self._stats_msg(p))

    def store_stats(self, sess, req, params):
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p is None:
            return self.codec.bv_null()
        stats = p.setdefault("stats", {})
        for raw in self.codec.parse_list(params[0]) if len(params) > 0 else []:
            s = self.bolt.StorePlayerStat()
            s.ParseFromString(raw)
            stats[s.name] = int(stats.get(s.name, 0)) + int(s.storeInt)
        for raw in self.codec.parse_list(params[1]) if len(params) > 1 else []:
            a = self.bolt.StoreAchievement()
            a.ParseFromString(raw)
            if a.achieved:
                p.setdefault("achievements", {})[a.name] = True
        self.store.save()
        log.info("stats stored for %s: %s", p["id"], list(stats.items())[:5])
        return self.codec.bv_null()

    def get_global_stats(self, sess, req, params):
        return self.codec.bv_array([])

    def reset_stats(self, sess, req, params):
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p:
            p["stats"] = {}
            self.store.save()
        return self.codec.bv_null()

    # ---- inventory ----
    def _inventory_msg(self, p):
        currencies = [
            self.bolt.CurrencyAmount(currencyId=int(cid), value=float(val))
            for cid, val in p.get("currencies", {}).items()
        ]
        items = []
        for it in p.get("items", []):
            props = {}
            for key, val in (it.get("properties") or {}).items():
                if not isinstance(val, dict):
                    continue
                kw = {}
                if val.get("type") is not None:
                    kw["type"] = int(val["type"])
                if val.get("intValue"):
                    kw["intValue"] = int(val["intValue"])
                if val.get("floatValue"):
                    kw["floatValue"] = float(val["floatValue"])
                if val.get("stringValue"):
                    kw["stringValue"] = str(val["stringValue"])
                if val.get("booleanValue"):
                    kw["booleanValue"] = True
                props[str(key)] = self.bolt.InventoryItemProperty(**kw)
            items.append(
                self.bolt.InventoryItem(
                    id=int(it.get("id", 0)),
                    itemDefinitionId=int(it.get("def_id", 0)),
                    quantity=int(it.get("quantity", 1)),
                    flags=int(it.get("flags", 0)),
                    date=int(it.get("date", 0)),
                    properties=props,
                )
            )
        return self.bolt.PlayerInventory(currencies=currencies, inventoryItems=items)

    def get_inventory(self, sess, req, params):
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p is None:
            p = self.store.player_by_token("default")
        return self.codec.bv_msg(self._inventory_msg(p))

    def _make_item_def(
        self,
        def_id,
        display_name,
        collection,
        rarity=None,
        can_be_traded=False,
        buy_currency_id=None,
        buy_value=None,
    ):
        props = {"collection": str(collection)}
        if rarity is not None:
            props["value"] = str(rarity)
        buy_price = []
        if buy_currency_id is not None:
            buy_price.append(
                self.bolt.CurrencyAmount(
                    currencyId=int(buy_currency_id),
                    oldValue=0,
                    value=float(buy_value),
                )
            )
        return self.bolt.InventoryItemDefinition(
            id=int(def_id),
            displayName=display_name,
            properties=props,
            buyPrice=buy_price,
            canBeTraded=bool(can_be_traded),
        )

    def _item_def_list(self):
        defs = [
            self._make_item_def(
                301, "Origin Case", 2, buy_currency_id=102, buy_value=100
            ),
            self._make_item_def(
                401, "Origin Box", 2, buy_currency_id=101, buy_value=100
            ),
            self._make_item_def(
                302, "Furious Case", 4, buy_currency_id=102, buy_value=100
            ),
            self._make_item_def(
                402, "Furious Box", 4, buy_currency_id=101, buy_value=100
            ),
            self._make_item_def(
                303, "Rival Case", 6, buy_currency_id=102, buy_value=100
            ),
            self._make_item_def(
                403, "Rival Box", 6, buy_currency_id=101, buy_value=100
            ),
            self._make_item_def(
                304, "Fable Case", 9, buy_currency_id=102, buy_value=100
            ),
            self._make_item_def(
                404, "Fable Box", 9, buy_currency_id=101, buy_value=100
            ),
        ]
        # Real InventoryId values extracted from the 0.11.0 OBB assets.
        for skin_id, name, _weapon, coll, rarity, _st in self.skins:
            defs.append(self._make_item_def(skin_id, name, coll, rarity=rarity))
        for def_id, name, value in (
            (109, "Veteran 2019 Bronze", 3),
            (110, "Veteran 2019 Silver", 4),
            (111, "Veteran 2019 Gold", 5),
            (112, "Veteran 2019 Platinum", 6),
        ):
            defs.append(
                self._make_item_def(def_id, name, 7, rarity=value, can_be_traded=False)
            )
        if self.version == "0.15.6":
            existing = {int(d.id) for d in defs}
            for def_id, name in _extra_0156_items():
                if def_id in existing:
                    continue
                if def_id == 305:
                    defs.append(
                        self._make_item_def(
                            def_id, name, 2, buy_currency_id=102, buy_value=100
                        )
                    )
                elif def_id == 405:
                    defs.append(
                        self._make_item_def(
                            def_id, name, 2, buy_currency_id=101, buy_value=100
                        )
                    )
                elif def_id == 702:
                    # ShopTabController indexes BuyPrice[102] for the rainbow
                    # sticker pack view without a ContainsKey guard.
                    defs.append(
                        self._make_item_def(
                            def_id, name, 2, buy_currency_id=102, buy_value=100
                        )
                    )
                else:
                    defs.append(self._make_item_def(def_id, name, 2))
        return defs

    def get_item_definitions(self, sess, req, params):
        return self.codec.bv_msg_array(self._item_def_list())

    def get_item_prop_defs(self, sess, req, params):
        return self.codec.bv_array([])

    def get_other_items(self, sess, req, params):
        return self.codec.bv_array([])

    def set_inventory_item_flags(self, sess, req, params):
        p = self._sess_player(sess)
        if p is None or not params or params[0].isNull:
            return self.codec.bv_null()
        try:
            msg = self.bolt.ItemFlags()
            msg.ParseFromString(params[0].one)
        except Exception:
            return self.codec.bv_null()
        by_id = {int(it.get("id", 0)): it for it in p.get("items", [])}
        for item_id, flag in msg.flags.items():
            it = by_id.get(int(item_id))
            if it is not None:
                it["flags"] = int(flag)
        self.store.save()
        return self.codec.bv_null()

    def set_inventory_items_properties(self, sess, req, params):
        p = self._sess_player(sess)
        if p is None or not params or params[0].isNull:
            return self.codec.bv_null()
        bv = params[0]
        raw_msgs = list(bv.array) if bv.array else []
        if not raw_msgs and bv.one:
            try:
                probe = self.bolt.InventoryItemProperties()
                probe.ParseFromString(bv.one)
                if probe.id or probe.properties:
                    raw_msgs = [bv.one]
            except Exception:
                raw_msgs = []
        by_id = {int(it.get("id", 0)): it for it in p.get("items", [])}
        for raw in raw_msgs:
            try:
                msg = self.bolt.InventoryItemProperties()
                msg.ParseFromString(raw)
            except Exception:
                continue
            item = by_id.get(int(msg.id))
            if item is None:
                continue
            props = item.setdefault("properties", {})
            for key, prop in msg.properties.items():
                props[str(key)] = {
                    "type": int(prop.type),
                    "intValue": int(prop.intValue),
                    "floatValue": float(prop.floatValue),
                    "stringValue": str(prop.stringValue),
                    "booleanValue": bool(prop.booleanValue),
                }
        self.store.save()
        return self.codec.bv_null()

    def buy_inventory_item(self, sess, req, params):
        def_id = self.codec.parse_int(params[0]) if len(params) > 0 else 0
        qty = self.codec.parse_int(params[1]) if len(params) > 1 else 1
        currency_id = self.codec.parse_int(params[2]) if len(params) > 2 else 102
        to_many = self.codec.parse_bool(params[3]) if len(params) > 3 else False
        if not qty or qty < 1:
            qty = 1
        p = self._sess_player(sess)
        if p is None:
            return self.codec.bv_array([])
        defs = {d.id: d for d in self._item_def_list()}
        d = defs.get(int(def_id or 0))
        if d is None:
            log.warning("buyInventoryItem: unknown definition %s", def_id)
            return self.codec.bv_array([])
        unit_price = None
        chosen_currency = int(currency_id or 0)
        for bp in d.buyPrice:
            if int(bp.currencyId) == chosen_currency:
                unit_price = float(bp.value)
                break
        if unit_price is None and d.buyPrice:
            bp = d.buyPrice[0]
            chosen_currency = int(bp.currencyId)
            unit_price = float(bp.value)
        if unit_price is None:
            unit_price = 0.0
        total = unit_price * int(qty)
        cur = p.setdefault("currencies", {})
        key = str(chosen_currency)
        cur[key] = max(0.0, float(cur.get(key, 0)) - total)
        now = int(time.time() * 1000)
        out = []
        # The client's OpenCase path removes a single inventory item id, so
        # purchases with toManyItems must produce separate entries.
        count = int(qty) if to_many else 1
        for i in range(count):
            item_id = int(self.store.data.get("next_item", 1))
            self.store.data["next_item"] = item_id + 1
            item = {
                "id": item_id,
                "def_id": int(def_id),
                "quantity": 1 if to_many else int(qty),
                "flags": 0,
                "date": now,
            }
            p.setdefault("items", []).append(item)
            out.append(
                self.bolt.InventoryItem(
                    id=item["id"],
                    itemDefinitionId=item["def_id"],
                    quantity=item["quantity"],
                    flags=item["flags"],
                    date=item["date"],
                )
            )
        self.store.save()
        log.info(
            "player %s bought def %s x%s for %.2f currency %s%s",
            p["id"],
            def_id,
            qty,
            total,
            chosen_currency,
            " (separate)" if to_many else "",
        )
        return self.codec.bv_msg_array(out)

    def sell_inventory_item(self, sess, req, params):
        p = self._sess_player(sess)
        if p is None or len(params) < 2:
            return self.codec.bv_null()
        item_id = self.codec.parse_int(params[0]) or 0
        qty = self.codec.parse_int(params[1]) or 1
        currency_id = self.codec.parse_int(params[2]) if len(params) > 2 else 101
        target = None
        for it in p.get("items", []):
            if int(it.get("id", 0)) == int(item_id):
                target = it
                break
        if target is None:
            return self.codec.bv_null()
        defs = {d.id: d for d in self._item_def_list()}
        d = defs.get(int(target.get("def_id", 0)))
        unit = 0.0
        if d is not None:
            for bp in d.buyPrice:
                if int(bp.currencyId) == int(currency_id or 0):
                    unit = float(bp.value) * 0.5
                    break
            if unit == 0.0 and d.buyPrice:
                currency_id = int(d.buyPrice[0].currencyId)
                unit = float(d.buyPrice[0].value) * 0.5
        sell_qty = min(int(qty), int(target.get("quantity", 1)))
        cur = p.setdefault("currencies", {})
        key = str(int(currency_id or 0))
        cur[key] = float(cur.get(key, 0)) + unit * sell_qty
        target["quantity"] = int(target.get("quantity", 1)) - sell_qty
        if target["quantity"] <= 0:
            p["items"].remove(target)
        self.store.save()
        msg = self.bolt.InventoryItem(
            id=target.get("id", 0),
            itemDefinitionId=target.get("def_id", 0),
            quantity=max(0, target.get("quantity", 0)),
            flags=target.get("flags", 0),
            date=target.get("date", 0),
        )
        return self.codec.bv_msg(msg)

    def consume_inventory_item(self, sess, req, params):
        p = self._sess_player(sess)
        if p is None or not params:
            return self.codec.bv_null()
        item_id = self.codec.parse_int(params[0]) or 0
        qty = self.codec.parse_int(params[1]) if len(params) > 1 else 1
        if not qty or qty < 1:
            qty = 1
        target = None
        for it in p.get("items", []):
            if int(it.get("id", 0)) == int(item_id):
                target = it
                break
        if target is None:
            return self.codec.bv_null()
        target["quantity"] = max(0, int(target.get("quantity", 1)) - int(qty))
        if target["quantity"] <= 0:
            p["items"].remove(target)
        self.store.save()
        msg = self.bolt.InventoryItem(
            id=target.get("id", 0),
            itemDefinitionId=target.get("def_id", 0),
            quantity=target.get("quantity", 0),
            flags=target.get("flags", 0),
            date=target.get("date", 0),
        )
        return self.codec.bv_msg(msg)

    def _parse_int_array_bv(self, bv):
        if bv is None or bv.isNull:
            return []
        out = []
        if bv.array:
            for raw in bv.array:
                try:
                    it = self.rpc.Integer()
                    it.ParseFromString(raw)
                    out.append(int(it.value))
                except Exception:
                    try:
                        arr = self.rpc.IntegerArray()
                        arr.ParseFromString(raw)
                        out.extend(int(v) for v in arr.value)
                    except Exception:
                        pass
            return out
        if bv.one:
            try:
                arr = self.rpc.IntegerArray()
                arr.ParseFromString(bv.one)
                return [int(v) for v in arr.value]
            except Exception:
                pass
            try:
                it = self.rpc.Integer()
                it.ParseFromString(bv.one)
                return [int(it.value)]
            except Exception:
                pass
        return out

    def _parse_currency_amounts_bv(self, bv):
        if bv is None or bv.isNull:
            return []
        out = []
        raw_items = list(bv.array) if bv.array else []
        if not raw_items and bv.one:
            # CurrencyAmount[] is normally sent in BinaryValue.array; tolerate
            # a single CurrencyAmount in one.
            raw_items = [bv.one]
        for raw in raw_items:
            try:
                ca = self.bolt.CurrencyAmount()
                ca.ParseFromString(raw)
                out.append((int(ca.currencyId), float(ca.value)))
            except Exception:
                pass
        return out

    def exchange_inventory_items(self, sess, req, params):
        import random

        p = self._sess_player(sess)
        if p is None:
            return self.codec.bv_msg(self.bolt.ExchangeResult())
        recipe = (self.codec.parse_str(params[0]) if len(params) > 0 else "") or ""
        amounts = self._parse_currency_amounts_bv(params[1]) if len(params) > 1 else []
        input_ids = self._parse_int_array_bv(params[2]) if len(params) > 2 else []
        defs = {d.id: d for d in self._item_def_list()}
        cur = p.setdefault("currencies", {})

        if recipe == "EXCHANGE_GOLD":
            gold = 0.0
            for cid, val in amounts:
                if cid == 102 and val > 0:
                    gold += val
            if gold <= 0:
                gold = 10.0
                # 10 gold -> 100 coins (rate 10 coins per gold)
            reward = gold * 10.0
            key_gold = "102"
            key_coins = "101"
            if float(cur.get(key_gold, 0)) + 1e-6 < gold:
                return self.codec.bv_msg(self.bolt.ExchangeResult())
            cur[key_gold] = max(0.0, float(cur.get(key_gold, 0)) - gold)
            old_coins = float(cur.get(key_coins, 0))
            cur[key_coins] = old_coins + reward
            self.store.save()
            log.info(
                "exchange %s EXCHANGE_GOLD: -%.2f gold -> +%.2f coins",
                recipe,
                gold,
                reward,
            )
            return self.codec.bv_msg(
                self.bolt.ExchangeResult(
                    currencies=[
                        self.bolt.CurrencyAmount(
                            currencyId=101,
                            oldValue=int(old_coins),
                            value=float(reward),
                        )
                    ],
                    inventoryItems=[],
                )
            )

        if not recipe.startswith("RECIPE_"):
            log.info("exchange %s ignored recipe=%r ids=%s", p["id"], recipe, input_ids)
            return self.codec.bv_msg(self.bolt.ExchangeResult())

        veteran_rewards = {
            "RECIPE_MEDAL_VETERAN2019_BRONZE": (109, None),
            "RECIPE_MEDAL_VETERAN2019_SILVER": (110, 109),
            "RECIPE_MEDAL_VETERAN2019_GOLD": (111, 110),
            "RECIPE_MEDAL_VETERAN2019_PLATINUM": (112, 111),
        }
        if recipe in veteran_rewards:
            reward_id, required_def = veteran_rewards[recipe]
            items = p.setdefault("items", [])
            owned_ids = {int(it.get("def_id", 0)) for it in items}
            if any(d in owned_ids for d in range(reward_id, 113)):
                log.info(
                    "exchange %s recipe=%s: veteran medal already owned",
                    p["id"],
                    recipe,
                )
                return self.codec.bv_msg(self.bolt.ExchangeResult())
            if required_def is not None:
                consumed = None
                wanted_ids = {int(x) for x in input_ids}
                for it in list(items):
                    if (
                        int(it.get("id", 0)) in wanted_ids
                        and int(it.get("def_id", 0)) == required_def
                    ):
                        consumed = it
                        items.remove(it)
                        break
                if consumed is None:
                    log.info(
                        "exchange %s recipe=%s: required medal %s not found in %s",
                        p["id"],
                        recipe,
                        required_def,
                        input_ids,
                    )
                    self.store.save()
                    return self.codec.bv_msg(self.bolt.ExchangeResult())
            now = int(time.time() * 1000)
            item_id = int(self.store.data.get("next_item", 1))
            self.store.data["next_item"] = item_id + 1
            new_item = {
                "id": item_id,
                "def_id": int(reward_id),
                "quantity": 1,
                "flags": 2,
                "date": now,
            }
            items.append(new_item)
            self.store.save()
            log.info(
                "exchange player=%s recipe=%r inputs=%s -> medal def %s (item %s)",
                p["id"],
                recipe,
                input_ids,
                reward_id,
                item_id,
            )
            return self.codec.bv_msg(
                self.bolt.ExchangeResult(
                    currencies=[],
                    inventoryItems=[
                        self.bolt.InventoryItem(
                            id=item_id,
                            itemDefinitionId=reward_id,
                            quantity=1,
                            flags=2,
                            date=now,
                        )
                    ],
                )
            )

        recipe_def_id = 0
        try:
            recipe_def_id = int(recipe[len("RECIPE_") :])
        except Exception:
            recipe_def_id = 0
        # Apply currency cost for known recipes (usually empty for case opening).
        for cid, val in amounts:
            key = str(cid)
            cur[key] = max(0.0, float(cur.get(key, 0)) - val)
        consumed_defs = []
        for item_id in input_ids:
            for it in list(p.get("items", [])):
                if int(it.get("id", 0)) == int(item_id):
                    consumed_defs.append(defs.get(int(it.get("def_id", 0))))
                    p["items"].remove(it)
                    break
        if not consumed_defs and recipe_def_id in defs:
            # tolerate missing input ids only for known recipe item? No: do not
            # grant free rewards if the item was not actually found.
            log.info(
                "exchange %s recipe=%s: input ids %s not found in inventory",
                p["id"],
                recipe,
                input_ids,
            )
        wanted_colls = set()
        for d in consumed_defs:
            if d is not None and d.properties.get("collection"):
                try:
                    wanted_colls.add(int(d.properties.get("collection")))
                except Exception:
                    pass
        if not wanted_colls and recipe_def_id in defs:
            try:
                wanted_colls.add(int(defs[recipe_def_id].properties.get("collection")))
            except Exception:
                pass
        candidates = []
        for d in defs.values():
            if not (1000 <= int(d.id) < 299001 or 1000001 <= int(d.id) < 2000000):
                continue
            try:
                coll = int(d.properties.get("collection", "0"))
            except Exception:
                coll = 0
            if not wanted_colls or coll in wanted_colls:
                candidates.append(d)
        if candidates and consumed_defs:
            reward_def = random.choice(candidates)
        elif candidates and recipe_def_id in defs and input_ids:
            # input ids were sent but item missing; do not grant
            reward_def = None
        else:
            reward_def = None
        reward_msgs = []
        if reward_def is not None:
            now = int(time.time() * 1000)
            item_id = int(self.store.data.get("next_item", 1))
            self.store.data["next_item"] = item_id + 1
            new_item = {
                "id": item_id,
                "def_id": int(reward_def.id),
                "quantity": 1,
                "flags": 0,
                "date": now,
            }
            p.setdefault("items", []).append(new_item)
            reward_msgs.append(
                self.bolt.InventoryItem(
                    id=new_item["id"],
                    itemDefinitionId=new_item["def_id"],
                    quantity=1,
                    flags=0,
                    date=now,
                )
            )
        self.store.save()
        log.info(
            "exchange player=%s recipe=%r inputs=%s -> reward=%s",
            p["id"],
            recipe,
            input_ids,
            reward_def.id if reward_def is not None else None,
        )
        return self.codec.bv_msg(
            self.bolt.ExchangeResult(currencies=[], inventoryItems=reward_msgs)
        )

    # ---- storage ----
    def storage_read_all(self, sess, req, params):
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        files = []
        if p:
            for fn, b64 in p.get("storage", {}).items():
                import base64

                files.append(self.bolt.Storage(filename=fn, file=base64.b64decode(b64)))
        return self.codec.bv_msg_array(files)

    def storage_read(self, sess, req, params):
        import base64

        fn = self.codec.parse_str(params[0]) if params else ""
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p and fn in p.get("storage", {}):
            return self.codec.bv_bytes(base64.b64decode(p["storage"][fn]))
        return self.codec.bv_bytes(b"")

    def storage_write(self, sess, req, params):
        import base64

        fn = self.codec.parse_str(params[0]) if params else ""
        data = self.codec.parse_bytes(params[1]) if len(params) > 1 else b""
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p and fn:
            p.setdefault("storage", {})[fn] = base64.b64encode(data or b"").decode()
            self.store.save()
        return self.codec.bv_null()

    def storage_delete(self, sess, req, params):
        fn = self.codec.parse_str(params[0]) if params else ""
        p = self.store.get_player(sess.player_id) if sess.player_id else None
        if p and fn in p.get("storage", {}):
            del p["storage"][fn]
            self.store.save()
        return self.codec.bv_null()

    # ---- avatars / matchmaking ----
    def get_avatars(self, sess, req, params):
        return self.codec.bv_array([])

    # ---- friends / players ----
    def _find_player(self, player_id):
        if not player_id:
            return None
        p = self.store.get_player(player_id)
        if p is not None:
            return p
        for cand in self.store.all_players():
            if cand.get("uid") == player_id:
                return cand
        return None

    def get_player_by_id(self, sess, req, params):
        pid = self.codec.parse_str(params[0]) if params else ""
        p = self._find_player(pid)
        if p is None:
            return self.codec.bv_null()
        return self.codec.bv_msg(self._player_msg(p))

    def get_player_friend_by_id(self, sess, req, params):
        pid = self.codec.parse_str(params[0]) if params else ""
        p = self._find_player(pid)
        if p is None:
            return self.codec.bv_null()
        return self.codec.bv_msg(self._player_friend_msg(p, 0))

    def get_online_status(self, sess, req, params):
        pid = self.codec.parse_str(params[0]) if params else ""
        p = self._find_player(pid)
        status = int(p.get("online_status", 1)) if p else 0
        return self.rpc.BinaryValue(
            isNull=False, one=self.rpc.Enum(value=status).SerializeToString()
        )

    def search_players(self, sess, req, params):
        query = (self.codec.parse_str(params[0]) if len(params) > 0 else "") or ""
        q = query.strip().lower()
        out = []
        for p in self.store.all_players():
            if not q or q in str(p.get("name", "")).lower():
                out.append(self._player_friend_msg(p, 0))
        return self.codec.bv_msg_array(out[:20])

    # ---- clans ----
    def _clan_proto(self, c):
        return self.bolt.Clan(
            id=c.get("id", ""),
            name=c.get("name", ""),
            tag=c.get("tag", ""),
            clanType=int(c.get("clan_type", 0)),
            avatarId=c.get("avatar_id", ""),
            createDate=int(c.get("create_date", 0)),
            mebersCount=len(c.get("members", [])),
            maxMemberCount=int(c.get("max_member_count", 10)),
            description=c.get("description", ""),
        )

    def _clan_members_msgs(self, c):
        out = []
        for m in c.get("members", []):
            pp = self.store.get_player(m.get("player_id"))
            if pp is None:
                continue
            out.append(
                self.bolt.ClanMember(
                    playerFriend=self._player_friend_msg(pp, 0),
                    clanId=c.get("id", ""),
                    roleId=int(m.get("role_id", 1000)),
                    createDate=int(m.get("create_date", 0)),
                )
            )
        return out

    def get_clan(self, sess, req, params):
        p = self._sess_player(sess)
        cid = p.get("clan_id") if p else None
        c = self.store.data.get("clans", {}).get(cid) if cid else None
        if c is None:
            return self.codec.bv_null()
        return self.codec.bv_msg(self._clan_proto(c))

    def get_clan_by_id(self, sess, req, params):
        cid = self.codec.parse_str(params[0]) if params else ""
        c = self.store.data.get("clans", {}).get(cid)
        if c is None:
            return self.codec.bv_null()
        return self.codec.bv_msg(self._clan_proto(c))

    def get_clan_members(self, sess, req, params):
        p = self._sess_player(sess)
        cid = p.get("clan_id") if p else None
        c = self.store.data.get("clans", {}).get(cid) if cid else None
        if c is None:
            return self.codec.bv_array([])
        return self.codec.bv_msg_array(self._clan_members_msgs(c))

    def get_clan_members_by_id(self, sess, req, params):
        cid = self.codec.parse_str(params[0]) if params else ""
        c = self.store.data.get("clans", {}).get(cid)
        if c is None:
            return self.codec.bv_array([])
        return self.codec.bv_msg_array(self._clan_members_msgs(c))

    def get_recommended_clans(self, sess, req, params):
        count = self.codec.parse_int(params[0]) if params else 20
        if not count or count < 1:
            count = 20
        clans = list(self.store.data.get("clans", {}).values())[:count]
        return self.codec.bv_msg_array([self._clan_proto(c) for c in clans])

    def find_clan(self, sess, req, params):
        query = (self.codec.parse_str(params[0]) if len(params) > 0 else "") or ""
        skip = self.codec.parse_int(params[1]) if len(params) > 1 else 0
        take = self.codec.parse_int(params[2]) if len(params) > 2 else 20
        skip = int(skip or 0)
        take = int(take or 20)
        if take < 1:
            take = 20
        q = query.strip().lower()
        clans = []
        for c in self.store.data.get("clans", {}).values():
            if (
                not q
                or q in str(c.get("name", "")).lower()
                or q in str(c.get("tag", "")).lower()
            ):
                clans.append(c)
        result = clans[skip : skip + take]
        return self.codec.bv_msg_array([self._clan_proto(c) for c in result])

    def validate_clan_tag(self, sess, req, params):
        tag = self.codec.parse_str(params[0]) if params else ""
        log.info("validateClanTag %r -> ok", tag)
        return self.codec.bv_null()

    def validate_clan_name(self, sess, req, params):
        name = self.codec.parse_str(params[0]) if params else ""
        log.info("validateClanName %r -> ok", name)
        return self.codec.bv_null()

    def create_clan(self, sess, req, params):
        tag = (self.codec.parse_str(params[0]) if len(params) > 0 else "") or ""
        name = (self.codec.parse_str(params[1]) if len(params) > 1 else "") or ""
        clan_type = self.codec.parse_enum(params[2]) if len(params) > 2 else 2
        if clan_type is None:
            clan_type = 2
        p = self._sess_player(sess)
        if p is None:
            return self.codec.bv_null()
        clans = self.store.data.setdefault("clans", {})
        if p.get("clan_id") in clans:
            return self.codec.bv_msg(self._clan_proto(clans[p["clan_id"]]))
        for c in clans.values():
            if str(c.get("tag", "")).lower() == tag.lower() and tag:
                members = c.setdefault("members", [])
                if not any(m.get("player_id") == p["id"] for m in members):
                    members.append(
                        {
                            "player_id": p["id"],
                            "role_id": 1000,
                            "create_date": int(time.time() * 1000),
                        }
                    )
                p["clan_id"] = c["id"]
                self.store.save()
                return self.codec.bv_msg(self._clan_proto(c))
        cost = 500.0
        cur = p.setdefault("currencies", {})
        cur["102"] = max(0.0, float(cur.get("102", 0)) - cost)
        now = int(time.time() * 1000)
        cid = f"c{int(self.store.data.get('next_clan', 1)):06d}"
        self.store.data["next_clan"] = int(self.store.data.get("next_clan", 1)) + 1
        c = {
            "id": cid,
            "name": name or tag or "Clan",
            "tag": tag or name[:4] or "CLN",
            "clan_type": int(clan_type),
            "avatar_id": "",
            "create_date": now,
            "max_member_count": 10,
            "description": "",
            "members": [{"player_id": p["id"], "role_id": 1, "create_date": now}],
        }
        clans[cid] = c
        p["clan_id"] = cid
        self.store.save()
        log.info("clan created %s [%s] %r by %s", cid, c["tag"], c["name"], p["id"])
        return self.codec.bv_msg(self._clan_proto(c))

    def leave_clan(self, sess, req, params):
        p = self._sess_player(sess)
        if p is None:
            return self.codec.bv_null()
        cid = p.get("clan_id")
        c = self.store.data.get("clans", {}).get(cid) if cid else None
        old_members = [m.get("player_id") for m in (c or {}).get("members", [])]
        p["clan_id"] = ""
        if c is not None:
            c["members"] = [
                m for m in c.get("members", []) if m.get("player_id") != p["id"]
            ]
            if not c["members"]:
                self.store.data["clans"].pop(cid, None)
            elif not any(m.get("role_id") == 1 for m in c["members"]):
                c["members"][0]["role_id"] = 1
        self.store.save()
        msg = self.bolt.OnLeftFromClan(memberId=p["id"])
        self._emit(
            old_members,
            "ClansRemoteEventListener",
            "onLeftFromClan",
            [self.codec.bv_msg(msg)],
        )
        return self.codec.bv_null()

    def _update_own_clan(self, sess, **kwargs):
        p = self._sess_player(sess)
        cid = p.get("clan_id") if p else None
        c = self.store.data.get("clans", {}).get(cid) if cid else None
        if c is not None:
            c.update(kwargs)
            self.store.save()
        return c

    def set_clan_description(self, sess, req, params):
        desc = self.codec.parse_str(params[0]) if params else ""
        c = self._update_own_clan(sess, description=desc or "")
        if c is not None:
            ids = [m.get("player_id") for m in c.get("members", [])]
            self._emit(
                ids,
                "ClansRemoteEventListener",
                "onClanDescriptionChanged",
                [self.codec.bv_str(desc or "")],
            )
        return self.codec.bv_null()

    def change_clan_type(self, sess, req, params):
        ct = self.codec.parse_enum(params[0]) if params else 0
        c = self._update_own_clan(sess, clan_type=int(ct or 0))
        if c is not None:
            ids = [m.get("player_id") for m in c.get("members", [])]
            msg = self.bolt.OnClanTypeChanged(newClanType=int(ct or 0))
            self._emit(
                ids,
                "ClansRemoteEventListener",
                "onClanTypeChanged",
                [self.codec.bv_msg(msg)],
            )
        return self.codec.bv_null()

    def rename_clan(self, sess, req, params):
        tag = (self.codec.parse_str(params[0]) if len(params) > 0 else "") or ""
        name = (self.codec.parse_str(params[1]) if len(params) > 1 else "") or ""
        kw = {}
        if tag:
            kw["tag"] = tag
        if name:
            kw["name"] = name
        c = self._update_own_clan(sess, **kw)
        if c is not None:
            ids = [m.get("player_id") for m in c.get("members", [])]
            msg = self.bolt.OnClanTagAndNameChanged(
                newClanTag=c.get("tag", ""), newClanName=c.get("name", "")
            )
            self._emit(
                ids,
                "ClansRemoteEventListener",
                "onClanTagAndNameChanged",
                [self.codec.bv_msg(msg)],
            )
        return self.codec.bv_null()

    def set_clan_avatar(self, sess, req, params):
        p = self._sess_player(sess)
        cid = p.get("clan_id") if p else None
        c = self.store.data.get("clans", {}).get(cid) if cid else None
        if c is None:
            return self.codec.bv_str("")
        aid = "custom_clan_" + str(cid)
        c["avatar_id"] = aid
        data = self.codec.parse_bytes(params[0]) if params else b""
        c.setdefault("avatar", list(data or b""))
        self.store.save()
        ids = [m.get("player_id") for m in c.get("members", [])]
        self._emit(
            ids,
            "ClansRemoteEventListener",
            "onClanAvatarChanged",
            [self.codec.bv_str(aid), self.codec.bv_bytes(data or b"")],
        )
        return self.codec.bv_str(aid)

    def increase_max_members_count(self, sess, req, params):
        inc = self.codec.parse_int(params[0]) if params else 0
        if not inc or inc < 1:
            inc = 1
        p = self._sess_player(sess)
        cid = p.get("clan_id") if p else None
        c = self.store.data.get("clans", {}).get(cid) if cid else None
        if c is not None:
            c["max_member_count"] = int(c.get("max_member_count", 10)) + int(inc)
            cur = p.setdefault("currencies", {})
            cur["102"] = max(0.0, float(cur.get("102", 0)) - 500.0 * int(inc))
            self.store.save()
            ids = [m.get("player_id") for m in c.get("members", [])]
            msg = self.bolt.OnClanMaxMembersCountIncreased(
                newMembersCountValue=int(c["max_member_count"])
            )
            self._emit(
                ids,
                "ClansRemoteEventListener",
                "onClanMembersCountIncreased",
                [self.codec.bv_msg(msg)],
            )
        return self.codec.bv_null()

    def kick_clan_member(self, sess, req, params):
        target_id = (self.codec.parse_str(params[0]) if len(params) > 0 else "") or ""
        reason = (self.codec.parse_str(params[1]) if len(params) > 1 else "") or ""
        p = self._sess_player(sess)
        cid = p.get("clan_id") if p else None
        c = self.store.data.get("clans", {}).get(cid) if cid else None
        if c is not None and target_id:
            ids = [m.get("player_id") for m in c.get("members", [])]
            c["members"] = [
                m for m in c.get("members", []) if m.get("player_id") != target_id
            ]
            tp = self.store.get_player(target_id)
            if tp is not None:
                tp["clan_id"] = ""
            self.store.save()
            self._emit(
                ids,
                "ClansRemoteEventListener",
                "onKickedMember",
                [
                    self.codec.bv_msg(
                        self.bolt.OnKickedMemberEvent(
                            kickerMemberId=p["id"], kickedMemberId=target_id
                        )
                    )
                ],
            )
            self._emit(
                [target_id],
                "ClansRemoteEventListener",
                "onKickedEvent",
                [self.codec.bv_msg(self.bolt.OnKickedEvent(kickingReason=reason))],
            )
        return self.codec.bv_null()

    def get_clan_settings(self, sess, req, params):
        cost = self.bolt.CurrencyAmount(currencyId=102, value=500)
        settings = self.bolt.ClanSettings(
            initialMembersCount=5,
            membersCountLimit=100,
            membercCountUpgradeCost=cost,
            changeClanNameOrTagCost=cost,
            clanCreateCost=cost,
        )
        return self.codec.bv_msg(settings)

    def get_clan_roles(self, sess, req, params):
        # Proto permissions 0..9 are mapped by the client to internal 1..10.
        all_perms = list(range(10))
        roles = [
            self.bolt.ClanMemberRole(
                id=1000,
                name="Member",
                level=0,
                descripption="Clan member role.",
                permissions=[],
            ),
            self.bolt.ClanMemberRole(
                id=100,
                name="Veteran",
                level=1,
                descripption="Clan veteran role.",
                permissions=[2, 3, 7, 8],
            ),
            self.bolt.ClanMemberRole(
                id=10,
                name="Co-Leader",
                level=2,
                descripption="Clan Co-Leader role.",
                permissions=all_perms,
            ),
            self.bolt.ClanMemberRole(
                id=1,
                name="Leader",
                level=3,
                descripption="Clan Leader role.",
                permissions=all_perms,
            ),
        ]
        return self.codec.bv_msg_array(roles)

    def get_marketplace_settings(self, sess, req, params):
        settings = self.bolt.MarketplaceSettings(
            commissionPercent=5.0, minCommission=0.0, currencyId=102, enabled=True
        )
        return self.codec.bv_msg(settings)

    # ---- matchmaking lobbies ----
    def _find_lobby_of_player(self, pid):
        best = None
        for lob in self.store.data.get("lobbies", {}).values():
            if (
                lob.get("owner_player_id") == pid
                or pid in lob.get("members", [])
                or pid in lob.get("spectators", [])
            ):
                if best is None or int(lob.get("create_date") or 0) >= int(
                    best.get("create_date") or 0
                ):
                    best = lob
        return best

    def _detach_player_from_lobbies(self, pid, keep_id=None):
        lobbies = self.store.data.setdefault("lobbies", {})
        for lid in list(lobbies.keys()):
            if lid == keep_id:
                continue
            lob = lobbies[lid]
            in_members = pid in lob.get("members", [])
            in_spec = pid in lob.get("spectators", [])
            if not (lob.get("owner_player_id") == pid or in_members or in_spec):
                continue
            if in_members:
                lob["members"].remove(pid)
            if in_spec:
                lob["spectators"].remove(pid)
            if lob.get("owner_player_id") == pid:
                if lob.get("members"):
                    lob["owner_player_id"] = lob["members"][0]
                elif lob.get("spectators"):
                    lob["owner_player_id"] = lob["spectators"][0]
                else:
                    lob["owner_player_id"] = ""
            if not lob.get("members") and not lob.get("spectators"):
                lobbies.pop(lid, None)

    def _lobby_proto(self, lob):
        lobby_id = lob.get("id", "")
        members = []
        for pid in lob.get("members", []):
            pp = self.store.get_player(pid)
            if pp is not None:
                members.append(
                    self._player_friend_msg(
                        pp, 0, play_in_game=self._play_in_game_msg(lobby_id)
                    )
                )
        spectators = []
        for pid in lob.get("spectators", []):
            pp = self.store.get_player(pid)
            if pp is not None:
                spectators.append(
                    self._player_friend_msg(
                        pp, 0, play_in_game=self._play_in_game_msg(lobby_id)
                    )
                )
        lobby_fields = self.bolt.Lobby.DESCRIPTOR.fields_by_name
        lobby_kwargs = {
            "id": lob.get("id", ""),
            "ownerPlayerId": lob.get("owner_player_id", ""),
            "name": lob.get("name", ""),
            "lobbyType": int(lob.get("lobby_type", 0)),
            "joinable": bool(lob.get("joinable", True)),
            "maxMembers": int(lob.get("max_members", 5)),
            "data": dict(lob.get("data", {})),
            "members": members,
        }
        if "maxSpectators" in lobby_fields:
            lobby_kwargs["maxSpectators"] = int(lob.get("max_spectators", 0))
        if "spectators" in lobby_fields:
            lobby_kwargs["spectators"] = spectators
        msg = self.bolt.Lobby(**lobby_kwargs)
        pg = lob.get("photon_game")
        if pg:
            msg.photonGame.region = pg.get("region", "")
            msg.photonGame.roomId = pg.get("roomId", "")
            msg.photonGame.appVersion = pg.get("appVersion", "")
            for k, v in (pg.get("customProperties") or {}).items():
                msg.photonGame.customProperties[str(k)] = str(v)
        return msg

    def _create_lobby(self, sess, name, lobby_type, max_members, max_spectators):
        p = self._sess_player(sess)
        if p is None:
            return None
        self._detach_player_from_lobbies(p["id"])
        lid = "lobby_" + uuid.uuid4().hex[:12]
        now = int(time.time() * 1000)
        lob = {
            "id": lid,
            "owner_player_id": p["id"],
            "name": name or "Lobby",
            "lobby_type": int(lobby_type or 0),
            "joinable": True,
            "max_members": int(max_members or 5),
            "max_spectators": int(max_spectators or 0),
            "data": {},
            "members": [p["id"]],
            "invites": [],
            "spectators": [],
            "spectator_invites": [],
            "photon_game": None,
            "game_server": None,
            "create_date": now,
        }
        self.store.data.setdefault("lobbies", {})[lid] = lob
        self.store.save()
        log.info(
            "lobby created %s by %s name=%r type=%s max=%s/%s",
            lid,
            p["id"],
            lob["name"],
            lob["lobby_type"],
            lob["max_members"],
            lob["max_spectators"],
        )
        return lob

    def mm_create_lobby(self, sess, req, params):
        name = (self.codec.parse_str(params[0]) if len(params) > 0 else "") or "Lobby"
        ltype = self.codec.parse_enum(params[1]) if len(params) > 1 else 2
        maxm = self.codec.parse_int(params[2]) if len(params) > 2 else 5
        lob = self._create_lobby(sess, name, ltype, maxm, 0)
        if lob is None:
            return self.codec.bv_null()
        return self.codec.bv_msg(self._lobby_proto(lob))

    def mm_create_lobby_with_spectators(self, sess, req, params):
        name = (self.codec.parse_str(params[0]) if len(params) > 0 else "") or "Lobby"
        ltype = self.codec.parse_enum(params[1]) if len(params) > 1 else 2
        maxm = self.codec.parse_int(params[2]) if len(params) > 2 else 5
        maxs = self.codec.parse_int(params[3]) if len(params) > 3 else 0
        lob = self._create_lobby(sess, name, ltype, maxm, maxs)
        if lob is None:
            return self.codec.bv_null()
        return self.codec.bv_msg(self._lobby_proto(lob))

    def mm_get_lobby(self, sess, req, params):
        lid = self.codec.parse_str(params[0]) if params else ""
        lob = self.store.data.get("lobbies", {}).get(lid)
        if lob is None:
            return self.codec.bv_null()
        return self.codec.bv_msg(self._lobby_proto(lob))

    def mm_join_lobby(self, sess, req, params):
        lid = self.codec.parse_str(params[0]) if params else ""
        return self._join_lobby(sess, lid, 1)

    def mm_join_lobby_as(self, sess, req, params):
        lid = self.codec.parse_str(params[0]) if params else ""
        ptype = self.codec.parse_enum(params[1]) if len(params) > 1 else 1
        return self._join_lobby(sess, lid, int(ptype or 1))

    def _join_lobby(self, sess, lid, ptype):
        p = self._sess_player(sess)
        lob = self.store.data.get("lobbies", {}).get(lid)
        if p is None or lob is None:
            return self.codec.bv_null()
        self._detach_player_from_lobbies(p["id"], keep_id=lid)
        existing = self._lobby_participant_ids(lob)
        if ptype == 2:
            if (
                p["id"] not in lob.get("spectators", [])
                and len(lob.get("spectators", []))
                < int(lob.get("max_spectators", 0)) + 50
            ):
                lob.setdefault("spectators", []).append(p["id"])
                self.store.save()
                ev = "onNewSpectatorJoinedLobby"
                pf = self._player_friend_msg(
                    p, 0, play_in_game=self._play_in_game_msg(lob.get("id", ""))
                )
                self._emit(
                    [x for x in existing if x != p["id"]],
                    "MatchmakingRemoteEventListener",
                    ev,
                    [self.codec.bv_msg(pf)],
                )
        else:
            if p["id"] not in lob.get("members", []):
                lob.setdefault("members", []).append(p["id"])
                self.store.save()
                ev = "onNewPlayerJoinedLobby"
                pf = self._player_friend_msg(
                    p, 0, play_in_game=self._play_in_game_msg(lob.get("id", ""))
                )
                self._emit(
                    [x for x in existing if x != p["id"]],
                    "MatchmakingRemoteEventListener",
                    ev,
                    [self.codec.bv_msg(pf)],
                )
        return self.codec.bv_msg(self._lobby_proto(lob))

    def mm_leave_lobby(self, sess, req, params):
        p = self._sess_player(sess)
        if p is None:
            return self.codec.bv_null()
        lobbies = self.store.data.get("lobbies", {})
        changed = False
        for lid in list(lobbies.keys()):
            lob = lobbies[lid]
            if (
                lob.get("owner_player_id") != p["id"]
                and p["id"] not in lob.get("members", [])
                and p["id"] not in lob.get("spectators", [])
            ):
                continue
            old_ids = self._lobby_participant_ids(lob)
            had_member = p["id"] in lob.get("members", [])
            had_spec = p["id"] in lob.get("spectators", [])
            if had_member:
                lob["members"].remove(p["id"])
            if had_spec:
                lob["spectators"].remove(p["id"])
            if lob.get("owner_player_id") == p["id"]:
                if lob.get("members"):
                    lob["owner_player_id"] = lob["members"][0]
                    self._emit(
                        [x for x in old_ids if x != p["id"]],
                        "MatchmakingRemoteEventListener",
                        "onLobbyOwnerChanged",
                        [self.codec.bv_str(lob["owner_player_id"])],
                    )
                elif lob.get("spectators"):
                    lob["owner_player_id"] = lob["spectators"][0]
                    self._emit(
                        [x for x in old_ids if x != p["id"]],
                        "MatchmakingRemoteEventListener",
                        "onLobbyOwnerChanged",
                        [self.codec.bv_str(lob["owner_player_id"])],
                    )
                else:
                    lob["owner_player_id"] = ""
            empty = not lob.get("members") and not lob.get("spectators")
            if empty:
                lobbies.pop(lid, None)
            self._emit(
                old_ids,
                "MatchmakingRemoteEventListener",
                "onPlayerLeftLobby",
                [self.codec.bv_str(p["id"])],
            )
            changed = True
        if changed:
            self.store.save()
        return self.codec.bv_null()

    def mm_get_lobby_members(self, sess, req, params):
        lid = self.codec.parse_str(params[0]) if params else ""
        lob = self.store.data.get("lobbies", {}).get(lid)
        if lob is None:
            return self.codec.bv_array([])
        players = []
        lobby_id = lob.get("id", "")
        for pid in lob.get("members", []):
            pp = self.store.get_player(pid)
            if pp is not None:
                players.append(
                    self._player_msg(pp, play_in_game=self._play_in_game_msg(lobby_id))
                )
        return self.codec.bv_msg_array(players)

    def mm_get_lobby_owner(self, sess, req, params):
        lid = self.codec.parse_str(params[0]) if params else ""
        lob = self.store.data.get("lobbies", {}).get(lid)
        if lob is None:
            return self.codec.bv_null()
        pp = self.store.get_player(lob.get("owner_player_id"))
        if pp is None:
            return self.codec.bv_null()
        return self.codec.bv_msg(
            self._player_msg(pp, play_in_game=self._play_in_game_msg(lob.get("id", "")))
        )

    def _own_lobby(self, sess):
        p = self._sess_player(sess)
        if p is None:
            return None
        return self._find_lobby_of_player(p["id"])

    def mm_set_lobby_data(self, sess, req, params):
        lob = self._own_lobby(sess)
        if lob is None or not params or params[0].isNull:
            return self.codec.bv_null()
        try:
            msg = self.bolt.Dictionary()
            msg.ParseFromString(params[0].one)
            lob.setdefault("data", {}).update(dict(msg.content))
            self.store.save()
            data_msg = self.bolt.Dictionary(content=dict(lob.get("data", {})))
            self._emit(
                self._lobby_participant_ids(lob),
                "MatchmakingRemoteEventListener",
                "onLobbyDataChanged",
                [self.codec.bv_msg(data_msg)],
            )
        except Exception:
            log.exception("setLobbyData parse error")
        return self.codec.bv_null()

    def mm_delete_lobby_data(self, sess, req, params):
        lob = self._own_lobby(sess)
        if lob is None:
            return self.codec.bv_null()
        keys = []
        if params and not params[0].isNull:
            for raw in self.codec.parse_list(params[0]):
                try:
                    st = self.rpc.String()
                    st.ParseFromString(raw)
                    keys.append(st.value)
                except Exception:
                    pass
            if not keys and params[0].one:
                try:
                    st = self.rpc.String()
                    st.ParseFromString(params[0].one)
                    if st.value:
                        keys.append(st.value)
                except Exception:
                    pass
        for k in keys:
            lob.setdefault("data", {}).pop(k, None)
        self.store.save()
        data_msg = self.bolt.Dictionary(content=dict(lob.get("data", {})))
        self._emit(
            self._lobby_participant_ids(lob),
            "MatchmakingRemoteEventListener",
            "onLobbyDataChanged",
            [self.codec.bv_msg(data_msg)],
        )
        return self.codec.bv_null()

    def mm_set_lobby_owner(self, sess, req, params):
        pid = self.codec.parse_str(params[0]) if params else ""
        lob = self._own_lobby(sess)
        if lob is not None and pid:
            lob["owner_player_id"] = pid
            self.store.save()
            self._emit(
                self._lobby_participant_ids(lob),
                "MatchmakingRemoteEventListener",
                "onLobbyOwnerChanged",
                [self.codec.bv_str(pid)],
            )
        return self.codec.bv_null()

    def mm_set_lobby_name(self, sess, req, params):
        name = self.codec.parse_str(params[0]) if params else ""
        lob = self._own_lobby(sess)
        if lob is not None:
            lob["name"] = name or lob.get("name", "")
            self.store.save()
            self._emit(
                self._lobby_participant_ids(lob),
                "MatchmakingRemoteEventListener",
                "onLobbyNameChanged",
                [self.codec.bv_str(lob["name"])],
            )
        return self.codec.bv_null()

    def mm_set_lobby_type(self, sess, req, params):
        lt = self.codec.parse_enum(params[0]) if params else 0
        lob = self._own_lobby(sess)
        if lob is not None:
            lob["lobby_type"] = int(lt or 0)
            self.store.save()
            self._emit(
                self._lobby_participant_ids(lob),
                "MatchmakingRemoteEventListener",
                "onLobbyTypeChanged",
                [self.codec.bv_int(int(lt or 0))],
            )
        return self.codec.bv_null()

    def mm_set_lobby_joinable(self, sess, req, params):
        val = self.codec.parse_bool(params[0]) if params else True
        lob = self._own_lobby(sess)
        if lob is not None:
            lob["joinable"] = bool(val)
            self.store.save()
            self._emit(
                self._lobby_participant_ids(lob),
                "MatchmakingRemoteEventListener",
                "onLobbyJoinableChanged",
                [self.codec.bv_bool(bool(val))],
            )
        return self.codec.bv_null()

    def mm_set_lobby_max_members(self, sess, req, params):
        val = self.codec.parse_int(params[0]) if params else 5
        lob = self._own_lobby(sess)
        if lob is not None:
            lob["max_members"] = int(val or 5)
            self.store.save()
            self._emit(
                self._lobby_participant_ids(lob),
                "MatchmakingRemoteEventListener",
                "onLobbyMaxMembersChanged",
                [self._bv_byte(lob["max_members"])],
            )
        return self.codec.bv_null()

    def mm_set_lobby_max_spectators(self, sess, req, params):
        val = self.codec.parse_int(params[0]) if params else 0
        lob = self._own_lobby(sess)
        if lob is not None:
            lob["max_spectators"] = int(val or 0)
            self.store.save()
            self._emit(
                self._lobby_participant_ids(lob),
                "MatchmakingRemoteEventListener",
                "onLobbyMaxSpectatorsChanged",
                [self._bv_byte(lob["max_spectators"])],
            )
        return self.codec.bv_null()

    def mm_set_lobby_photon_game(self, sess, req, params):
        lob = self._own_lobby(sess)
        if lob is None or not params or params[0].isNull:
            return self.codec.bv_null()
        try:
            pg = self.bolt.PhotonGame()
            pg.ParseFromString(params[0].one)
            lob["photon_game"] = {
                "region": pg.region,
                "roomId": pg.roomId,
                "appVersion": pg.appVersion,
                "customProperties": dict(pg.customProperties),
            }
            self.store.save()
            log.info("lobby %s photonGame room=%r", lob["id"], pg.roomId)
            pg_msg = self.bolt.PhotonGame(
                region=pg.region, roomId=pg.roomId, appVersion=pg.appVersion
            )
            for k, v in pg.customProperties.items():
                pg_msg.customProperties[str(k)] = str(v)
            self._emit(
                self._lobby_participant_ids(lob),
                "MatchmakingRemoteEventListener",
                "onLobbyPhotonGameChanged",
                [self.codec.bv_msg(pg_msg)],
            )
        except Exception:
            log.exception("setLobbyPhotonGame parse error")
        return self.codec.bv_null()

    def mm_get_lobby_photon_game(self, sess, req, params):
        lid = self.codec.parse_str(params[0]) if params else ""
        lob = self.store.data.get("lobbies", {}).get(lid)
        if lob is None or not lob.get("photon_game"):
            return self.codec.bv_null()
        pg = lob["photon_game"]
        msg = self.bolt.PhotonGame(
            region=pg.get("region", ""),
            roomId=pg.get("roomId", ""),
            appVersion=pg.get("appVersion", ""),
        )
        for k, v in (pg.get("customProperties") or {}).items():
            msg.customProperties[str(k)] = str(v)
        return self.codec.bv_msg(msg)

    def mm_set_lobby_game_server(self, sess, req, params):
        gsid = self.codec.parse_str(params[0]) if params else ""
        lob = self._own_lobby(sess)
        if lob is not None:
            lob["game_server"] = gsid
            self.store.save()
            self._emit(
                self._lobby_participant_ids(lob),
                "MatchmakingRemoteEventListener",
                "onLobbyGameServerChanged",
                [self.codec.bv_msg(self.bolt.GameServer(id=str(gsid or "")))],
            )
        return self.codec.bv_null()

    def mm_get_lobby_game_server(self, sess, req, params):
        lid = self.codec.parse_str(params[0]) if params else ""
        lob = self.store.data.get("lobbies", {}).get(lid)
        if lob is None or not lob.get("game_server"):
            return self.codec.bv_null()
        return self.codec.bv_msg(
            self.bolt.GameServerDetails(
                id=str(lob.get("game_server", "")), successfulResponse=True
            )
        )

    def mm_invite_player(self, sess, req, params):
        return self._invite_player(sess, params, 1)

    def mm_invite_player_as(self, sess, req, params):
        ptype = self.codec.parse_enum(params[1]) if len(params) > 1 else 1
        return self._invite_player(sess, params, int(ptype or 1))

    def _invite_player(self, sess, params, ptype):
        pid = self.codec.parse_str(params[0]) if params else ""
        lob = self._own_lobby(sess)
        p = self._sess_player(sess)
        if lob is not None and pid:
            key = "spectator_invites" if ptype == 2 else "invites"
            if pid not in lob.setdefault(key, []):
                lob[key].append(pid)
                self.store.save()
            target = self.store.get_player(pid)
            if target is not None:
                pf_target = self._player_friend_msg(target, 0)
                ev = (
                    "onNewSpectatorInvitedToLobby"
                    if ptype == 2
                    else "onNewPlayerInvitedToLobby"
                )
                self._emit(
                    self._lobby_participant_ids(lob),
                    "MatchmakingRemoteEventListener",
                    ev,
                    [
                        self.codec.bv_str(p["id"] if p else ""),
                        self.codec.bv_msg(pf_target),
                    ],
                )
                inv_ev = (
                    "onReceivedSpectatorInviteToLobby"
                    if ptype == 2
                    else "onReceivedInviteToLobby"
                )
                pf_sender = (
                    self._player_friend_msg(p, 0) if p else self.bolt.PlayerFriend()
                )
                self._emit(
                    [pid],
                    "MatchmakingRemoteEventListener",
                    inv_ev,
                    [self.codec.bv_msg(pf_sender), self.codec.bv_str(lob["id"])],
                )
        return self.codec.bv_null()

    def mm_refuse_invite(self, sess, req, params):
        lid = self.codec.parse_str(params[0]) if params else ""
        p = self._sess_player(sess)
        lob = self.store.data.get("lobbies", {}).get(lid)
        if lob is not None and p is not None:
            for key in ("invites", "spectator_invites"):
                if p["id"] in lob.get(key, []):
                    lob[key].remove(p["id"])
            self.store.save()
            self._emit(
                self._lobby_participant_ids(lob),
                "MatchmakingRemoteEventListener",
                "onRefuseInviteToLobby",
                [
                    self.codec.bv_str(lob.get("owner_player_id", "")),
                    self.codec.bv_str(p["id"]),
                ],
            )
        return self.codec.bv_null()

    def mm_revoke_invite(self, sess, req, params):
        pid = self.codec.parse_str(params[0]) if params else ""
        lob = self._own_lobby(sess)
        p = self._sess_player(sess)
        if lob is not None:
            for key in ("invites", "spectator_invites"):
                if pid in lob.get(key, []):
                    lob[key].remove(pid)
            self.store.save()
            self._emit(
                self._lobby_participant_ids(lob) + [pid],
                "MatchmakingRemoteEventListener",
                "onRevokeInviteToLobby",
                [
                    self.codec.bv_str(p["id"] if p else lob.get("owner_player_id", "")),
                    self.codec.bv_str(pid),
                ],
            )
        return self.codec.bv_null()

    def mm_change_lobby_player_type(self, sess, req, params):
        ptype = self.codec.parse_enum(params[0]) if params else 1
        p = self._sess_player(sess)
        lob = self._own_lobby(sess)
        if lob is not None and p is not None:
            pid = p["id"]
            lob["members"] = [x for x in lob.get("members", []) if x != pid]
            lob["spectators"] = [x for x in lob.get("spectators", []) if x != pid]
            if int(ptype or 1) == 2:
                lob.setdefault("spectators", []).append(pid)
            else:
                lob.setdefault("members", []).append(pid)
            self.store.save()
            self._emit(
                self._lobby_participant_ids(lob),
                "MatchmakingRemoteEventListener",
                "onLobbyPlayerTypeChanged",
                [self.codec.bv_str(pid), self.codec.bv_int(int(ptype or 1))],
            )
        return self.codec.bv_null()

    def mm_change_lobby_other_player_type(self, sess, req, params):
        pid = self.codec.parse_str(params[0]) if params else ""
        ptype = self.codec.parse_enum(params[1]) if len(params) > 1 else 1
        lob = self._own_lobby(sess)
        if lob is not None and pid:
            lob["members"] = [x for x in lob.get("members", []) if x != pid]
            lob["spectators"] = [x for x in lob.get("spectators", []) if x != pid]
            if int(ptype or 1) == 2:
                lob.setdefault("spectators", []).append(pid)
            else:
                lob.setdefault("members", []).append(pid)
            self.store.save()
            self._emit(
                self._lobby_participant_ids(lob),
                "MatchmakingRemoteEventListener",
                "onLobbyPlayerTypeChanged",
                [self.codec.bv_str(pid), self.codec.bv_int(int(ptype or 1))],
            )
        return self.codec.bv_null()

    def mm_kick_player(self, sess, req, params):
        pid = self.codec.parse_str(params[0]) if params else ""
        p = self._sess_player(sess)
        lob = self._own_lobby(sess)
        if lob is not None and pid:
            old_ids = self._lobby_participant_ids(lob)
            lob["members"] = [x for x in lob.get("members", []) if x != pid]
            lob["spectators"] = [x for x in lob.get("spectators", []) if x != pid]
            self.store.save()
            self._emit(
                old_ids,
                "MatchmakingRemoteEventListener",
                "onPlayerKickedFromLobby",
                [self.codec.bv_str(p["id"] if p else ""), self.codec.bv_str(pid)],
            )
        return self.codec.bv_null()

    def mm_lobby_list(self, sess, req, params):
        lobbies = list(self.store.data.get("lobbies", {}).values())
        return self.codec.bv_msg_array([self._lobby_proto(l) for l in lobbies])

    def mm_invites_to_lobby(self, sess, req, params):
        return self.codec.bv_array([])

    def mm_send_lobby_chat(self, sess, req, params):
        message = (self.codec.parse_str(params[0]) if len(params) > 0 else "") or ""
        if not message:
            return self.codec.bv_null()
        p = self._sess_player(sess)
        lob = self._own_lobby(sess)
        if lob is not None and p is not None:
            self._emit(
                self._lobby_participant_ids(lob),
                "MatchmakingRemoteEventListener",
                "onLobbyChatMessage",
                [self.codec.bv_str(p["id"]), self.codec.bv_str(message)],
            )
        return self.codec.bv_null()

    def _clan_user_message(self, entry):
        return self.bolt.ClanUserMessage(
            id=str(entry.get("id", "")),
            timestamp=int(entry.get("timestamp", 0)),
            messageType=self.bolt.MessageType_ChatMessage,
            chatMessage=self.bolt.ClanChatMessage(
                senderId=str(entry.get("sender_id", "")),
                message=str(entry.get("message", "")),
            ),
        )

    def get_clan_chat_messages(self, sess, req, params):
        p = self._sess_player(sess)
        if p is None:
            return self.codec.bv_array([])
        cid = p.get("clan_id")
        c = self.store.data.get("clans", {}).get(cid) if cid else None
        if c is None:
            return self.codec.bv_array([])
        count = self.codec.parse_int(params[1]) if len(params) > 1 else 20
        if not count or count < 1:
            count = 20
        msgs = c.get("chat_messages", [])[-int(count) :]
        return self.codec.bv_msg_array([self._clan_user_message(m) for m in msgs])

    def get_clan_log_messages(self, sess, req, params):
        p = self._sess_player(sess)
        if p is None:
            return self.codec.bv_array([])
        cid = p.get("clan_id")
        c = self.store.data.get("clans", {}).get(cid) if cid else None
        if c is None:
            return self.codec.bv_array([])
        return self.codec.bv_msg_array(
            [
                self.bolt.ClanUserMessage(
                    id=str(e.get("id", "")),
                    timestamp=int(e.get("timestamp", 0)),
                    messageType=self.bolt.MessageType_LogMessage,
                    logMessage=self.bolt.ClanLogMessage(
                        clanLogType=int(e.get("log_type", 0)),
                        changedClanType=int(e.get("changed_clan_type", 0)),
                        changedClanName=str(e.get("changed_clan_name", "")),
                        changedClanTag=str(e.get("changed_clan_tag", "")),
                        primaryMember=str(e.get("primary_member", "")),
                        secondaryMember=str(e.get("secondary_member", "")),
                        changedMaxMemberCount=int(e.get("changed_max_member_count", 0)),
                        assignedRole=int(e.get("assigned_role", 0)),
                    ),
                )
                for e in c.get("log_messages", [])
            ]
        )

    def send_clan_chat_message(self, sess, req, params):
        message = (self.codec.parse_str(params[0]) if len(params) > 0 else "") or ""
        p = self._sess_player(sess)
        if not message or p is None:
            return self.codec.bv_null()
        cid = p.get("clan_id")
        c = self.store.data.get("clans", {}).get(cid) if cid else None
        if c is None:
            return self.codec.bv_null()
        now = int(time.time() * 1000)
        entry = {
            "id": f"cm_{now}_{int(self.store.data.get('next_item', 1))}",
            "timestamp": now,
            "sender_id": p["id"],
            "message": message,
        }
        msgs = c.setdefault("chat_messages", [])
        msgs.append(entry)
        if len(msgs) > 200:
            del msgs[:-200]
        self.store.save()
        msg = self._clan_user_message(entry)
        ids = [m.get("player_id") for m in c.get("members", [])]
        self._emit(
            ids,
            "ClanMessagesRemoteEventListener",
            "onIncomingClanChatMessage",
            [self.codec.bv_msg(msg)],
        )
        log.info("clan chat [%s] %s: %s", cid, p["id"], message)
        return self.codec.bv_null()

    def global_chat_send(self, sess, req, params):
        topic = self.codec.parse_str(params[0]) if len(params) > 0 else ""
        message = (self.codec.parse_str(params[1]) if len(params) > 1 else "") or ""
        p = self._sess_player(sess)
        if not message or p is None:
            return self.codec.bv_null()
        msg = self.bolt.GlobalChatUserMessage(
            message=message,
            senderId=p["id"],
            timestamp=int(time.time() * 1000),
        )
        log.info("global chat [%s] %s: %s", topic, p["id"], message)
        self._emit_all(
            "GlobalChatRemoteEventListener",
            "onIncomingGlobalChatMessage",
            [self.codec.bv_msg(msg)],
        )
        return self.codec.bv_null()

    # ---- 0.15.6 backend matchmaking ----
    def _mm_v2_player_proto(self, p):
        return self.bolt.MmPlayer(
            id=str(p.get("id", "")),
            name=str(p.get("name", "")),
            online=True,
            confirmed=True,
            clanId="",
        )

    def mm_v2_start(self, sess, req, params):
        p = self._sess_player(sess)
        if p is None:
            return self.codec.bv_null()
        try:
            request = self.bolt.MmMatchmakingRequest()
            if params and not params[0].isNull:
                request.ParseFromString(params[0].one)
            profile = request.profile
            group_id = request.groupId or p["id"]
        except Exception:
            log.exception("mm_v2_start parse failed")
            profile = ""
            group_id = p["id"]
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
        # Event listener and event names recovered from the 0.15.6 dump
        # (IMatchmakingRemoteListener / OnMatchmaking* method names).
        listener = "IMatchmakingRemoteListener"
        # Ask the client to confirm, then finish immediately for solo matches.
        try:
            progress = self.bolt.OnMatchmakingProgressEvent(
                taskId=task_id,
                matchGroup=self.bolt.MmMatchGroup(filterCondition=profile),
            )
            self._emit(
                [p["id"]],
                listener,
                "OnMatchmakingProgress",
                [self.codec.bv_msg(progress)],
            )
        except Exception:
            log.exception("mm_v2 progress event failed")
        try:
            team = self.bolt.MmTeamGroup(
                groups=[self.bolt.MmGroup(players=[self._mm_v2_player_proto(p)])]
            )
            mg = self.bolt.MmMatchGroup(teams=[team], filterCondition=profile)
            done = self.bolt.OnMatchmakingDoneEvent(id=match_id, matchGroup=mg)
            self._emit(
                [p["id"]], listener, "OnMatchmakingDone", [self.codec.bv_msg(done)]
            )
        except Exception:
            log.exception("mm_v2 done event failed")
        log.info("mm_v2 start player=%s task=%s match=%s", p["id"], task_id, match_id)
        return self.codec.bv_null()

    def mm_v2_confirm(self, sess, req, params):
        return self.codec.bv_null()

    def mm_v2_cancel(self, sess, req, params):
        return self.codec.bv_null()

    def _crypt_bv_0156(self, bv, decrypt):
        out = self.rpc.BinaryValue()
        out.isNull = bv.isNull
        if bv.one:
            out.one = (
                rpc026.aes_cbc_decrypt(rpc026.INITIAL_KEY, rpc026.INITIAL_IV, bv.one)
                if decrypt
                else rpc026.aes_cbc_encrypt(
                    rpc026.INITIAL_KEY, rpc026.INITIAL_IV, bv.one
                )
            )
        for part in bv.array:
            out.array.append(
                rpc026.aes_cbc_decrypt(rpc026.INITIAL_KEY, rpc026.INITIAL_IV, part)
                if decrypt
                else rpc026.aes_cbc_encrypt(rpc026.INITIAL_KEY, rpc026.INITIAL_IV, part)
            )
        return out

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
            return self.codec.bv_null()
        params = list(req.params)
        encrypted = self.version == "0.15.6" and key in ENCRYPTED_METHODS_0156
        if encrypted:
            try:
                params = [self._crypt_bv_0156(p, True) for p in params]
            except Exception:
                log.exception("decrypt failed for %s.%s", *key)
                return self.codec.bv_null()
        try:
            ret = fn(sess, req, params)
        except Exception:
            log.exception("handler error for %s.%s", req.serviceName, req.methodName)
            raise
        if ret is None:
            ret = self.codec.bv_null()
        if encrypted and not ret.isNull:
            try:
                ret = self._crypt_bv_0156(ret, False)
            except Exception:
                log.exception("encrypt failed for %s.%s", *key)
                return self.codec.bv_null()
        return ret
