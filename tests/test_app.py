"""Exercise Streamlit reruns and separate browser sessions with synthetic data."""

from pathlib import Path
import time
import unittest
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest

from yahoo_oauth import Discovery, SafeError, Tokens


APP = str(Path(__file__).resolve().parents[1] / "app.py")
SECRETS = {
    "YAHOO_CLIENT_ID": "synthetic-client",
    "YAHOO_CLIENT_SECRET": "synthetic-secret",
    "APP_ACCESS_PASSWORD": "synthetic-password-" * 3,
    "YAHOO_ALLOWED_USER_GUID": "synthetic-guid",
}
TOKEN_RESPONSE = {
    "access_token": "synthetic-access", "token_type": "bearer", "expires_in": 3600,
    "refresh_token": "synthetic-refresh",
}
USER_RESPONSE = {"fantasy_content": {"users": {
    "0": {"user": [{"guid": "synthetic-guid"}]}, "count": 1,
}}}


def button(app, label):
    return next(item for item in app.button if item.label == label)


class AppSecurityTests(unittest.TestCase):
    def setUp(self):
        st.cache_resource.clear()
        no_network = patch("yahoo_oauth.requests.Session", side_effect=AssertionError("Unexpected HTTP"))
        no_network.start()
        self.addCleanup(no_network.stop)

    def app(self, secrets=True):
        app = AppTest.from_file(APP, default_timeout=20)
        if secrets:
            app.secrets.update(SECRETS)
        return app

    def unlocked(self, app=None):
        app = (self.app() if app is None else app).run()
        app.text_input(key="operator_password").input(SECRETS["APP_ACCESS_PASSWORD"])
        button(app, "Unlock").click().run()
        self.assertEqual(len(app.exception), 0)
        return app

    def pending(self):
        app = self.unlocked()
        button(app, "Connect to Yahoo").click().run()
        return app, app.session_state["yahoo_pending"]

    def callback(self, pending, **extras):
        app = self.app(secrets=False)
        app.query_params.update({"state": pending.state, "code": "synthetic-code", **extras})
        app.run()
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(dict(app.query_params), {})
        return app

    def assert_no_private_output(self, app):
        for collection in (app.markdown, app.error, app.success, app.info, app.caption):
            for item in collection:
                for private in ("synthetic-access", "synthetic-refresh", "synthetic-secret", "synthetic-guid", "synthetic-code"):
                    self.assertNotIn(private, item.value)
        self.assertEqual(len(app.exception), 0)

    def test_missing_settings_and_anonymous_sessions_cannot_connect(self):
        app = self.app(secrets=False).run()
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(len(app.error), 1)
        self.assertFalse(any(item.label == "Connect to Yahoo" for item in app.button))
        app = self.app().run()
        app.text_input(key="operator_password").input("wrong")
        button(app, "Unlock").click().run()
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(app.error[0].value, "Access denied.")
        self.assertFalse(any(item.label == "Connect to Yahoo" for item in app.button))

    def test_two_tab_callback_without_session_then_original_exchanges_once(self):
        app, pending = self.pending()
        callback = self.callback(pending)
        self.assertEqual(len(callback.button), 0)
        self.assertNotIn("yahoo_tokens", callback.session_state)
        self.assert_no_private_output(callback)
        with patch("yahoo_oauth._http_json", side_effect=[TOKEN_RESPONSE, USER_RESPONSE]) as http:
            button(app, "Complete connection").click().run()
            self.assertEqual(http.call_count, 2)
            app.run()
            self.assertEqual(http.call_count, 2)
        self.assertTrue(app.session_state["yahoo_verified"])
        self.assert_no_private_output(app)
        other = self.app().run()
        self.assertNotIn("yahoo_tokens", other.session_state)
        self.assertFalse(any(item.label == "Run read-only API test" for item in other.button))
        button(app, "Disconnect").click().run()
        self.assertNotIn("yahoo_tokens", app.session_state)
        self.assertNotIn("operator_authenticated", app.session_state)
        self.assertEqual(len(app.text_input), 1)
        self.assert_no_private_output(app)

    def test_replayed_callback_does_not_overwrite_first_code(self):
        app, pending = self.pending()
        self.callback(pending)
        replay = self.callback(pending)
        self.assertEqual(len(replay.error), 1)
        with patch("yahoo_oauth._http_json", side_effect=[TOKEN_RESPONSE, USER_RESPONSE]):
            button(app, "Complete connection").click().run()
        self.assertIn("yahoo_tokens", app.session_state)

    def test_denied_consent_is_sanitized_and_no_exchange_occurs(self):
        app, pending = self.pending()
        callback = self.app(secrets=False)
        callback.query_params.update({"state": pending.state, "error": "access_denied",
                                      "error_description": "synthetic-secret"})
        callback.run()
        with patch("yahoo_oauth._http_json") as http:
            button(app, "Complete connection").click().run()
            http.assert_not_called()
        self.assertNotIn("yahoo_tokens", app.session_state)
        self.assertEqual(len(app.error), 1)
        self.assert_no_private_output(app)
        self.assert_no_private_output(callback)

    def test_wrong_yahoo_account_never_gets_a_connected_session(self):
        app, pending = self.pending()
        self.callback(pending)
        wrong_user = {"fantasy_content": {"users": {
            "0": {"user": [{"guid": "another-private-guid"}]}, "count": 1,
        }}}
        with patch("yahoo_oauth._http_json", side_effect=[TOKEN_RESPONSE, wrong_user]):
            button(app, "Complete connection").click().run()
        self.assertNotIn("yahoo_tokens", app.session_state)
        self.assertNotIn("yahoo_verified", app.session_state)
        self.assertEqual(len(app.error), 1)
        self.assert_no_private_output(app)

    def test_pending_survives_reruns_but_new_session_cannot_complete(self):
        app, pending = self.pending()
        app.run()
        self.assertEqual(app.session_state["yahoo_pending"], pending)
        other = self.unlocked()
        self.assertNotIn("yahoo_pending", other.session_state)
        self.assertFalse(any(item.label == "Complete connection" for item in other.button))
        button(app, "Complete connection").click().run()
        self.assertNotIn("yahoo_tokens", app.session_state)
        self.assert_no_private_output(app)

    def test_exchange_failure_is_not_retried_on_rerun(self):
        app, pending = self.pending()
        self.callback(pending)
        with patch("yahoo_oauth._http_json", side_effect=SafeError("Yahoo request timed out.")) as http:
            button(app, "Complete connection").click().run()
            app.run()
            self.assertEqual(http.call_count, 1)
        self.assertNotIn("yahoo_pending", app.session_state)
        self.assertNotIn("yahoo_tokens", app.session_state)
        self.assert_no_private_output(app)

    def test_disconnect_cancels_pending_authorization(self):
        app, pending = self.pending()
        button(app, "Disconnect").click().run()
        callback = self.callback(pending)
        self.assertEqual(len(callback.error), 1)
        self.assert_no_private_output(callback)

    def test_expired_connection_is_removed_without_an_api_call(self):
        app = self.unlocked()
        app.session_state["yahoo_tokens"] = Tokens("synthetic-access", 0)
        app.session_state["yahoo_verified"] = True
        app.run()
        self.assertNotIn("yahoo_tokens", app.session_state)
        self.assertNotIn("yahoo_verified", app.session_state)
        self.assertFalse(any(item.label == "Run read-only API test" for item in app.button))
        self.assert_no_private_output(app)

    def test_api_test_failure_clears_connection_and_does_not_show_success(self):
        app, pending = self.pending()
        self.callback(pending)
        with patch("yahoo_oauth._http_json", side_effect=[TOKEN_RESPONSE, USER_RESPONSE]):
            button(app, "Complete connection").click().run()
        with patch("yahoo_oauth._http_json", side_effect=SafeError("Yahoo denied access. (HTTP 403)")) as http:
            button(app, "Run read-only API test").click().run()
            self.assertEqual(http.call_count, 1)
        self.assertNotIn("yahoo_tokens", app.session_state)
        self.assertEqual(len(app.success), 0)
        self.assertEqual(len(app.error), 1)
        self.assert_no_private_output(app)

    def setup_app(self):
        app = self.app()
        del app.secrets["YAHOO_ALLOWED_USER_GUID"]
        app.secrets["YAHOO_GUID_DISCOVERY_ENABLED"] = True
        app.secrets["OWNER_SETUP_PASSWORD"] = "owner-setup-only-" * 3
        return app

    def owner(self):
        app = self.unlocked(self.setup_app())
        app.text_input(key="owner_setup_password").input("owner-setup-only-" * 3)
        button(app, "Unlock owner setup").click().run()
        self.assertEqual(len(app.exception), 0)
        return app

    def discovery_pending(self):
        app = self.owner()
        button(app, "Discover Yahoo GUID").click().run()
        return app, app.session_state["yahoo_pending"]

    def test_missing_guid_does_not_enable_discovery_or_normal_access(self):
        app = self.app()
        del app.secrets["YAHOO_ALLOWED_USER_GUID"]
        app = self.unlocked(app)
        self.assertFalse(any(item.label in ("Connect to Yahoo", "Discover Yahoo GUID") for item in app.button))
        self.assert_no_private_output(app)

    def test_discovery_requires_owner_password_beyond_operator_access(self):
        app = self.unlocked(self.setup_app())
        app.text_input(key="owner_setup_password").input(SECRETS["APP_ACCESS_PASSWORD"])
        button(app, "Unlock owner setup").click().run()
        self.assertEqual(app.error[0].value, "Access denied.")
        self.assertNotIn("yahoo_setup_until", app.session_state)
        self.assertFalse(any(item.label == "Discover Yahoo GUID" for item in app.button))
        self.assert_no_private_output(app)

    def test_discovery_reveals_only_guid_to_owner_and_never_auto_approves(self):
        app, pending = self.discovery_pending()
        callback = self.callback(pending)
        self.assertEqual(len(callback.code), 0)
        with patch("yahoo_oauth._http_json", side_effect=[TOKEN_RESPONSE, USER_RESPONSE]) as http:
            button(app, "Complete connection").click().run()
            app.run()
            self.assertEqual(http.call_count, 2)
        self.assertEqual(app.code[0].value, "synthetic-guid")
        self.assertNotIn("yahoo_tokens", app.session_state)
        self.assertNotIn("yahoo_verified", app.session_state)
        self.assertNotIn("YAHOO_ALLOWED_USER_GUID", app.secrets)
        self.assertFalse(any(item.label in ("Connect to Yahoo", "Run read-only API test") for item in app.button))
        self.assert_no_private_output(app)
        self.assert_no_private_output(callback)
        other = self.unlocked(self.setup_app())
        self.assertEqual(len(other.code), 0)
        self.assertNotIn("yahoo_discovery", other.session_state)
        button(app, "Disconnect").click().run()
        self.assertEqual(len(app.code), 0)
        self.assertNotIn("yahoo_discovery", app.session_state)
        self.assertNotIn("yahoo_setup_until", app.session_state)

    def test_setup_expiry_cancels_pending_and_clears_discovery(self):
        app, pending = self.discovery_pending()
        app.session_state["yahoo_setup_until"] = 0
        app.session_state["yahoo_discovery"] = Discovery("synthetic-guid", 0)
        app.run()
        self.assertNotIn("yahoo_pending", app.session_state)
        self.assertNotIn("yahoo_discovery", app.session_state)
        self.assertEqual(len(app.code), 0)
        callback = self.callback(pending)
        self.assertEqual(len(callback.error), 1)

    def test_setup_expiry_during_network_io_never_reveals_guid(self):
        app, pending = self.discovery_pending()
        self.callback(pending)
        def http(method, *args, **kwargs):
            if method == "POST":
                return TOKEN_RESPONSE
            app.session_state["yahoo_setup_until"] = 0
            return USER_RESPONSE
        with patch("yahoo_oauth._http_json", side_effect=http):
            button(app, "Complete connection").click().run()
        self.assertEqual(len(app.code), 0)
        self.assertNotIn("yahoo_discovery", app.session_state)
        self.assertNotIn("yahoo_tokens", app.session_state)
        self.assert_no_private_output(app)

    def test_disabling_discovery_cancels_pending_and_clears_result(self):
        app, pending = self.discovery_pending()
        app.secrets["YAHOO_GUID_DISCOVERY_ENABLED"] = False
        app.session_state["yahoo_discovery"] = Discovery("synthetic-guid", time.monotonic() + 300)
        app.run()
        self.assertNotIn("yahoo_pending", app.session_state)
        self.assertNotIn("yahoo_discovery", app.session_state)
        self.assertEqual(len(app.code), 0)
        self.assert_no_private_output(app)

    def test_manual_guid_configuration_disables_discovery_and_requires_fresh_oauth(self):
        app, pending = self.discovery_pending()
        app.secrets["YAHOO_ALLOWED_USER_GUID"] = SECRETS["YAHOO_ALLOWED_USER_GUID"]
        app.run()
        self.assertNotIn("yahoo_tokens", app.session_state)
        self.assertNotIn("yahoo_pending", app.session_state)
        self.assertFalse(any(item.label == "Discover Yahoo GUID" for item in app.button))
        self.assertTrue(any(item.label == "Connect to Yahoo" for item in app.button))
        callback = self.callback(pending)
        self.assertEqual(len(callback.error), 1)


if __name__ == "__main__":
    unittest.main()
