"""
QualityLens chat assistant (Lab 2).

A process quality (SPC) assistant built with the OpenAI Python SDK and the
Chat Completions API. The SDK is pointed at Google's OpenAI-compatible Gemini
endpoint, so the same code works with an OpenAI key by changing BASE_URL and
the model name.

Features
- API key read from Google Colab Secrets or an environment variable, never
  written in the code.
- Single-turn questions (no memory).
- Multi-turn ChatSession with conversational memory (sliding window).
- Exception handling with retries for temporary errors and clear messages
  for permanent ones.

Run from a terminal:   python qualitylens_chat.py
"""

# ---------------------------------------------------------------------------
# 1. Imports and configuration
# ---------------------------------------------------------------------------
import os
import time
from pathlib import Path

from openai import (
    OpenAI,
    APIConnectionError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    InternalServerError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
)

# Gemini's OpenAI-compatible endpoint. For OpenAI itself, set
# QUALITYLENS_BASE_URL to "https://api.openai.com/v1".
BASE_URL = os.getenv(
    "QUALITYLENS_BASE_URL",
    "https://generativelanguage.googleapis.com/v1beta/openai/",
)
API_KEY_NAME = "GEMINI_API_KEY"   # name of the Colab secret / environment variable
MAX_HISTORY_TURNS = 6             # user + assistant pairs kept in memory
MAX_INPUT_CHARS = 4000            # reject very long inputs before calling the API

# The assistant's instructions live in config/system_prompt.md, next to this
# file (or in the working folder when the code runs inside a notebook).
BASE_DIR = Path(__file__).parent if "__file__" in globals() else Path.cwd()
PROMPT_FILE = BASE_DIR / "config" / "system_prompt.md"
DEFAULT_SYSTEM_PROMPT = (
    "You are QualityLens, a Six Sigma Black Belt who helps quality engineers "
    "check whether a manufacturing process is stable and capable. Stay on "
    "quality and SPC topics and never invent data."
)


def load_system_prompt():
    """Read the assistant's instructions from config/system_prompt.md if it exists."""
    if PROMPT_FILE.exists():
        return PROMPT_FILE.read_text(encoding="utf-8").strip()
    return DEFAULT_SYSTEM_PROMPT


# ---------------------------------------------------------------------------
# 2. Secure API key handling
# ---------------------------------------------------------------------------
def load_api_key(name=API_KEY_NAME):
    """Return the API key from Colab Secrets, or from an environment variable.

    The key is never printed or stored in the notebook. Raises RuntimeError
    with setup instructions if no key is found.
    """
    key = None
    try:
        from google.colab import userdata  # only available inside Colab
        key = userdata.get(name)
    except ImportError:
        pass                    # not running in Colab
    except Exception:
        pass                    # secret missing or notebook access not granted
    key = key or os.getenv(name)
    if not key:
        raise RuntimeError(
            f"No API key found. In Colab, add a secret called {name} (key icon "
            f"in the left sidebar) and allow notebook access. Locally, run: "
            f"export {name}=your_key"
        )
    return key


def mask_key(key):
    """Show only the first 4 characters, so screenshots never expose the key."""
    return key[:4] + "..." + f" ({len(key)} characters)"


def make_client(api_key, base_url=BASE_URL, timeout=60.0):
    """Create the OpenAI client.

    max_retries=0 turns off the SDK's own retries so that our call_chat()
    function handles every error and the behaviour is visible.
    """
    return OpenAI(api_key=api_key, base_url=base_url, timeout=timeout, max_retries=0)


def choose_model(client, preferred=None):
    """Pick a model: the preferred name if given, otherwise the first
    'flash-lite' model the API offers (fast and within free-tier limits)."""
    if preferred:
        return preferred
    ids = [m.id.replace("models/", "") for m in client.models.list()]
    for keyword in ("flash-lite", "flash"):
        matches = sorted(i for i in ids if keyword in i and "preview" not in i
                         and "image" not in i and "tts" not in i and "audio" not in i)
        if matches:
            return matches[-1]
    raise RuntimeError("No suitable chat model found in the model list.")


# ---------------------------------------------------------------------------
# 3. Core API call with exception handling
# ---------------------------------------------------------------------------
class QualityLensError(Exception):
    """A clear, user-facing error raised instead of raw SDK exceptions."""


def validate_input(text):
    """Reject empty or very long input before spending an API call."""
    if text is None or not str(text).strip():
        raise ValueError("Please type a question; the input was empty.")
    if len(text) > MAX_INPUT_CHARS:
        raise ValueError(
            f"Input is {len(text)} characters; the limit is {MAX_INPUT_CHARS}. "
            "Send the data in smaller parts."
        )
    return text.strip()


# Temporary errors: worth retrying after a short wait.
RETRYABLE = (RateLimitError, APITimeoutError, APIConnectionError, InternalServerError)


