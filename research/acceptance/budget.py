"""Shared spend and abort state of one acceptance run. Safe across workers."""
import math
import threading


class RunAborted(RuntimeError):
    """The run can no longer produce a valid score."""


class Budget:
    """Admit trials until the recorded spend reaches the limit.

    Trials already in progress continue, so the overshoot is bounded by the
    concurrent trials. This is not a substitute for a provider spending limit.
    """

    def __init__(self, limit_usd, prices):
        self.limit = limit_usd
        self.prices = prices
        self.agent = 0.0
        self.user = 0.0
        self.estimated = 0  # Agent replies without an exact price.
        self.rejected = 0  # Calls whose inner arguments broke the declared parameters.
        self.reason = None
        self._lock = threading.Lock()

    def admit(self):
        with self._lock:
            if self.reason is None and self.agent + self.user >= self.limit:
                self.reason = "budget exhausted"
            if self.reason is not None:
                raise RunAborted(self.reason)

    def abort(self, reason):
        with self._lock:
            self.reason = self.reason or reason

    def charge_agent(self, cost, inputs, outputs):
        """Price the known tokens at the full input rate if the cost is unknown."""
        with self._lock:
            if cost is None:
                self.estimated += 1
                cost = (inputs * self.prices["input"] + outputs * self.prices["output"]) / 1e6
            self.agent += cost

    def charge_user(self, cost):
        if type(cost) in (int, float) and math.isfinite(cost) and cost > 0:
            with self._lock:
                self.user += cost

    def note_rejected(self):
        with self._lock:
            self.rejected += 1

    def report(self):
        with self._lock:
            return dict(limit_usd=self.limit, agent_usd=self.agent, user_usd=self.user,
                        estimated_replies=self.estimated,
                        rejected_inner_calls=self.rejected)
