import logging
import threading
from abc import ABC, abstractmethod

import requests

logger = logging.getLogger(__name__)


class LLMBackendException(Exception):
    pass


class StopRetriesError(LLMBackendException):
    """Raised when retrying is pointless (e.g. rate limited)."""

    pass


class AtomicFloat:
    def __init__(self, initial_value: float = 0.0):
        self._value = initial_value
        self._lock = threading.Lock()

    def add(self, amount: float) -> float:
        with self._lock:
            self._value += amount
            return self._value

    def get(self) -> float:
        with self._lock:
            return self._value

    def set(self, amount: float) -> float:
        with self._lock:
            self._value = amount
            return self._value


USED_NEURONS = AtomicFloat()


class LLMBackend(ABC):
    """Abstract base — one implementation per server type."""

    @abstractmethod
    def chat(self, messages: list[dict], max_tokens: int = -1) -> str:
        """Send messages, return the assistant reply as a plain string."""
        ...


class CloudflareWorkerBackend(LLMBackend):
    """Cloudflare Workers AI `/ai/run/{model}` endpoint."""

    def __init__(self, account_id: str, model: str, api_token: str):
        self._base_url = (
            f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{model}"
        )
        self._api_token = api_token

    def chat(self, messages: list[dict], max_tokens: int = -1) -> str:
        payload = {
            "messages": messages,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        headers = {"Authorization": f"Bearer {self._api_token}"}

        resp = requests.post(self._base_url, json=payload, headers=headers)

        try:
            resp.raise_for_status()
        except Exception as e:
            if resp.status_code == 429:
                raise StopRetriesError(e)
            logger.debug(resp.text)
            raise

        data = resp.json()

        # check usage
        self._log_usage(data["result"]["usage"])

        return data["result"]["choices"][0]["message"]["content"]

    def _log_usage(self, usage: dict):
        """
        Workers Paid
            free 10,000 Neurons per day
            $0.011 / 1,000 Neurons
        """

        NEURONS_PER_IT = 9_091.0 / 1_000_000.0
        NEURONS_PER_OT = 27_273.0 / 1_000_000.0
        NEURONS_FREE_LIMIT = 10_000
        DOLLARS_PER_NEURON = 0.011 / 1_000.0

        input_neurons = usage["prompt_tokens"] * NEURONS_PER_IT
        output_neurons = usage["completion_tokens"] * NEURONS_PER_OT
        new_neurons = input_neurons + output_neurons
        total_neurons = USED_NEURONS.add(new_neurons)

        if total_neurons <= NEURONS_FREE_LIMIT:
            usage_percent = total_neurons / NEURONS_FREE_LIMIT * 100
            logger.debug(
                f"CFW Neuron Usage: in={input_neurons:.02f}, out={output_neurons:.02f}, "
                f"total={total_neurons:.02f}/{NEURONS_FREE_LIMIT} ({usage_percent:.02f}%)"
            )
        else:
            paid_neurons = total_neurons - NEURONS_FREE_LIMIT
            paid_price = paid_neurons * DOLLARS_PER_NEURON
            logger.debug(
                f"CFW Neuron Usage: in={input_neurons:.02f}, out={output_neurons:.02f}, "
                f"total={total_neurons:.02f}, paid_n={paid_neurons:.02f}, paid_price=${paid_price:.02}"
            )
