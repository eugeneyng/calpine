import logging
from datetime import date, datetime, time, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

import caldav
from flask import Flask, jsonify, request, send_from_directory
from icalendar import Calendar, Event, Timezone

from config import ConfigError, ConfigStore, config_path, default_config

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

FREQUENCIES = ("daily", "weekly", "monthly", "yearly")

_calendar = None
TZ_NAME = "UTC"
SERVER_TIMEZONE = ZoneInfo(TZ_NAME)
CALDAV_URL = ""
CALDAV_USERNAME = ""
CALDAV_PASSWORD = ""
DEBUG = False


def apply_config(config):
    """Point the running process at a freshly loaded configuration."""
    global TZ_NAME, SERVER_TIMEZONE, CALDAV_URL, CALDAV_USERNAME, CALDAV_PASSWORD
    global DEBUG, _calendar
    TZ_NAME = config["timezone"]
    SERVER_TIMEZONE = ZoneInfo(TZ_NAME)
    CALDAV_URL = config["caldav"]["url"]
    CALDAV_USERNAME = config["caldav"]["username"]
    CALDAV_PASSWORD = config["caldav"]["password"]
    DEBUG = config["debug"]
    # New credentials or a new server make the cached principal stale.
    _calendar = None


CONFIG = ConfigStore(config_path())
try:
    apply_config(CONFIG.load())
except ConfigError as error:
    # Don't let a broken file stop the app from booting: the settings page can
    # still show the raw text and let the user repair it.
    logger.warning("Could not load %s: %s", CONFIG.path, error)
    apply_config(default_config())


def add_server_timezone(cal):
    has_timed_event = any(
        isinstance(value.dt, datetime) and value.dt.tzinfo == SERVER_TIMEZONE
        for component in cal.walk("VEVENT")
        for name in ("DTSTART", "DTEND", "RECURRENCE-ID")
        for value in [component.get(name)]
        if value is not None and hasattr(value, "dt")
    )
    has_timezone = any(str(component.get("TZID")) == TZ_NAME for component in cal.walk("VTIMEZONE"))
    if has_timed_event and not has_timezone:
        cal.add_component(Timezone.from_tzinfo(SERVER_TIMEZONE, tzid=TZ_NAME, last_date=date(2100, 1, 1)))


def parse_date(value, all_day=False):
    if all_day:
        return date.fromisoformat(value[:10])
    value = value.replace("Z", "+00:00")
    parsed = date.fromisoformat(value) if "T" not in value else datetime.fromisoformat(value)
    if isinstance(parsed, datetime):
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=SERVER_TIMEZONE)
        return parsed.astimezone(SERVER_TIMEZONE)
    return parsed


def is_all_day(component):
    start = component.decoded("DTSTART") if component.get("DTSTART") else None
    return isinstance(start, date) and not isinstance(start, datetime)


def calendar():
    """The CalDAV calendar, resolved once per process.

    Resolving it runs principal discovery and a calendar PROPFIND. Doing that
    on every request added two round-trips to every edit.
    """
    global _calendar
    if _calendar is None:
        client = caldav.DAVClient(
            url=CALDAV_URL,
            username=CALDAV_USERNAME,
            password=CALDAV_PASSWORD,
            # The server sits behind a proxy that gzips responses and weakens
            # their ETags to W/"...".  caldav echoes that ETag in If-Match, and
            # RFC 9110 requires a strong validator there, so Radicale rejects
            # every PUT with 412.  Ask for an uncompressed response so the
            # server returns a strong ETag that the conditional PUT accepts.
            headers={"Accept-Encoding": "identity"},
        )
        calendars = client.principal().calendars()
        if not calendars:
            raise RuntimeError("No CalDAV calendar found")
        _calendar = calendars[0]
    return _calendar


def uid(component):
    return str(component.get("UID"))


def recurrence_id(component):
    value = component.get("RECURRENCE-ID")
    return value.dt.isoformat() if value else None


def event_id(component):
    return uid(component) + (f"|{recurrence_id(component)}" if recurrence_id(component) else "")


