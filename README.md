# Manatzaraioi Analytics

Private Yahoo Fantasy connection test built with Python 3.11+ and Streamlit.
The repository is public; secrets and Yahoo data must never be committed.

## Cloud setup

1. In Streamlit Community Cloud, set Sharing to **Only specific people can view
   this app**, initially inviting only the operator. Repository visibility and
   app visibility are separate. Limit repository collaborators too: someone who
   can change deployed code can potentially access runtime secrets.
2. Keep the Yahoo app configured as a Confidential Client with Fantasy Sports
   Read permission. Its registered redirect URI must be exactly
   `https://manatzaraioi-analytics.streamlit.app/`, including the trailing slash.
3. Configure these values in **Community Cloud Settings → Secrets**:

   | Secret | Purpose |
   | --- | --- |
   | `YAHOO_CLIENT_ID` | Existing Yahoo Client ID |
   | `YAHOO_CLIENT_SECRET` | Existing Yahoo Client Secret |
   | `APP_ACCESS_PASSWORD` | Unique, randomly generated operator password, at least 32 characters |
   | `YAHOO_ALLOWED_USER_GUID` | Exact Fantasy user GUID of the single permitted Yahoo account; omit during owner discovery |
   | `YAHOO_GUID_DISCOVERY_ENABLED` | Optional TOML boolean; defaults to `false` |
   | `OWNER_SETUP_PASSWORD` | Discovery only: separate random owner password, at least 32 characters; different from operator password |

   Generate passwords using a password manager. Follow owner discovery below
   if you do not know your GUID. A Yahoo GUID is not an email address or a league
   key. Missing base settings block access; a missing GUID blocks normal access.
   No real values belong in this README.