def call_chat(client, messages, model, temperature=0.3, max_tokens=1500,
              retries=3, backoff=2.0, verbose=True):
    """Send messages to the Chat Completions API and return the reply text.

    - Temporary errors (rate limit, timeout, connection, server error) are
      retried with exponential backoff: 2 s, 4 s, 8 s.
    - Permanent errors (bad key, unknown model, bad request) are turned into
      QualityLensError with a message that says what to fix.
    """
    for attempt in range(1, retries + 2):
        try:
            response = client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            reply = response.choices[0].message.content
            if not reply:
                raise QualityLensError("The model returned an empty reply. Try rephrasing.")
            return reply.strip()

        except RETRYABLE as err:
            if attempt > retries:
                raise QualityLensError(
                    f"Service still unavailable after {retries} retries "
                    f"({type(err).__name__}). Try again in a minute."
                ) from err
            wait = backoff ** attempt
            if verbose:
                print(f"[retry {attempt}/{retries}] {type(err).__name__}, waiting {wait:.0f} s")
            time.sleep(wait)

        except (AuthenticationError, PermissionDeniedError) as err:
            raise QualityLensError(
                "The API key was rejected. Check the GEMINI_API_KEY secret."
            ) from err
        except NotFoundError as err:
            raise QualityLensError(
                f"Model '{model}' was not found. Use choose_model() to pick an available one."
            ) from err
        except BadRequestError as err:
            # Gemini's endpoint answers an invalid key with 400 (Bad Request),
            # not 401, so check the error details for a key problem first.
            # (Found in the first test run, where 7d showed only "Error code: 400".)
            details = f"{err.message} {getattr(err, 'body', '')}".lower()
            if "api key" in details or "api_key" in details:
                raise QualityLensError(
                    "The API key was rejected. Check the GEMINI_API_KEY secret."
                ) from err
            raise QualityLensError(f"The request was rejected: {err.message}") from err


# ---------------------------------------------------------------------------
# 4. Single-turn conversation (no memory)
# ---------------------------------------------------------------------------
def single_turn(client, prompt, model, system_prompt=None, **kwargs):
    """Ask one independent question. Nothing is remembered afterwards."""
    prompt = validate_input(prompt)
    messages = [
        {"role": "system", "content": system_prompt or load_system_prompt()},
        {"role": "user", "content": prompt},
    ]
    return call_chat(client, messages, model, **kwargs)


# ---------------------------------------------------------------------------
# 5. Multi-turn conversation with memory
# ---------------------------------------------------------------------------
class ChatSession:
    """A conversation that remembers earlier messages.

    Memory is a list of {"role", "content"} messages. Before each call the
    system prompt is placed first and only the last `max_turns` exchanges
    are sent (a sliding window), which keeps requests within the model's
    context and the free-tier token limits.
    """

    def __init__(self, client, model, system_prompt=None, max_turns=MAX_HISTORY_TURNS, **call_kwargs):
        self.client = client
        self.model = model
        self.system_prompt = system_prompt or load_system_prompt()
        self.max_turns = max_turns
        self.call_kwargs = call_kwargs
        self.history = []

    def _window(self):
        """The most recent max_turns exchanges (2 messages per exchange)."""
        return self.history[-2 * self.max_turns:] if self.max_turns > 0 else []

    def build_messages(self, user_text):
        return ([{"role": "system", "content": self.system_prompt}]
                + self._window()
                + [{"role": "user", "content": user_text}])

    def ask(self, user_text):
        """Send a message with the remembered context and store the exchange.

        The exchange is saved only if the call succeeds, so a failed request
        never leaves a question without an answer in memory.
        """
        user_text = validate_input(user_text)
        reply = call_chat(self.client, self.build_messages(user_text), self.model, **self.call_kwargs)
        self.history.append({"role": "user", "content": user_text})
        self.history.append({"role": "assistant", "content": reply})
        return reply

    def reset(self):
        """Forget the whole conversation."""
        self.history.clear()

    @property
    def turns(self):
        return len(self.history) // 2

    def show_history(self, width=90):
        """Print a short view of what is in memory."""
        print(f"Memory: {self.turns} exchange(s), window = last {self.max_turns}")
        for i, msg in enumerate(self.history, 1):
            text = " ".join(msg["content"].split())
            print(f"{i:>2}. {msg['role']:<9} {text[:width]}{'...' if len(text) > width else ''}")


# ---------------------------------------------------------------------------
# 6. Helper for demos: print an answer or a friendly error
# ---------------------------------------------------------------------------
def show(label, func, *args, **kwargs):
    """Run func and print its result, or print the handled error."""
    print(f"=== {label} ===")
    try:
        print(func(*args, **kwargs))
    except (ValueError, QualityLensError, RuntimeError) as err:
        print(f"[handled {type(err).__name__}] {err}")
    print()


# ---------------------------------------------------------------------------
# 7. Command-line chat loop
# ---------------------------------------------------------------------------
def main():
    client = make_client(load_api_key())
    model = choose_model(client, os.getenv("QUALITYLENS_MODEL"))
    session = ChatSession(client, model)
    print(f"QualityLens ({model}). Commands: /history, /reset, /quit")
    while True:
        try:
            text = input("\nYou: ")
        except (EOFError, KeyboardInterrupt):
            break
        if text.strip() == "/quit":
            break
        if text.strip() == "/reset":
            session.reset()
            print("Memory cleared.")
            continue
        if text.strip() == "/history":
            session.show_history()
            continue
        try:
            print("\nQualityLens:", session.ask(text))
        except (ValueError, QualityLensError) as err:
            print(f"[error] {err}")


if __name__ == "__main__":
    main()