def _has_master(ical, series_id):
    # A resource holding only RECURRENCE-ID overrides has no master to edit.
    return any(uid(item) == series_id and not item.get("RECURRENCE-ID") for item in ical.walk("VEVENT"))


def _series_resource_by_href(cal, series_id):
    """GET the series resource straight from its href, or None if it isn't there.

    A series is a single calendar object resource, and Radicale and Baikal both
    name it "<uid>.ics", so this asks for exactly one event instead of the whole
    calendar. A UID-filtered query looks like the better tool but isn't: servers
    without a UID index load every item to evaluate the text-match anyway.
    """
    try:
        resource = caldav.Event(cal.client, url=cal.url.join(f"{series_id}.ics"), parent=cal)
        resource.load()
    except caldav.error.NotFoundError:
        return None
    if not _has_master(Calendar.from_ical(resource.data), series_id):
        return None
    return resource


def find_series(cal, event_id):
    """Fetch the single resource that holds this series.

    This used to walk every event in the calendar and parse each one to match a
    UID, so every edit transferred and parsed the whole calendar. Servers that
    don't name resources after the UID fall back to that walk.
    """
    series_id = event_id.split("|", 1)[0]
    resource = _series_resource_by_href(cal, series_id)
    if resource is not None:
        return resource, Calendar.from_ical(resource.data), series_id
    for candidate in cal.events():
        ical = Calendar.from_ical(candidate.data)
        if _has_master(ical, series_id):
            return candidate, ical, series_id
    return None, None, series_id


def _as_utc(value):
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=SERVER_TIMEZONE)
        return value.astimezone(timezone.utc)
    return value


def find_component(ical, event_id):
    series_id, _, instance = event_id.partition("|")
    wanted = parse_date(instance) if instance else None
    for item in ical.walk("VEVENT"):
        if uid(item) != series_id:
            continue
        value = item.get("RECURRENCE-ID")
        if not instance:
            if value is None:
                return item
        elif value is not None and _as_utc(value.dt) == _as_utc(wanted):
            return item
    return None


def _first(value):
    """vRecur values are one-item lists when parsed from the wire, scalars when built."""
    if isinstance(value, (list, tuple)):
        return value[0] if value else None
    return value


def recurrence_values(component):
    """The frequency and UNTIL date the API exposes for a component."""
    rule = component.get("RRULE")
    if not rule:
        return "none", ""
    frequency = _first(rule.get("FREQ"))
    until = _first(rule.get("UNTIL"))
    return (
        str(frequency).lower() if frequency else "none",
        until.isoformat()[:10] if until else "",
    )


def until_value(value, all_day):
    """RFC 5545 3.3.10: UNTIL is a DATE for all-day events, UTC for timed ones."""
    day = date.fromisoformat(value[:10])
    if all_day:
        return day
    return datetime.combine(day, time(23, 59, 59), tzinfo=SERVER_TIMEZONE).astimezone(timezone.utc)


def event_json(component):
    start = component.decoded("DTSTART")
    end = component.decoded("DTEND") if component.get("DTEND") else None
    frequency, until = recurrence_values(component)
    recurring = bool(component.get("RRULE") or component.get("RECURRENCE-ID"))
    return {
        "id": event_id(component),
        "seriesId": uid(component),
        "recurrenceId": recurrence_id(component),
        "recurring": recurring,
        "frequency": frequency,
        "until": until,
        "title": str(component.get("SUMMARY", "")),
        "location": str(component.get("LOCATION", "")),
        "start": start.isoformat(),
        "end": end.isoformat() if end else None,
        "allDay": is_all_day(component),
    }


def parse_frequency(value):
    """Validate the repeat dropdown's value, treating an empty string as 'none'."""
    if value in (None, "", "none"):
        return None if value is None else "none"
    if value not in FREQUENCIES:
        raise ValueError(f"Unsupported repeat frequency: {value}")
    return value


