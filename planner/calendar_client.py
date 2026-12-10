"""Google Calendar: OAuth login and turning an action into a calendar event.

Events go into a separate "Study Planner" calendar, so the main calendar stays
clean. Run `python -m planner.calendar_client` to log in and check the
connection; it finds (or creates) that calendar without adding any events.
"""

import datetime
from pathlib import Path
from typing import NamedTuple

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow, WSGITimeoutError
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from oauthlib.oauth2 import AccessDeniedError

from planner.formatting import format_minutes

SCOPES = [
    # Create the app's own calendars, and manage events only in those. The app
    # cannot read or change events in any other calendar, including the main one.
    "https://www.googleapis.com/auth/calendar.app.created",
    # See the names of the user's calendars (not their events), so the app can
    # find its "Study Planner" calendar again on later runs.
    "https://www.googleapis.com/auth/calendar.calendarlist.readonly",
]
TIME_ZONE = "America/Vancouver"
CREDENTIALS_FILE = Path("credentials.json")  # OAuth client from Google Cloud
TOKEN_FILE = Path("token.json")  # saved login, so the browser opens only once
# Give up on the browser login after this long, instead of waiting forever if
# the login tab is closed.
LOGIN_TIMEOUT_SECONDS = 300

CALENDAR_NAME = "Study Planner"
STUDY_START = datetime.time(10, 0)  # timed study sessions start at 10:00


class EventType(NamedTuple):
    """What an action looks like in the calendar."""

    title: str
    hours: int | None  # None means an all-day event


EVENT_TYPES = {
    "Intense": EventType("Intense study block", 5),
    "Light": EventType("Light review session", 1),
    "Rest": EventType("Rest day", None),
}


def get_credentials():
    """Return valid credentials, logging in through the browser if needed."""
    creds = None
    if TOKEN_FILE.exists():
        # Load without passing SCOPES: passing them would replace the scopes
        # saved with this login, and hide a missing permission.
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE))
        if not creds.has_scopes(SCOPES):
            creds = None  # permissions changed, so the user must log in again
    if creds and creds.valid:
        return creds

    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except RefreshError:
            # In Google's "Testing" mode a saved login stops working after
            # 7 days, and the user can also revoke it. Log in again instead.
            creds = None
    if not creds or not creds.valid:
        flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_FILE), SCOPES)
        try:
            # port=0 picks any free local port for Google to redirect back to.
            creds = flow.run_local_server(port=0, timeout_seconds=LOGIN_TIMEOUT_SECONDS)
        except AccessDeniedError:
            raise PermissionError("The Google login was cancelled.") from None
        except WSGITimeoutError:
            raise TimeoutError(
                "The Google login was not finished within "
                f"{LOGIN_TIMEOUT_SECONDS // 60} minutes."
            ) from None
    TOKEN_FILE.write_text(creds.to_json())
    return creds


def get_service():
    """Build a Google Calendar API client using the saved login."""
    return build("calendar", "v3", credentials=get_credentials())


def find_or_create_calendar(service):
    """Return the ID of the "Study Planner" calendar, creating it if needed."""
    page_token = None
    while True:
        # Google returns the calendar list in pages; follow them all. Include
        # hidden calendars, or hiding Study Planner would create a duplicate.
        request = service.calendarList().list(pageToken=page_token, showHidden=True)
        page = request.execute()
        for calendar in page.get("items", []):
            if calendar.get("summary") == CALENDAR_NAME:
                return calendar["id"]
        page_token = page.get("nextPageToken")
        if not page_token:
            break

    body = {"summary": CALENDAR_NAME, "timeZone": TIME_ZONE}
    return service.calendars().insert(body=body).execute()["id"]


