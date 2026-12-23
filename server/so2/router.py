"""Route RPC connections to per-version handlers on a shared TCP port."""

import re

from .schema import ORDER


class VersionRouter:
    def __init__(self, handlers_by_version, default_version=None):
        self.handlers = dict(handlers_by_version)
        self.default_version = default_version or (
            "0.11.0" if "0.11.0" in self.handlers else next(iter(self.handlers))
        )
        self.versions = [v for v in ORDER if v in self.handlers]
        for v in self.handlers:
            if v not in self.versions:
                self.versions.append(v)
        self._patterns = [
            (v, re.compile(re.escape(v.encode("ascii")))) for v in self.versions
        ]

    def _blob(self, req):
        parts = [
            req.serviceName.encode("utf-8", "ignore"),
            req.methodName.encode("utf-8", "ignore"),
        ]
        for bv in req.params:
            if bv.one:
                parts.append(bv.one)
            if bv.array:
                parts.extend(bv.array)
        return b"".join(parts)

    def detect_version(self, req):
        # Prefer version strings embedded in auth/game-version payloads.
        blob = self._blob(req)
        found = [
            (blob.find(v.encode()), v)
            for _, (v, pat) in enumerate(self._patterns)
            if pat.search(blob)
        ]
        if found:
            found.sort()
            return found[0][1]
        key = (req.serviceName, req.methodName)
        if (
            key == ("HelloRemoteService", "hello")
            and "0.26.0" in self.handlers
        ):
            return "0.26.0"
        if key == ("TestAuthRemoteService", "encryptedAuth"):
            if "0.26.0" in self.handlers:
                return "0.26.0"
            return "0.15.6" if "0.15.6" in self.handlers else self.default_version
        if (
            key
            in (
                ("PlayerRemoteService", "getPlayerSettings"),
                ("PlayerRemoteService", "setPlayerSettings"),
                ("InventoryRemoteService", "executeRecipe"),
                ("MatchmakingRemoteService", "start"),
            )
            and "0.15.6" in self.handlers
        ):
            return "0.15.6"
        return self.default_version

    def dispatch(self, sess, req):
        if getattr(sess, "version", None) is None:
            sess.version = self.detect_version(req)
            sess.handlers = self.handlers[sess.version]
        h = self.handlers.get(sess.version) or self.handlers[self.default_version]
        return h.dispatch(sess, req)