def set_recurrence(item, frequency=None, until=None, until_provided=False):
    """Apply only the recurrence fields the request actually carried.

    The calendar list is expanded, so occurrences arrive without an RRULE and
    the client sends this data back only after reading it from the master.
    Rebuilding the rule unconditionally would drop BYDAY/COUNT and can turn a
    finite series into an infinite one.
    """
    rule = item.get("RRULE")
    current_frequency = recurrence_values(item)[0]
    if frequency is not None:
        if frequency == "none":
            if rule is not None:
                del item["RRULE"]
            return
        if rule is None or current_frequency != frequency:
            old_count = _first(rule.get("COUNT")) if rule else None
            old_interval = _first(rule.get("INTERVAL")) if rule else None
            old_until = _first(rule.get("UNTIL")) if rule else None
            if rule is not None:
                del item["RRULE"]
            new_rule = {"FREQ": frequency.upper()}
            if old_interval is not None:
                new_rule["INTERVAL"] = old_interval
            if until_provided and until:
                # RFC 5545 3.3.10: COUNT and UNTIL must not both appear.
                new_rule["UNTIL"] = until_value(until, is_all_day(item))
            else:
                if old_count is not None:
                    new_rule["COUNT"] = old_count
                elif not until_provided and old_until is not None:
                    new_rule["UNTIL"] = old_until
            item.add("RRULE", new_rule)
            return
    if rule is not None and until_provided:
        if until:
            rule.pop("COUNT", None)
            rule["UNTIL"] = until_value(until, is_all_day(item))
        else:
            rule.pop("UNTIL", None)
        item["RRULE"] = rule


def set_property(item, name, value):
    """Rewrite a property in place.

    Assigning straight into an existing property keeps its old parameters and never
    re-serialises to iCalendar basic format -- a datetime assigned onto a DTSTART that
    still carries VALUE=DATE emits `DTSTART:2026-10-22 00:00:00+01:00`, which CalDAV
    servers reject. Dropping the property first lets icalendar re-derive the type.
    """
    if name in item:
        del item[name]
    if value is not None:
        item.add(name, value)


def update_values(item, data):
    all_day = bool(data.get("allDay"))
    set_property(item, "SUMMARY", data.get("title", ""))
    set_property(item, "LOCATION", data.get("location") or None)
    set_property(item, "DTSTART", parse_date(data["start"], all_day))
    if data.get("end"):
        set_property(item, "DTEND", parse_date(data["end"], all_day))
        # RFC 5545 3.6.3: DTEND and DURATION must not both appear.
        set_property(item, "DURATION", None)
    else:
        set_property(item, "DTEND", None)


@app.get("/")
def index():
    return send_from_directory(app.root_path, "index.html")


@app.get("/settings")
def settings():
    # Create the file on first visit so it appears on the mounted volume.
    try:
        CONFIG.ensure()
    except ConfigError as error:
        logger.warning("Could not create %s: %s", CONFIG.path, error)
    return send_from_directory(app.root_path, "settings.html")


@app.get("/api/config")
def get_config():
    try:
        CONFIG.load()
        valid, error = True, ""
    except ConfigError as exc:
        valid, error = False, str(exc)
    return jsonify(
        yaml=CONFIG.raw_text(),
        valid=valid,
        error=error,
        path=str(CONFIG.path),
    )


@app.put("/api/config")
def put_config():
    payload = request.get_json(silent=True) or {}
    raw = payload.get("yaml")
    if not isinstance(raw, str):
        return jsonify(error="Send the configuration as a 'yaml' string"), 400
    try:
        config = CONFIG.save(raw)
    except ConfigError as error:
        return jsonify(error=str(error)), 400
    apply_config(config)
    return jsonify(status="success", path=str(CONFIG.path))


@app.get("/api/timezone")
def get_timezone():
    return jsonify(timezone=TZ_NAME)


@app.get("/api/events")
def get_events():
    try:
        start = parse_date(request.args["start"])
        end = parse_date(request.args["end"])
        result = []
        for resource in calendar().search(start=start, end=end, event=True, expand=True, split_expanded=True):
            ical = Calendar.from_ical(resource.data)
            result.extend(event_json(item) for item in ical.walk("VEVENT"))
        return jsonify(result)
    except Exception as error:
        logger.exception("Could not load events")
        return jsonify(error=str(error)), 500