def build_event(action, date, course=None, topic_times=None):
    """Return the Google Calendar event body for `action` on `date`.

    Intense and Light are timed sessions starting at STUDY_START in Vancouver
    time. The times are sent without a UTC offset, together with the time zone
    name, so Google applies Vancouver's current offset itself. Rest is an
    all-day event; Google treats its end date as exclusive, so a one-day event
    ends on the next day.

    With a `course`, the title names it ("COSC 329: Intense study block").
    `topic_times` (TopicTimes from the study plan) are listed in the
    description; topics with no time today are left out.
    """
    if action not in EVENT_TYPES:
        raise ValueError(f"Action must be one of {list(EVENT_TYPES)}, got {action!r}.")
    # A datetime is also a date in Python, but its time part would end up in an
    # all-day event, so insist on a plain date.
    if isinstance(date, datetime.datetime) or not isinstance(date, datetime.date):
        raise TypeError(f"date must be a datetime.date, got {date!r}.")
    if course is not None:
        if not isinstance(course, str):
            raise TypeError(f"course must be a string, got {course!r}.")
        if not course.strip():
            raise ValueError("course must not be empty.")

    event_type = EVENT_TYPES[action]
    summary = event_type.title
    if course is not None:
        summary = f"{course.strip()}: {summary}"
    event = {
        "summary": summary,
        "description": _describe_focus(topic_times),
    }
    if event_type.hours is None:
        next_day = date + datetime.timedelta(days=1)
        event["start"] = {"date": date.isoformat()}
        event["end"] = {"date": next_day.isoformat()}
    else:
        start = datetime.datetime.combine(date, STUDY_START)
        end = start + datetime.timedelta(hours=event_type.hours)
        event["start"] = {"dateTime": start.isoformat(), "timeZone": TIME_ZONE}
        event["end"] = {"dateTime": end.isoformat(), "timeZone": TIME_ZONE}
    return event


def _describe_focus(topic_times):
    """The event description: where it came from, then the time per topic."""
    description = "Recommended by the Bayesian study planner."
    focus = [topic for topic in topic_times or () if topic.minutes > 0]
    if not focus:
        return description
    lines = [f"- {topic.name}: {format_minutes(topic.minutes)}" for topic in focus]
    return description + "\n\nFocus for today:\n" + "\n".join(lines)


def create_event_for_action(action, date, service=None, course=None, topic_times=None):
    """Add the event for `action` on `date` to the Study Planner calendar.

    Returns the created event, which includes its "htmlLink". `service` can be
    passed in (the tests pass a fake one); otherwise the saved login is used.
    `course` and `topic_times` are passed on to build_event.
    """
    # Check the input before any network call.
    event = build_event(action, date, course, topic_times)
    if service is None:
        service = get_service()
    calendar_id = find_or_create_calendar(service)
    try:
        return service.events().insert(calendarId=calendar_id, body=event).execute()
    except HttpError as error:
        # The app may only write to calendars it created itself. A "Study
        # Planner" calendar made by hand (or by another app) is refused.
        if error.status_code == 403:
            raise PermissionError(
                f"Cannot add events to the existing {CALENDAR_NAME!r} calendar "
                "because this app did not create it. Rename or delete that "
                "calendar in Google Calendar and run the planner again."
            ) from error
        raise


def add_plan_to_calendar(plan, service=None):
    """Add today's event for a StudyPlan (see planner.study_plan)."""
    return create_event_for_action(
        plan.action,
        plan.today,
        service,
        course=plan.course,
        topic_times=plan.topic_times,
    )


def describe_calendar_error(error):
    """The message to show the user when adding the event failed.

    Many different things can fail (no internet, a cancelled or unfinished
    login, an error from Google). They all mean the same to the user: the
    event was not added. Only a missing credentials.json gets its own advice,
    because the user can fix it by following the README.
    """
    if isinstance(error, FileNotFoundError):
        return (
            "Could not add the event: credentials.json was not found in the "
            "folder you ran the planner from. See "
            '"Set up Google Calendar access" in the README.'
        )
    return f"Could not add the event ({type(error).__name__}): {error}"


def delete_event(service, calendar_id, event_id):
    """Delete one event, for example to clean up after a manual test."""
    service.events().delete(calendarId=calendar_id, eventId=event_id).execute()


def main():
    """Log in and make sure the Study Planner calendar exists."""
    calendar_id = find_or_create_calendar(get_service())
    print(f"Connected. The {CALENDAR_NAME!r} calendar has ID {calendar_id}")


if __name__ == "__main__":
    main()