4. Confirm Yahoo has approved Fantasy API access for this Client ID. A client
   secret, successful consent, or a valid access token alone does not establish
   API entitlement. See the [Yahoo access application](https://sports.yahoo.com/developer/access/).

## Owner-only GUID discovery

1. Restrict Cloud sharing to the owner during setup. Configure the three base
   secrets (`YAHOO_CLIENT_ID`, `YAHOO_CLIENT_SECRET`, `APP_ACCESS_PASSWORD`).
   Leave `YAHOO_ALLOWED_USER_GUID` absent, rather than setting it to an empty string.
2. In Cloud Secrets, explicitly set `YAHOO_GUID_DISCOVERY_ENABLED = true` and
   configure `OWNER_SETUP_PASSWORD`. Keep that separate password with the owner;
   knowing the operator password alone does not unlock discovery.
3. Unlock the operator gate, then **Unlock owner setup** with the owner password.
   Within five minutes, choose **Discover Yahoo GUID**, authorize your intended
   Yahoo account in the second tab, and select **Complete connection** in the
   original tab. Both modes use the same CSRF and code-claim protections.
4. The original owner session displays only the validated GUID. No token is
   retained and the account is **not authorized**. Verify that you signed in to
   the intended Yahoo account before copying the GUID. No league data is fetched.
5. Manually save the exact GUID as `YAHOO_ALLOWED_USER_GUID` in Cloud Secrets.
   Set `YAHOO_GUID_DISCOVERY_ENABLED = false` and remove `OWNER_SETUP_PASSWORD`.
   Reconnect with a new OAuth flow for normal account verification. The app
   never writes the allowlist or enrolls the first account automatically.

Discovery is disabled by default and whenever a GUID is already configured.
Only the owner session with the private code-claim secret can see its result;
the callback tab, other sessions, and ordinary operators cannot. Owner setup
and its result expire after five minutes, checked on every rerun and again after
the HTTP requests. Disconnect and configuration changes clear discovery state.
An already rendered browser page cannot be erased remotely when idle; close the
setup tab after copying, and do not share screenshots or browser captures.

## Connect and test

1. Unlock the app with the operator password, then select **Connect to Yahoo**.
2. Keep this original tab open. Select **Authorize with Yahoo in a new tab** and
   complete Yahoo consent there.
3. Yahoo returns the second tab to the registered app URL. It only records the
   callback; it cannot obtain tokens or access private results. Close that tab.
4. Within five minutes, select **Complete connection** in the original tab.
   The server exchanges the code and performs one authenticated, read-only GET:
   `https://fantasysports.yahooapis.com/fantasy/v2/users;use_login=1?format=json`.
   Only the configured account GUID is accepted. The UI shows sanitized status,
   never the account identifier or response payload in normal mode. Only owner
   discovery intentionally reveals the GUID. No league data is fetched.
5. **Run read-only API test** repeats that fixed GET on demand. **Disconnect**
   clears the local connection, cancels pending authorization, and locks the app.

The Yahoo Client ID and random OAuth state necessarily appear in the Yahoo
authorization URL; the Client ID is a public protocol identifier. The Client
Secret, private claim secret, access token, and API response never appear there.
Do not share authorization/callback URLs, browser captures, or Cloud logs.

## Security and lifecycle

- OAuth state uses 256 bits of randomness. A bounded, locked, process-local
  transaction store hashes state and an independent claim secret. The latter
  stays exclusively in the original Streamlit session. Callback and code claim
  are single-use; duplicates, expiry, replay, ambiguous query parameters, and
  claims from other sessions are rejected. Codes are consumed before exchange.
- The callback URL is cleared before showing status. It necessarily reaches the
  browser and hosting infrastructure first; URL clearing cannot erase upstream
  access logs or guarantee removal from browser history. Never enable HTTP debug
  logging or log query strings, headers, secrets, codes, tokens, or API bodies.
- Only pending authorization codes are shared transiently, for at most a
  five-minute validity window; expired entries are pruned on store operations.
  Access tokens remain exclusively in session memory after account verification;
  discovery discards its access token immediately after the user request.
  Returned refresh tokens are discarded; there is no refresh or persistent token
  storage. Tokens expire with a 30-second safety margin.
- Streamlit reruns retain the connection. Reloading or closing the original tab,
  session loss, server restarts, and process changes require a fresh connection.
  Disconnected sessions may remain in Streamlit's memory until its cleanup;
  this is not a secure memory-erasure guarantee. Disconnect does not revoke
  Yahoo consent: revoke it separately in Yahoo account settings if needed.
- The two-tab rendezvous requires both tabs to reach the same Streamlit process.
  A restart, lost session, or an instance mismatch fails closed. No cookies,
  query-string tokens, disk tokens, or shared token caches are used.
- HTTPS certificate validation stays enabled. Requests use fixed Yahoo endpoints,
  explicit connect/read timeouts, no redirects, no automatic retries, and no
  environment proxy or `.netrc` authentication overrides. HTTP errors expose only
  fixed messages and status codes. Rate limits require waiting before retrying.
- The operator gate requires a high-entropy password; it is not a replacement
  for Cloud's private sharing controls or a multi-user identity provider.
- Source no longer contains the former hard-coded league/team metadata. Removing
  it here cannot erase old public Git history.

The checked-in configuration explicitly enables CORS and XSRF protection and
hides detailed application exceptions. No launch flags disable those protections.
However, Streamlit's [Community Cloud limitations](https://docs.streamlit.io/deploy/streamlit-community-cloud/status)
currently document a platform override setting `enableXsrfProtection=false`.
The application cannot override a hosting-enforced setting. If enabled XSRF
protection is a deployment requirement, use a host that honors this configuration.
OAuth state validation remains independent of that platform setting.

## Local development and tests

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Local secrets may be placed in `.streamlit/secrets.toml`, which is gitignored.
The production redirect is fixed intentionally: a local server cannot complete
the production OAuth round trip. Tests use synthetic credentials, mocked HTTP,
and Streamlit's AppTest; they do not contact Yahoo or read real Cloud Secrets.
Do not change the redirect dynamically from request headers or query parameters.

Protocol references: [Yahoo authorization code flow](https://developer.yahoo.com/oauth2/guide/flows_authcode/),
[Fantasy API](https://sports.yahoo.com/developer/docs/),
[Streamlit session lifecycle](https://docs.streamlit.io/develop/api-reference/caching-and-state/st.session_state).

Response verification: Yahoo documents `GET /users;use_login=1` for the logged-in
user. [Recorded SDK user responses](https://github.com/whatadewitt/yahoo-fantasy-sports-api/blob/master/tests/nock-data/userGames.js)
show `fantasy_content.users["0"].user` with a direct `guid` in user metadata.
The parser accepts metadata as an object or list of objects, requires exactly
one user and one nonempty GUID, and never searches nested games or team managers.
An author's [recorded bare-user request](https://github.com/namiszh/fba/blob/master/notebooks/yahoo-api-example.ipynb)
also confirms `users` is an object, `count` is integer `1`, and `user` is a list
containing a metadata object with `guid` for this exact endpoint.
The list shape was checked against these public recordings; the object variant is
defensive compatibility support. Fixtures in this project are synthetic and do
not include public-recording account IDs. No live private Yahoo response has
been tested yet, and the deprecated token-response `xoauth_yahoo_guid` is not used.
