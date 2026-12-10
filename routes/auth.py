# sign in and sign out. sign-in is a pop-up (it lives in global.html)
# users sign in through Firebase, with Google or with an email and password.
# Firebase keeps the passwords (TopDeck never sees or stores them), and Google handles
# 2-step verification (MFA) for Google accounts. TopDeck checks Firebase's answer and signs them in.

from flask import Blueprint, request, session, redirect, url_for, jsonify
from google.oauth2 import id_token as google_id_token
from google.auth.transport import requests as google_requests

import config
import db
from helpers import posthog, user_id, safe_next

auth = Blueprint('auth', __name__)

# the Firebase project, from config.py
FIREBASE_PROJECT_ID = getattr(config, 'FIREBASE_PROJECT_ID', '')


@auth.app_context_processor
def firebase_settings():
    """Firebase's web settings, so the sign-in pop-up in global.html can talk to Google."""
    return {'firebase_config': {
        'apiKey': getattr(config, 'FIREBASE_API_KEY', ''),
        'authDomain': getattr(config, 'FIREBASE_AUTH_DOMAIN', ''),
        'projectId': FIREBASE_PROJECT_ID,
        'appId': getattr(config, 'FIREBASE_APP_ID', ''),
    }}


@auth.route('/signin')
def signin():
    # go back to the page they were on, with ?signin=1 so the pop-up opens by itself
    back_to = safe_next(request.args.get('next'))
    if '?' in back_to:
        return redirect(back_to + '&signin=1')
    return redirect(back_to + '?signin=1')


@auth.route('/signin/token', methods=['POST'])
def signin_token():
    """The pop-up sends Firebase's sign-in token here (Google or email/password).
    We check it's real, then sign them in."""
    data = request.get_json(silent=True) or {}
    token = data.get('token', '')
    back_to = safe_next(data.get('next'))

    # check the token really came from Google for our Firebase project (not faked)
    try:
        claims = google_id_token.verify_firebase_token(
            token, google_requests.Request(), audience=FIREBASE_PROJECT_ID,
            clock_skew_in_seconds=10)  # allow a few seconds if the computer's clock is slightly off
    except Exception as error:  # fake, expired, or Google couldn't be reached
        print('Google sign-in failed:', error)
        return jsonify({'error': 'Sign-in failed. Please try again.'}), 401
    if claims.get('iss') != 'https://securetoken.google.com/' + FIREBASE_PROJECT_ID:
        return jsonify({'error': 'Sign-in failed. Please try again.'}), 401
    # how they signed in: 'google.com' or 'password' (email and password)
    method = (claims.get('firebase') or {}).get('sign_in_provider', '')
    if not claims.get('email'):
        return jsonify({'error': 'Sign-in failed. Please try again.'}), 401
    if method == 'google.com' and not claims.get('email_verified'):
        return jsonify({'error': 'Your Google account needs a verified email.'}), 401

    email = claims['email'].lower()
    name = claims.get('name') or email.split('@')[0]
    first_name = name.split()[0]
    old_id = user_id()  # the random ID PostHog used before they signed in

    # their email is their TopDeck username: one Google account = one TopDeck account
    session['username'] = email
    session['email'] = email
    session['display_name'] = first_name
    db.get_or_create_user(email, email)

    # connect their earlier anonymous clicks to their account, and save name & email
    posthog.alias(previous_id=old_id, distinct_id=email)
    posthog.set(distinct_id=email, properties={'name': name, 'email': email})
    posthog.capture('signed_in', distinct_id=email,
                    properties={'method': 'google' if method == 'google.com' else 'email'})

    return jsonify({'next': back_to})


@auth.route('/signout')
def signout():
    session.pop('username', None)
    session.pop('email', None)
    session.pop('display_name', None)
    return redirect(url_for('pages.home'))