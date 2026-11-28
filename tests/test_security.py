"""Synthetic fixtures only. No Yahoo network calls or real credentials."""

from concurrent.futures import ThreadPoolExecutor
import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import requests

from yahoo_oauth import (
    REDIRECT_URI, TOKEN_URL, USER_URL, Pending, SafeError, Settings, Tokens,
    Discovery, TransactionStore, authorization_url, disconnect, exchange_code, fetch_user_guid,
    password_matches, test_authorized_user as verify_user,
)


SETTINGS = Settings("synthetic-client", "synthetic-secret", "p" * 40, "synthetic-guid")
TOKEN_RESPONSE = {
    "access_token": "synthetic-access", "token_type": "bearer", "expires_in": 3600,
    "refresh_token": "synthetic-refresh",
}
USER_RESPONSE = {"fantasy_content": {"users": {
    "0": {"user": [{"guid": SETTINGS.allowed_guid}]}, "count": 1,
}}}


class TransactionTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.store = TransactionStore(clock=lambda: self.now, capacity=2)
        self.pending = self.store.begin()

    def callback(self, **overrides):
        params = {"state": [self.pending.state], "code": ["synthetic-code"]}
        params.update(overrides)
        return params

    def test_state_is_random_and_independent_of_claim(self):
        other = self.store.begin()
        self.assertGreaterEqual(len(self.pending.state), 43)
        self.assertNotEqual(self.pending.state, self.pending.claim_secret)
        self.assertNotEqual(self.pending.state, other.state)

    def test_callback_then_claim_is_single_use(self):
        self.assertIsNone(self.store.claim(self.pending))
        self.store.receive(self.callback())
        with self.assertRaises(SafeError):
            self.store.receive(self.callback())
        self.assertEqual(self.store.claim(self.pending), "synthetic-code")
        with self.assertRaises(SafeError):
            self.store.claim(self.pending)
        with self.assertRaises(SafeError):
            self.store.receive(self.callback())

    def test_missing_unknown_and_mismatched_state_rejected(self):
        for state in ([], [""], ["attacker-state"]):
            with self.subTest(state=state), self.assertRaises(SafeError):
                self.store.receive(self.callback(state=state))

    def test_expiration_at_boundary_before_callback(self):
        self.now = 300
        with self.assertRaises(SafeError):
            self.store.receive(self.callback())

    def test_expiration_after_callback_before_claim(self):
        self.store.receive(self.callback())
        self.now = 300
        with self.assertRaises(SafeError):
            self.store.claim(self.pending)

    def test_duplicate_parameters_rejected_without_consuming_state(self):
        for name in ("state", "code", "error", "error_description", "error_uri"):
            with self.subTest(name=name), self.assertRaises(SafeError):
                self.store.receive(self.callback(**{name: ["one", "two"]}))
        self.store.receive(self.callback())
        self.assertEqual(self.store.claim(self.pending), "synthetic-code")

    def test_missing_code_or_code_and_error_rejected(self):
        for params in (self.callback(code=[""]), self.callback(error=["access_denied"])):
            with self.assertRaises(SafeError):
                self.store.receive(params)

    def test_other_session_cannot_claim_or_cancel(self):
        self.store.receive(self.callback())
        forged = Pending(self.pending.state, "wrong-claim-secret")
        self.store.cancel(forged)
        with self.assertRaises(SafeError):
            self.store.claim(forged)
        self.assertEqual(self.store.claim(self.pending), "synthetic-code")

    def test_claim_secret_cannot_be_replaced_with_public_state(self):
        self.store.receive(self.callback())
        with self.assertRaises(SafeError):
            self.store.claim(Pending(self.pending.state, self.pending.state))

    def test_denial_is_sanitized_and_consumed(self):
        self.store.receive({"state": [self.pending.state], "error": ["secret-error"],
                            "error_description": ["private provider details"]})
        with self.assertRaises(SafeError) as caught:
            self.store.claim(self.pending)
        self.assertNotIn("secret-error", str(caught.exception))
        self.assertNotIn("private provider details", str(caught.exception))
        with self.assertRaises(SafeError):
            self.store.claim(self.pending)

    def test_cancellation_and_restart_fail_closed(self):
        self.store.cancel(self.pending)
        with self.assertRaises(SafeError):
            self.store.receive(self.callback())
        with self.assertRaises(SafeError):
            TransactionStore().receive(self.callback())

    def test_capacity_is_bounded_and_expired_entries_reclaimed(self):
        self.store.begin()
        with self.assertRaises(SafeError):
            self.store.begin()
        self.now = 300
        self.assertIsInstance(self.store.begin(), Pending)

    def test_concurrent_callback_and_claim_have_one_winner(self):
        def receive(_):
            try:
                self.store.receive(self.callback())
                return True
            except SafeError:
                return False

        def claim(_):
            try:
                return self.store.claim(self.pending)
            except SafeError:
                return None

        with ThreadPoolExecutor(max_workers=8) as executor:
            self.assertEqual(sum(executor.map(receive, range(16))), 1)
            self.assertEqual(list(executor.map(claim, range(16))).count("synthetic-code"), 1)


