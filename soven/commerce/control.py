"""
The kill switch. Anyone may pause; only the owner's key can resume.

It is stored in the database, so it stops a process that is already running.
COMMERCE_PAUSED=1 pauses too, and can't be lifted from here.
"""

import json

from soven.commerce.clock import stamp, utc_now
from soven.commerce.errors import ApprovalError, CommerceError
from soven.commerce.keys import signed_by


class ControlSwitch:

    def __init__(self, db, audit, config, clock=utc_now):
        self.db, self.audit, self.config, self.clock = db, audit, config, clock

    def paused(self) -> str:
        """Why commerce is paused, or "" when it is running."""

        if self.config.paused:
            return "COMMERCE_PAUSED is set"
        return self.db.meta("paused")

    def pause(self, actor: str, reason: str) -> None:
        if not reason.strip():
            raise ValueError("Say why commerce is being paused.")
        with self.db.transaction():
            self.db.set_meta("paused", reason.strip())
            self.audit.record(actor, "commerce.pause", "commerce", self.config.mode, reason=reason)

    def resume(self, signer) -> None:
        if self.config.paused:
            raise CommerceError("COMMERCE_PAUSED is set; change that setting first.")
        message = json.dumps(["soven-commerce-resume-v1", self.config.mode,
                              stamp(self.clock())]).encode()
        key = self.config.owner_public_key
        if not key or not hasattr(signer, "sign") or not signed_by(key, message, signer.sign(message)):
            self.audit.record("unknown", "commerce.resume", "commerce", self.config.mode, "denied")
            raise ApprovalError("Only the owner's key can resume commerce.")
        with self.db.transaction():
            self.db.set_meta("paused", "")
            self.audit.record("owner", "commerce.resume", "commerce", self.config.mode)
