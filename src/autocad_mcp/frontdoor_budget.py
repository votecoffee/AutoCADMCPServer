"""Serialized metadata/drawing policy; uncertain expansion never releases capacity."""

import contextlib
import threading

from .coordination import ResourceBusy

METADATA_PROCESSES = 4
METADATA_COMMIT = 128 * 1024 * 1024
DRAWING_PROCESSES = 8
DRAWING_COMMIT = 768 * 1024 * 1024
DEMOTION_MARGIN = 8 * 1024 * 1024
EXPANSION_SLOTS = 2
METADATA_POLICY = (METADATA_PROCESSES, METADATA_COMMIT)
DRAWING_POLICY = (DRAWING_PROCESSES, DRAWING_COMMIT)


class FrontdoorBudget:
    def __init__(self, job, pool):
        self.job, self.pool = job, pool
        self.guard = threading.RLock()
        self.users = 0
        self.lease = None
        self.tier = "metadata"
        self.uncertain = None
        self.closing = False
        if self.job.policy() != METADATA_POLICY:
            raise ValueError("Initial metadata job policy does not match")

    def _policy(self, policy):
        self.job.set_policy(*policy)
        if self.job.policy() != policy:
            raise ValueError("Owned job policy readback differs")

    def _begin(self):
        with self.guard:
            if self.closing or self.uncertain:
                raise ResourceBusy("Drawing memory admission is closed or uncertain; inspect status")
            if self.lease is None:
                # Acquire before expansion or any transaction/effect dispatch.
                self.lease = self.pool.acquire("frontdoor-memory:offline-v2", EXPANSION_SLOTS)
                try:
                    self._policy(DRAWING_POLICY)
                    self.tier = "drawing"
                except Exception as error:
                    self.tier, self.uncertain = "policy_uncertain", type(error).__name__
                    raise ResourceBusy("Drawing memory policy is uncertain; reservation retained") from error
            self.users += 1

    def _demote(self):
        if self.lease is None or self.users or self.closing or self.uncertain:
            return
        try:
            # Only this answering process may remain. A live or unclassified
            # child, retained Python heap, or failed query retains expansion.
            actors, commit = self.job.usage()
            if type(actors) is not int or actors < 1 or type(commit) is not int or commit < 0:
                raise ValueError("Owned job usage is unavailable or inconsistent")
            if actors != 1 or commit > METADATA_COMMIT - DEMOTION_MARGIN:
                return
            self._policy(METADATA_POLICY)
            self.tier = "metadata"
            self.lease.release()
            self.lease = None
        except Exception as error:
            # If unlock failed after successful demotion, keep the LOWER verified
            # policy; re-expanding an uncertain/unlocked claim would be unsafe.
            # Preserve the raw handle and block new drawing dispatch until exit.
            self.uncertain = type(error).__name__
            if self.tier != "metadata":
                self.tier = "policy_uncertain"

    @contextlib.contextmanager
    def drawing(self):
        self._begin()
        try:
            yield
        finally:
            with self.guard:
                self.users -= 1
                self._demote()

    def snapshot(self, *, reclaim=False):
        with self.guard:
            if reclaim:
                self._demote()
            return {
                "tier": self.tier,
                "active_drawing_users": self.users,
                "expansion_reservation": self.lease.state if self.lease else "none",
                "expansion_slot": self.lease.slot if self.lease else None,
                "expansion_limit": EXPANSION_SLOTS,
                "metadata_private_commit_limit_bytes": METADATA_COMMIT,
                "drawing_private_commit_limit_bytes": DRAWING_COMMIT,
                "metadata_configured_actor_limit": METADATA_PROCESSES,
                "drawing_configured_actor_limit": DRAWING_PROCESSES,
                "demotion_margin_bytes": DEMOTION_MARGIN,
                "uncertain": self.uncertain,
                "accepting_drawing": not self.closing and self.uncertain is None,
                "scope": "This new frontdoor job; legacy generations and external console helpers are additional",
            }

    def close_admission(self):
        with self.guard:
            self.closing = True
            # Do not drop a large/uncertain reservation during Python teardown.
            # The noninherited raw handle closes when this OS process exits.