class HttpTests(unittest.TestCase):
    def setUp(self):
        patcher = patch("yahoo_oauth.requests.Session")
        self.addCleanup(patcher.stop)
        self.factory = patcher.start()
        self.session = self.factory.return_value.__enter__.return_value
        self.response = self.session.request.return_value.__enter__.return_value
        self.response.status_code = 200
        self.response.json.return_value = TOKEN_RESPONSE.copy()
        self.response.text = "private body synthetic-access synthetic-secret"
        self.tokens = Tokens("synthetic-access", time.monotonic() + 3600)

    def test_exchange_is_server_side_fixed_redirect_no_redirects_or_retries(self):
        token = exchange_code(SETTINGS, "synthetic-code")
        self.assertEqual(token.access_token, TOKEN_RESPONSE["access_token"])
        self.assertFalse(hasattr(token, "refresh_token"))
        args, kwargs = self.session.request.call_args
        self.assertEqual(args, ("POST", TOKEN_URL))
        self.assertEqual(kwargs["auth"], (SETTINGS.client_id, SETTINGS.client_secret))
        self.assertEqual(kwargs["data"], {"grant_type": "authorization_code",
                                         "code": "synthetic-code", "redirect_uri": REDIRECT_URI})
        self.assertFalse(kwargs["allow_redirects"])
        self.assertEqual(kwargs["timeout"], (5, 20))
        self.assertFalse(kwargs.get("verify") is False)
        self.assertFalse(self.session.trust_env)
        self.assertEqual(self.session.request.call_count, 1)
        self.assertGreater(token.expires_at, time.monotonic() + 3500)

    def test_invalid_token_shapes_are_rejected(self):
        for change in ({"access_token": ""}, {"access_token": "a\r\nb"},
                       {"expires_in": "3600"}, {"expires_in": True},
                       {"expires_in": float("nan")}, {"expires_in": 0},
                       {"token_type": "other"}):
            with self.subTest(change=change), self.assertRaises(SafeError):
                self.response.json.return_value = TOKEN_RESPONSE | change
                exchange_code(SETTINGS, "synthetic-code")

    def test_fixed_user_get_verifies_guid_and_returns_no_payload(self):
        self.response.json.return_value = USER_RESPONSE
        self.assertIsNone(verify_user(self.tokens, SETTINGS.allowed_guid))
        args, kwargs = self.session.request.call_args
        self.assertEqual(args, ("GET", USER_URL))
        self.assertEqual(kwargs["params"], {"format": "json"})
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer synthetic-access")
        self.assertNotIn("auth", kwargs)

    def test_wrong_account_rejected_without_disclosing_identifiers(self):
        self.response.json.return_value = USER_RESPONSE
        with self.assertRaises(SafeError) as caught:
            verify_user(self.tokens, "another-private-guid")
        self.assertNotIn(SETTINGS.allowed_guid, str(caught.exception))
        self.assertNotIn("another-private-guid", str(caught.exception))

    def test_malformed_user_response_fails_closed(self):
        for body in ({}, {"fantasy_content": []}, {"fantasy_content": {"users": {}}}):
            self.response.json.return_value = body
            with self.assertRaises(SafeError):
                verify_user(self.tokens, SETTINGS.allowed_guid)

    def test_bare_user_object_response(self):
        self.response.json.return_value = {"fantasy_content": {"users": {
            "0": {"user": {"guid": SETTINGS.allowed_guid}}, "count": 1,
        }}}
        self.assertEqual(fetch_user_guid(self.tokens), SETTINGS.allowed_guid)
        self.assertIsNone(verify_user(self.tokens, SETTINGS.allowed_guid))

    def test_ambiguous_nested_or_invalid_guids_are_rejected(self):
        for user in ({"guid": ""}, {"guid": "<script>private</script>"},
                     {"guid": 123}, [{"guid": "one"}, {"guid": "two"}],
                     [{"games": {"guid": "nested-other-account"}}], ["invalid"], None):
            self.response.json.return_value = {"fantasy_content": {"users": {
                "0": {"user": user}, "count": 1,
            }}}
            with self.subTest(user=user), self.assertRaises(SafeError):
                fetch_user_guid(self.tokens)

    def test_multiple_users_and_false_counts_fail_closed(self):
        for users in ({"0": {"user": {"guid": "one"}}, "count": True},
                      {"0": {"user": {"guid": "one"}}, "count": "1"},
                      {"0": {"user": {"guid": "one"}}, "1": {}, "count": 1}):
            self.response.json.return_value = {"fantasy_content": {"users": users}}
            with self.assertRaises(SafeError):
                fetch_user_guid(self.tokens)

    def test_missing_allowlist_never_calls_yahoo_or_auto_enrolls(self):
        with self.assertRaises(SafeError):
            verify_user(self.tokens, None)
        self.session.request.assert_not_called()

    def test_expired_token_makes_no_http_request(self):
        with self.assertRaises(SafeError):
            verify_user(Tokens("synthetic-access", 0), SETTINGS.allowed_guid)
        self.session.request.assert_not_called()

    def test_http_errors_are_sanitized_and_never_retried(self):
        for status in (302, 400, 401, 403, 429, 500, 503):
            self.session.request.reset_mock()
            self.response.status_code = status
            with self.subTest(status=status), self.assertRaises(SafeError) as caught:
                exchange_code(SETTINGS, "synthetic-code")
            message = str(caught.exception)
            self.assertIn(f"HTTP {status}", message)
            for private in ("private body", "synthetic-access", "synthetic-secret"):
                self.assertNotIn(private, message)
            self.assertEqual(self.session.request.call_count, 1)

    def test_missing_fantasy_approval_has_actionable_safe_error(self):
        self.response.status_code = 401
        self.response.text = 'oauth_problem="additional_authorization_required" private body'
        with self.assertRaisesRegex(SafeError, "approval or permissions"):
            verify_user(self.tokens, SETTINGS.allowed_guid)

    def test_http_403_identifies_token_exchange_without_exposing_secrets(self):
        self.response.status_code = 403
        with self.assertRaises(SafeError) as caught:
            exchange_code(SETTINGS, "synthetic-code")
        message = str(caught.exception)
        self.assertTrue(message.startswith("Yahoo token exchange:"))
        self.assertIn("HTTP 403", message)
        self.assertNotIn("GET /users", message)
        for private in ("synthetic-code", "synthetic-secret", "synthetic-access", "private body"):
            self.assertNotIn(private, message)
        self.assertEqual(self.session.request.call_count, 1)

    def test_http_403_identifies_fantasy_get_without_exposing_secrets(self):
        self.response.status_code = 403
        with self.assertRaises(SafeError) as caught:
            verify_user(self.tokens, SETTINGS.allowed_guid)
        message = str(caught.exception)
        self.assertTrue(message.startswith("Yahoo Fantasy API GET /users;use_login=1:"))
        self.assertIn("HTTP 403", message)
        self.assertNotIn("token exchange", message)
        for private in ("synthetic-guid", "synthetic-access", "synthetic-secret", "private body"):
            self.assertNotIn(private, message)
        self.assertEqual(self.session.request.call_count, 1)

    def test_transport_and_json_errors_never_include_exception_details(self):
        for exception in (requests.Timeout("synthetic-secret"),
                          requests.ConnectionError("synthetic-access")):
            self.session.request.side_effect = exception
            with self.assertRaises(SafeError) as caught:
                exchange_code(SETTINGS, "synthetic-code")
            self.assertNotIn("synthetic-", str(caught.exception))
        self.session.request.side_effect = None
        self.response.json.side_effect = ValueError("private body")
        with self.assertRaises(SafeError) as caught:
            exchange_code(SETTINGS, "synthetic-code")
        self.assertNotIn("private body", str(caught.exception))