@app.get("/api/series/<path:series_id>")
def get_series(series_id):
    try:
        resource, cal, series_id = find_series(calendar(), series_id)
        if resource is None:
            return jsonify(error="Event not found"), 404
        master = find_component(cal, series_id)
        if master is None:
            return jsonify(error="Event not found"), 404
        return jsonify(event_json(master))
    except Exception as error:
        logger.exception("Could not load event series")
        return jsonify(error=str(error)), 500


@app.post("/api/events")
def create_event():
    try:
        data = request.json or {}
        try:
            frequency = parse_frequency(data.get("frequency"))
        except ValueError as error:
            return jsonify(error=str(error)), 400
        item = Event()
        item.add("UID", data.get("id") or str(uuid4()))
        item.add("SUMMARY", data["title"])
        if data.get("location"):
            item.add("LOCATION", data["location"])
        all_day = bool(data.get("allDay"))
        item.add("DTSTART", parse_date(data["start"], all_day))
        if data.get("end"):
            item.add("DTEND", parse_date(data["end"], all_day))
        set_recurrence(item, frequency, data.get("until"), "until" in data)
        item.add("DTSTAMP", datetime.now(timezone.utc))
        cal = Calendar()
        cal.add_component(item)
        add_server_timezone(cal)
        calendar().save_event(cal.to_ical())
        return jsonify(event_json(item)), 201
    except Exception as error:
        return jsonify(error=str(error)), 500


@app.put("/api/events/<path:event_id>")
def update_event(event_id):
    try:
        data = request.json or {}
        try:
            frequency = parse_frequency(data["frequency"]) if "frequency" in data else None
        except ValueError as error:
            return jsonify(error=str(error)), 400
        resource, cal, series_id = find_series(calendar(), event_id)
        if not resource:
            return jsonify(error="Event not found"), 404
        target = find_component(cal, event_id)
        scope = data.get("scope", "series")
        if "|" in event_id and scope == "occurrence":
            master = find_component(cal, series_id)
            # RFC 5545 3.8.4.4: DTSTART's value type must not change across an override.
            # Checked whether the override already exists or is being created.
            if master is not None and bool(data.get("allDay")) != is_all_day(master):
                return jsonify(error="An occurrence cannot change between all-day and timed"), 400
            if target is None:
                target = Event()
                target.add("UID", series_id)
                target.add("RECURRENCE-ID", parse_date(data["recurrenceId"]))
                target.add("DTSTAMP", datetime.now(timezone.utc))
                cal.add_component(target)
            update_values(target, data)
        else:
            target = find_component(cal, series_id)
            if target is None:
                return jsonify(error="Event not found"), 404
            update_values(target, data)
            if "frequency" in data or "until" in data:
                set_recurrence(target, frequency, data.get("until"), "until" in data)
        add_server_timezone(cal)
        resource.data = cal.to_ical()
        resource.save()
        return jsonify(event_json(target))
    except Exception as error:
        logger.exception("Could not update event")
        return jsonify(error=str(error)), 500


@app.delete("/api/events/<path:event_id>")
def delete_event(event_id):
    try:
        resource, cal, series_id = find_series(calendar(), event_id)
        if not resource:
            return jsonify(error="Event not found"), 404
        scope = request.args.get("scope", "series")
        if "|" in event_id and scope == "occurrence":
            target = find_component(cal, event_id)
            if target and target.get("RECURRENCE-ID"):
                cal.subcomponents.remove(target)
            else:
                master = find_component(cal, series_id)
                value = parse_date(event_id.split("|", 1)[1])
                master.add("EXDATE", value)
        else:
            resource.delete()
            return jsonify(status="success")
        resource.data = cal.to_ical()
        resource.save()
        return jsonify(status="success")
    except Exception as error:
        logger.exception("Could not delete event")
        return jsonify(error=str(error)), 500


if __name__ == "__main__":
    # Create config.yml in the mounted volume on first boot.
    try:
        CONFIG.ensure()
    except ConfigError as error:
        logger.warning("Could not create %s: %s", CONFIG.path, error)
    app.run(debug=DEBUG, host="0.0.0.0", port=5000)
