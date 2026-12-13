"""Talks to Google for "Continue with Google". Uses only Python's standard library.

1. We send the person to Google's login page (login_url).
2. Google sends them back to us with a one-time code in the address.
3. We swap that code for an access token, then ask Google who the person is (get_profile).
"""

import json
from http.client import HTTPException
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings

LOGIN_PAGE = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
PROFILE_URL = "https://openidconnect.googleapis.com/v1/userinfo"
TIMEOUT = 10  # seconds


class GoogleError(Exception):
    """Google could not be reached, or did not tell us who the person is."""


def is_configured():
    return bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET)


def login_url(redirect_uri, state):
    return LOGIN_PAGE + "?" + urlencode(
        {
            "client_id": settings.GOOGLE_CLIENT_ID,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "prompt": "select_account",  # always ask which Google account to use
        }
    )


def read_json(request):
    with urlopen(request, timeout=TIMEOUT) as response:
        return json.load(response)


def get_profile(code, redirect_uri):
    """Returns {"id", "email", "name"} for the person Google sent back with this code."""
    form = {
        "code": code,
        "client_id": settings.GOOGLE_CLIENT_ID,
        "client_secret": settings.GOOGLE_CLIENT_SECRET,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    }
    try:
        token = read_json(Request(TOKEN_URL, data=urlencode(form).encode()))["access_token"]
        answer = read_json(Request(PROFILE_URL, headers={"Authorization": f"Bearer {token}"}))
        google_id, email = answer["sub"], answer["email"].lower()
    except (OSError, HTTPException, ValueError, KeyError) as error:
        raise GoogleError("Google did not answer as expected.") from error
    if answer.get("email_verified") is not True:
        raise GoogleError("Google has not checked that this email belongs to the person.")
    return {"id": google_id, "email": email, "name": answer.get("given_name", "")}