class AccessTests(unittest.TestCase):
    def setup_values(self, **extras):
        return {"YAHOO_CLIENT_ID": "synthetic-id", "YAHOO_CLIENT_SECRET": "synthetic-secret",
                "APP_ACCESS_PASSWORD": "p" * 40, **extras}

    def test_no_guid_keeps_access_blocked_and_discovery_defaults_off(self):
        settings = Settings.from_secrets(self.setup_values())
        self.assertIsNone(settings.allowed_guid)
        self.assertFalse(settings.discovery_enabled)

    def test_discovery_requires_explicit_boolean_and_separate_strong_owner_secret(self):
        for extras in ({"YAHOO_GUID_DISCOVERY_ENABLED": "true"},
                       {"YAHOO_GUID_DISCOVERY_ENABLED": True},
                       {"YAHOO_GUID_DISCOVERY_ENABLED": True, "OWNER_SETUP_PASSWORD": "short"},
                       {"YAHOO_GUID_DISCOVERY_ENABLED": True, "OWNER_SETUP_PASSWORD": "p" * 40}):
            with self.subTest(extras=extras), self.assertRaises(SafeError):
                Settings.from_secrets(self.setup_values(**extras))
        settings = Settings.from_secrets(self.setup_values(
            YAHOO_GUID_DISCOVERY_ENABLED=True, OWNER_SETUP_PASSWORD="o" * 40,
        ))
        self.assertTrue(settings.discovery_enabled)
        self.assertIsNone(settings.allowed_guid)

    def test_configured_allowlist_disables_discovery(self):
        settings = Settings.from_secrets(self.setup_values(
            YAHOO_ALLOWED_USER_GUID="synthetic-guid", YAHOO_GUID_DISCOVERY_ENABLED=True,
        ))
        self.assertFalse(settings.discovery_enabled)

    def test_missing_configuration_and_weak_password_fail_closed(self):
        for values in ({}, {"YAHOO_CLIENT_ID": "id", "YAHOO_CLIENT_SECRET": "secret",
                            "APP_ACCESS_PASSWORD": "weak", "YAHOO_ALLOWED_USER_GUID": "guid"}):
            with self.assertRaises(SafeError):
                Settings.from_secrets(values)

    def test_password_unicode_and_wrong_password(self):
        self.assertTrue(password_matches("secure🔒", "secure🔒"))
        self.assertFalse(password_matches("wrong", "secure🔒"))

    def test_authorization_url_contains_no_secrets(self):
        pending = TransactionStore().begin()
        url = authorization_url(SETTINGS, pending)
        params = parse_qs(urlsplit(url).query)
        self.assertEqual(params, {"client_id": [SETTINGS.client_id], "state": [pending.state],
                                  "redirect_uri": [REDIRECT_URI], "response_type": ["code"]})
        for private in (SETTINGS.client_secret, SETTINGS.app_password, pending.claim_secret):
            self.assertNotIn(private, url)

    def test_sensitive_objects_have_no_sensitive_repr(self):
        pending = TransactionStore().begin()
        token = Tokens("synthetic-access", 0)
        for value, private in ((Discovery("synthetic-guid", 0), "synthetic-guid"),
                               (SETTINGS, SETTINGS.client_secret),
                               (pending, pending.claim_secret), (token, token.access_token)):
            self.assertNotIn(private, repr(value))

    def test_disconnect_clears_auth_and_cancels_pending_callback(self):
        store = TransactionStore()
        pending = store.begin()
        state = {"yahoo_pending": pending, "yahoo_tokens": Tokens("synthetic-access", 0),
                 "yahoo_verified": True, "operator_authenticated": True,
                 "operator_password": "synthetic-password", "unrelated": "keep",
                 "yahoo_pending_mode": "discover", "yahoo_setup_until": 300,
                 "yahoo_discovery": Discovery("synthetic-guid", 300),
                 "owner_setup_password": "synthetic-owner-password"}
        disconnect(state, store)
        self.assertEqual(state, {"unrelated": "keep"})
        with self.assertRaises(SafeError):
            store.receive({"state": [pending.state], "code": ["synthetic-code"]})


if __name__ == "__main__":
    unittest.main()
