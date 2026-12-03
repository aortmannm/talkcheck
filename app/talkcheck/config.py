"""All settings in one place. Read from the environment (and .env) once, at import.

Code reads `settings.<name>` at the moment it needs a value, never copies it into a module
constant, so tests can monkeypatch a single attribute.
"""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

SR = 16000  # sample rate of the browser's PCM and of everything sent to Whisper
MIN_CHUNK_S, MAX_CHUNK_S = 5.0, 12.0  # live audio goes to Whisper in pieces of this length
CATCHUP_CHUNK_S = 28.0  # backlog is transcribed in pieces of at most one Whisper window

# A point's status only moves forward, in this order.
RANK = {"not_addressed": 0, "announced_for_later": 1, "mentioned": 2, "explained": 3}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    # services
    ollama_url: str = "http://ollama:11434"
    judge_model: str = "qwen3:8b"
    judge_auto_pull: bool = True  # download the judge model at start if Ollama lacks it
    whisper_url: str = "http://whisper:8000"
    whisper_model: str = "small"  # sent as `model`; the bundled service reports its own in /status
    whisper_api_key: str = ""

    # judge
    verify: bool = False  # a second yes/no check before ✅ (tried, too strict; kept for experiments)
    judge_window_s: float = 90.0  # how much recent transcript the judge sees

    # sessions and storage
    resume_grace_s: int = 600  # how long a disconnected talk waits for the browser
    summary_chunk_chars: int = 6000  # longer transcripts are summarised from notes per part
    data_dir: Path = Path("/data")
    # the built web app (web/build in the repository, /app/web in the image)
    web_dir: Path = Path(__file__).resolve().parents[2] / "web" / "build"

    @property
    def sessions_dir(self) -> Path:
        return self.data_dir / "sessions"

    @property
    def lists_path(self) -> Path:
        return self.data_dir / "lists.json"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "talkcheck.db"

    @property
    def whisper_base(self) -> str:
        return self.whisper_url.rstrip("/")


settings = Settings()
