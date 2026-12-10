"""Read and write calpine's YAML configuration file.

The configuration is the source of truth for the running app.  It lives at
``CONFIG_PATH`` (``config.yml`` in development, ``/data/config.yml`` in the
container) so it can be mounted on a volume and edited from the settings page.
"""

import os
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

DEFAULT_PATH = "config.yml"

HEADER = """\
# calpine configuration
# Edit this file from the Settings page (/settings) or directly on disk.
# Saving from Settings applies the changes to the running app immediately,
# except for `debug`, which takes effect the next time calpine starts.
"""

TOP_LEVEL_KEYS = {"timezone", "caldav", "debug"}
CALDAV_KEYS = {"url", "username", "password"}


class ConfigError(ValueError):
    """A config file that cannot be parsed or that contains invalid values."""


def config_path():
    """Where the config file lives, overridable for tests and Docker."""
    return Path(os.environ.get("CONFIG_PATH") or DEFAULT_PATH).expanduser()


def _environment(name, default=""):
    value = os.environ.get(name)
    return value if value else default


def default_config():
    """Reasonable defaults, seeded from the old environment variables.

    Existing deployments that still set TZ/CALDAV_* get those values the first
    time they open the settings page, which makes the move to config.yml less
    disruptive.
    """
    return {
        "timezone": _environment("TZ", "UTC"),
        "caldav": {
            "url": _environment("CALDAV_URL", "http://localhost:5232/"),
            "username": os.environ.get("CALDAV_USERNAME", ""),
            "password": os.environ.get("CALDAV_PASSWORD", ""),
        },
        "debug": os.environ.get("FLASK_DEBUG") == "1",
    }


def default_yaml():
    return HEADER + yaml.safe_dump(default_config(), sort_keys=False)


def _string(value, label):
    if not isinstance(value, str):
        raise ConfigError(
            f"{label} must be a string; quote values that YAML would read as a "
            "number or boolean"
        )
    return value


def validate(raw, base=None):
    """Parse and validate raw YAML, returning the normalised config mapping."""
    base = base or default_config()
    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError as error:
        raise ConfigError(f"Invalid YAML: {error}") from error
    if data is None:
        raise ConfigError("The config file is empty")
    if not isinstance(data, dict):
        raise ConfigError("The config file must be a YAML mapping")

    unknown = set(data) - TOP_LEVEL_KEYS
    if unknown:
        raise ConfigError(f"Unknown option(s): {', '.join(sorted(unknown))}")

    timezone = _string(data.get("timezone", base["timezone"]), "timezone").strip()
    if not timezone:
        raise ConfigError("timezone cannot be empty")
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise ConfigError(
            f"timezone must be a valid IANA timezone, got {timezone!r}"
        ) from error

    caldav_data = data.get("caldav")
    if caldav_data is None:
        caldav_data = {}
    if not isinstance(caldav_data, dict):
        raise ConfigError("caldav must be a mapping with url, username and password")
    unknown = set(caldav_data) - CALDAV_KEYS
    if unknown:
        raise ConfigError(f"Unknown caldav option(s): {', '.join(sorted(unknown))}")

    caldav = dict(base["caldav"])
    caldav.update(caldav_data)
    url = _string(caldav["url"], "caldav.url").strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ConfigError(
            "caldav.url must include a scheme and host, e.g. http://localhost:5232/"
        )
    caldav["url"] = url
    caldav["username"] = _string(caldav["username"], "caldav.username")
    caldav["password"] = _string(caldav["password"], "caldav.password")

    debug = data.get("debug", base["debug"])
    if not isinstance(debug, bool):
        raise ConfigError("debug must be true or false")

    return {"timezone": timezone, "caldav": caldav, "debug": debug}


class ConfigStore:
    def __init__(self, path):
        self.path = Path(path)

    def raw_text(self):
        try:
            return self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return default_yaml()

    def load(self):
        return validate(self.raw_text())

    def ensure(self):
        """Create the file on first run so it exists on the mounted volume."""
        if not self.path.exists():
            self.save(self.raw_text())

    def save(self, raw):
        """Validate raw YAML and write it to disk atomically."""
        config = validate(raw)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(f".{self.path.name}.tmp")
        temporary.write_text(raw, encoding="utf-8")
        os.replace(temporary, self.path)
        return config
