from enum import Enum


class ThreatState(str, Enum):
    SAFE = "SAFE"
    THREAT = "THREAT"
    RECOVERY = "RECOVERY"
    DEGRADED = "DEGRADED"
    PANIC = "PANIC"


class ThreatMachine:
    def __init__(self):
        self.state = ThreatState.SAFE
        self._last_ts = None
        self._started = None
        self._unhealthy_since = None
        self._recovery_since = None
        self._consecutive = 0
        self._panic = False

    def toggle_panic(self):
        self._panic = not self._panic
        if self._panic:
            self.state = ThreatState.PANIC
        else:
            # Re-evaluate health and recover conservatively on the next update.
            self.state = ThreatState.DEGRADED
            self._recovery_since = None
            self._consecutive = 0
        return self.state

    def update(self, face, now):
        if self._started is None:
            self._started = now
        new = face is not None and (self._last_ts is None or face.ts > self._last_ts)
        if new:
            self._last_ts = face.ts
            if face.healthy:
                self._unhealthy_since = None
            elif self._unhealthy_since is None:
                self._unhealthy_since = now
            if not face.healthy:
                self._consecutive = 0
        stale = now - (self._last_ts if self._last_ts is not None else self._started) >= 1.0
        unhealthy = self._unhealthy_since is not None and now - self._unhealthy_since >= 1.0
        if self._panic:
            self.state = ThreatState.PANIC
            return self.state
        if stale or unhealthy:
            self.state = ThreatState.DEGRADED
            self._consecutive = 0
            self._recovery_since = None
            return self.state
        if face is None or not face.healthy:
            return self.state
        if self.state == ThreatState.DEGRADED:
            if new:
                self.state = ThreatState.THREAT if face.count >= 2 else ThreatState.RECOVERY
                self._recovery_since = now if face.count < 2 else None
            return self.state
        if self.state == ThreatState.SAFE:
            if new:
                self._consecutive = self._consecutive + 1 if face.count >= 2 else 0
                if self._consecutive >= 3:
                    self.state = ThreatState.THREAT
                    self._consecutive = 0
        elif self.state == ThreatState.THREAT and new and face.count < 2:
            self.state = ThreatState.RECOVERY
            self._recovery_since = now
        elif self.state == ThreatState.RECOVERY:
            if new and face.count >= 2:
                self.state = ThreatState.THREAT
                self._recovery_since = None
            elif self._recovery_since is not None and now - self._recovery_since >= 1.5:
                self.state = ThreatState.SAFE
                self._recovery_since = None
        return self.state
