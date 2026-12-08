"""Minds Connect: linking a member's own Hello Minds account, using it from the worker, and letting go of it again."""

import asyncio
import base64
import logging
import os
import threading
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from sqlalchemy import inspect, select, update

import app.ai as ai
import app.minds as minds
import app.minds_connect as connect
import app.minds_oauth as oauth
import app.security as security
import app.worker as worker
from app.db import AuthSession, ConsentRecord, MindConnection, MindLink, MindOAuthFlow, MindTask, Scene, SessionLocal, User, engine, init_db, now
from app.mind_sync import enqueue, process_outbox
from minds_fake import ALLOWED, CLIENT, REDIRECT
from test_audit import REAL_DIALOGUE, date, finish, grant, person, texts
from test_minds import fake, hits, run  # noqa: F401  (fake is a fixture)

CALLBACK = "/api/minds/connect/callback"
KEY = base64.b64encode(b"k" * 32).decode()
OTHER_KEY = base64.b64encode(b"o" * 32).decode()


@pytest.fixture(autouse=True)
def member_paid(monkeypatch):
    """These tests are about Connect itself, which the free pilot keeps off (see test_pilot.py)."""
    monkeypatch.setenv("MINDS_MEMBER_PAID", "1")


@pytest.fixture()
def linked(client, login, fake, monkeypatch):  # noqa: F811
    """Connect is configured and Maya, who allowed Hello Minds, is signed in."""
    monkeypatch.setenv("MINDS_OAUTH_CLIENT_ID", CLIENT)
    monkeypatch.setenv("MINDS_OAUTH_REDIRECT_URI", REDIRECT)
    monkeypatch.setenv("MINDS_TOKEN_KEYS", KEY)
    monkeypatch.setattr(oauth, "transport", fake.transport())
    client.headers["Origin"] = "http://testserver"
    login("maya")
    return fake


def start(client, **body):
    r = client.post("/api/minds/connect/start", json=body)
    assert r.status_code == 200, r.text
    return r.json()["url"]


def back(client, query):
    r = client.get(CALLBACK, params=query, follow_redirects=False)
    assert r.status_code == 303, r.text
    return r.headers["location"]


def drain(times=4):
    for _ in range(times):
        with SessionLocal() as db:
            db.execute(MindTask.__table__.update().values(next_at=0))
            db.commit()
        run(process_outbox(50))


def attach(client, server, account="acct-maya", **kw):
    """The whole way: allow, sign in at Hello Minds, come back, and let the worker make the Mind."""
    grant(client, allow_external_minds=True)
    result = back(client, server.sign_in(start(client), account, **kw))
    drain()
    return result


def row(name="maya"):
    with SessionLocal() as db:
        return db.scalar(select(MindConnection).where(MindConnection.user_id == person(db, name).id).order_by(MindConnection.updated.desc()).limit(1))


def mind(name="maya"):
    with SessionLocal() as db:
        return person(db, name).mind_id


def status(client):
    return client.get("/api/minds/connect").json()


def token_calls(server, kind):
    return [c for c in hits(server, "POST", "/v2/oauth/token") if c[2].get("grant_type") == kind]


def set_row(**values):
    with SessionLocal() as db:
        db.execute(update(MindConnection).values(**values))
        db.commit()


# Connecting ------------------------------------------------------------------------------------


def test_connecting_awakens_a_new_mind_on_the_members_account(client, linked):
    assert attach(client, linked) == "/?minds=connecting"
    made = linked.minds[mind()]
    assert made["owner"] == "acct-maya" and made["isEnabled"]
    s = status(client)
    assert (s["state"], s["home"], s["mind_id"], s["can_disconnect"]) == ("connected", "member", mind(), True)
    sent = [m["messageText"] for rows in linked.member_messages["acct-maya"].values() for m in rows if m["senderType"] == 1]
    assert len(sent) == 1 and "SOULPLEX PERSONA" in sent[0]
    assert not linked.conversations  # nothing about this member went through Soulplex's account


def test_only_the_agreed_scopes_are_asked_for(client, linked):
    grant(client, allow_external_minds=True)
    q = parse_qs(urlsplit(start(client)).query)
    assert set(q["scope"][0].split()) == set(oauth.SCOPES)
    assert not {"email", "minds:list", "minds:email", "minds:wallets", "conversations:list", "conversations:read", "messaging:stream"} & set(oauth.SCOPES)
    assert set(oauth.SCOPES) <= ALLOWED and "client_secret" not in q


def test_a_connected_mind_never_lists_reads_streams_or_shares(client, linked):
    attach(client, linked)
    run(minds.say(minds.conversation("you", mind(), "x"), mind(), "hello", 20))
    paths = {path for _m, path, account in linked.who if account == "acct-maya"}
    assert paths and not [p for p in paths if p.endswith("/conversations") or p.endswith("/events") or "circles" in p or "humans" in p or "users" in p]
    assert not hits(linked, "GET", "/v1/messaging/events") and minds.METRICS["stream_failures"] == 0
    cred = minds.credential_for(mind())
    for method, path, body in (
        ("GET", "/v1/messaging/events", None),
        ("GET", "/v1/messaging/conversations", None),
        ("GET", "/v1/minds/someone-elses", None),
        ("PATCH", "/v1/minds/someone-elses", {"isEnabled": False}),
        ("POST", "/v1/messaging/conversation", {"alias": "x", "mindId": "their-personal-mind"}),
        ("POST", "/v1/minds/awaken", {"id": "sales", "mindName": "x"}),
        ("GET", "/v1/circles/" + mind(), None),
        ("PUT", f"/v1/minds/{mind()}/skills", {"ids": []}),
    ):
        before = len(linked.calls)
        with pytest.raises(minds.MindsError) as err, minds.acting(cred):
            run(minds._request(method, path, body=body))
        assert err.value.code == "not_permitted" and len(linked.calls) == before
    with pytest.raises(minds.MindsError) as err, minds.acting(cred):
        run(minds._pump("x", None, None, time.monotonic() + 5))
    assert err.value.code == "not_permitted"


def test_permission_comes_first(client, linked):
    assert client.post("/api/minds/connect/start", json={}).status_code == 409
    assert status(client)["needs_permission"] and not status(client)["can_connect"]


def test_connect_is_off_until_everything_is_set(client, linked, monkeypatch):
    grant(client, allow_external_minds=True)
    for name, bad in (
        ("MINDS_OAUTH_CLIENT_ID", ""),
        ("MINDS_TOKEN_KEYS", ""),
        ("MINDS_TOKEN_KEYS", "c2hvcnQ="),
        ("MINDS_TOKEN_KEYS", "not base64 !"),
        ("MINDS_OAUTH_REDIRECT_URI", "http://soulplex.xyz" + CALLBACK),
        ("MINDS_OAUTH_REDIRECT_URI", "https://soulplex.xyz/somewhere"),
    ):
        with monkeypatch.context() as m:
            m.setenv(name, bad)
            assert oauth.problem() and not oauth.ready()
            assert bad == "" or bad not in oauth.problem()
            assert client.post("/api/minds/connect/start", json={}).status_code == 503
            assert status(client)["available"] is False
    assert oauth.ready()
    monkeypatch.setenv("APP_ENV", "production")
    assert "https" in oauth.problem()


def test_only_the_registered_site_can_start(client, linked, monkeypatch):
    import app.main as main

    grant(client, allow_external_minds=True)
    monkeypatch.setattr(main, "ORIGINS", [*security.ORIGINS, "https://www.soulplex.xyz"])
    client.headers["Origin"] = "https://www.soulplex.xyz"
    r = client.post("/api/minds/connect/start", json={})
    assert r.status_code == 409 and "http://testserver" in r.json()["detail"]


def test_starting_needs_the_security_token(client, linked):
    grant(client, allow_external_minds=True)
    client.headers["X-CSRF-Token"] = "wrong"
    assert client.post("/api/minds/connect/start", json={}).status_code == 403
    assert client.post("/api/minds/connect/disconnect").status_code == 403


def test_the_phone_app_comes_back_to_the_phone_app(client, linked):
    grant(client, allow_external_minds=True)
    assert back(client, linked.sign_in(start(client, return_to="phone"))) == "/app/?minds=connecting"
    assert client.post("/api/minds/connect/start", json={"return_to": "https://evil.example"}).status_code == 422


# The callback ----------------------------------------------------------------------------------


def test_a_state_works_once(client, linked):
    grant(client, allow_external_minds=True)
    query = linked.sign_in(start(client))
    assert back(client, query) == "/?minds=connecting"
    assert back(client, query) == "/?minds=expired"
    assert len(token_calls(linked, "authorization_code")) == 1


def test_a_stolen_callback_link_does_nothing_for_someone_else(client, linked, login):
    """Login CSRF: an attacker's finished sign-in, opened by the victim, must not attach to the victim."""
    grant(client, allow_external_minds=True)
    query = linked.sign_in(start(client), "acct-attacker")
    login("arjun")
    grant(client, allow_external_minds=True)
    assert back(client, query) == "/?minds=expired"
    assert not token_calls(linked, "authorization_code") and row() is None and row("arjun") is None


def test_the_same_member_in_another_session_cannot_finish_it(client, linked, login):
    grant(client, allow_external_minds=True)
    query = linked.sign_in(start(client))
    client.cookies.clear()
    login("maya")
    assert back(client, query) == "/?minds=expired"
    assert not token_calls(linked, "authorization_code")


def test_signed_out_old_and_made_up_states_are_refused(client, linked):
    grant(client, allow_external_minds=True)
    query = linked.sign_in(start(client))
    with SessionLocal() as db:
        db.execute(update(MindOAuthFlow).values(expires=time.time() - 1))
        db.commit()
    assert back(client, query) == "/?minds=expired"
    assert back(client, {"code": "x", "state": "made-up"}) == "/?minds=expired"
    assert back(client, {}) == "/?minds=expired"
    assert back(client, {"code": "x", "state": "[1]"}) == "/?minds=expired"
    query = linked.sign_in(start(client))
    client.cookies.clear()
    assert back(client, query) == "/?minds=expired"
    assert not token_calls(linked, "authorization_code")


def test_only_the_newest_attempt_can_finish(client, linked):
    grant(client, allow_external_minds=True)
    first = linked.sign_in(start(client))
    second = linked.sign_in(start(client))
    assert back(client, first) == "/?minds=expired" and back(client, second) == "/?minds=connecting"


def test_saying_no_is_not_an_error_and_shows_none_of_their_words(client, linked):
    grant(client, allow_external_minds=True)
    assert back(client, linked.sign_in(start(client), error="access_denied")) == "/?minds=denied"
    assert back(client, linked.sign_in(start(client), error="server_error")) == "/?minds=failed"
    assert row() is None


def test_fewer_scopes_than_needed_are_given_back(client, linked):
    grant(client, allow_external_minds=True)
    few = set(oauth.SCOPES) - {"minds:disable"}
    assert back(client, linked.sign_in(start(client), scopes=few)) == "/?minds=scopes"
    assert row() is None and not linked.grants["grant-1"]["live"]


def test_the_code_is_bound_to_the_verifier_and_neither_is_kept_readable(client, linked):
    grant(client, allow_external_minds=True)
    url = start(client)
    raw = parse_qs(urlsplit(url).query)["state"][0].strip('"')
    with SessionLocal() as db:
        flow = db.scalar(select(MindOAuthFlow))
        assert raw not in (flow.state, flow.verifier_enc) and flow.state == security.digest(raw)
        assert oauth.unseal(flow.verifier_enc, "flow:" + flow.state)
        session = db.scalar(select(AuthSession).where(AuthSession.token == flow.session))
        assert session.user_id == flow.user_id
        db.execute(update(MindOAuthFlow).values(verifier_enc=oauth.seal("some-other-verifier", "flow:" + flow.state)))
        db.commit()
    assert back(client, linked.sign_in(url)) == "/?minds=failed"


def test_the_address_with_the_code_is_not_passed_on(client, linked):
    grant(client, allow_external_minds=True)
    r = client.get(CALLBACK, params=linked.sign_in(start(client)), follow_redirects=False)
    assert r.headers["cache-control"] == "no-store" and "code" not in r.headers["location"]


def test_taking_permission_back_while_at_hello_minds_wins(client, linked):
    grant(client, allow_external_minds=True)
    query = linked.sign_in(start(client))
    grant(client, allow_external_minds=False)
    assert back(client, query) == "/?minds=expired"
    assert row() is None and not linked.grants["grant-1"]["live"]


def test_one_hello_minds_account_links_to_one_member(client, linked, login):
    attach(client, linked, "acct-shared")
    login("arjun")
    assert attach(client, linked, "acct-shared") == "/?minds=in_use"
    assert row("arjun") is None and not linked.grants["grant-2"]["live"] and linked.grants["grant-1"]["live"]


# Tokens at rest --------------------------------------------------------------------------------


def test_tokens_are_never_readable_in_the_database_the_answers_or_the_log(client, linked, caplog):
    caplog.set_level(logging.DEBUG)
    attach(client, linked)
    secrets_ = [*linked.access, *linked.refresh_tokens]
    assert len(secrets_) == 2
    with engine.connect() as conn:
        for table in inspect(conn).get_table_names():
            dump = str(conn.exec_driver_sql(f'SELECT * FROM "{table}"').fetchall())
            assert not [s for s in secrets_ if s in dump], table
    answers = str(status(client)) + client.get("/api/export").text + client.get("/api/agent/mind").text
    assert not [s for s in [*secrets_, KEY] if s in answers or s in caplog.text]


def test_a_sealed_value_opens_only_in_its_own_place(linked):
    sealed = oauth.seal("secret", "row-1:refresh")
    assert oauth.unseal(sealed, "row-1:refresh") == "secret" and oauth.seal("secret", "row-1:refresh") != sealed
    for value, place in ((sealed, "row-2:refresh"), (sealed, "row-1:access"), (sealed[:-4] + "AAAA", "row-1:refresh"), ("", "row-1:refresh"), ("v1.x.y", "row-1:refresh")):
        with pytest.raises(oauth.KeyMissing):
            oauth.unseal(value, place)


def test_the_key_can_be_replaced_without_anyone_connecting_again(client, linked, monkeypatch):
    attach(client, linked)
    monkeypatch.setenv("MINDS_TOKEN_KEYS", f"{OTHER_KEY},{KEY}")
    token, version = run(oauth.access_token(row().id))
    assert token in linked.access
    run(oauth.access_token(row().id, not_version=version))  # writes with the new key
    monkeypatch.setenv("MINDS_TOKEN_KEYS", OTHER_KEY)
    assert run(oauth.access_token(row().id))[0] in linked.access


def test_a_lost_key_stops_use_but_ends_nothing(client, linked, monkeypatch):
    attach(client, linked)
    monkeypatch.setenv("MINDS_TOKEN_KEYS", OTHER_KEY)
    with pytest.raises(minds.MindsError) as err:
        run(oauth.access_token(row().id))
    assert err.value.code == "token_key" and row().status == "active"
    set_row(access_expires=0)
    with pytest.raises(minds.MindsError):
        run(oauth.access_token(row().id))
    assert row().status == "active" and row().lease_until == 0
    monkeypatch.setenv("MINDS_TOKEN_KEYS", KEY)
    assert run(oauth.access_token(row().id))[0] in linked.access


# Refreshing ------------------------------------------------------------------------------------


def test_the_server_renews_its_own_sign_in(client, linked):
    attach(client, linked)
    linked.expire_access()
    set_row(access_expires=now() + 30)  # inside the minute before it ends
    before = row()
    assert run(minds.cognition(mind(), max_age=0)) == 500
    after = row()
    assert linked.refreshes == 1 and after.version == before.version + 1 and after.refresh_enc != before.refresh_enc
    assert after.lease_until == 0 and after.access_expires > now() + 3000


def test_two_processes_renew_once_between_them(client, linked):
    """The web service and the worker share only the database. Two event loops stand in for them."""
    attach(client, linked)
    linked.expire_access()
    set_row(access_expires=0)

    async def slow(_request):
        await asyncio.sleep(0.6)

    linked.after_rotation = slow
    conn_id, got, gate = row().id, [], threading.Barrier(4)

    def go():
        gate.wait()
        got.append(run(oauth.access_token(conn_id)))

    threads = [threading.Thread(target=go) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(got) == 4 and len(set(got)) == 1
    assert linked.refreshes == 1 and linked.reuse == 0


def test_a_cancelled_date_does_not_lose_the_new_token(client, linked):
    attach(client, linked)
    linked.expire_access()
    set_row(access_expires=0)

    async def slow(_request):
        await asyncio.sleep(0.4)

    linked.after_rotation = slow
    conn_id = row().id

    async def go():
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(oauth.access_token(conn_id), 0.1)
        await oauth.finish_refreshes()
        linked.after_rotation = None
        return await oauth.access_token(conn_id)

    assert run(go())[0] in linked.access and linked.refreshes == 1 and linked.reuse == 0


def test_an_unclear_refresh_is_not_sent_again_at_once(client, linked):
    """The answer never arrived. The old token may be spent, and using a spent token ends the grant."""
    attach(client, linked)
    linked.expire_access()
    set_row(access_expires=0)

    async def lost(request):
        raise httpx.ReadTimeout("no answer", request=request)

    linked.after_rotation = lost
    with pytest.raises(minds.MindsError) as err:
        run(oauth.access_token(row().id))
    assert err.value.transient and linked.refreshes == 1
    assert row().status == "active" and row().lease_until > now() + 30
    linked.after_rotation = None
    set_row(lease_until=0)
    with pytest.raises(minds.MindsError) as err:
        run(oauth.access_token(row().id))
    assert err.value.code == "reconnect_needed" and row().status == "reconnect" and not row().refresh_enc


def test_a_server_error_or_unreadable_answer_is_unclear_too(client, linked):
    attach(client, linked)
    for reply in ((503, {}, {}), (200, {}, {"accessToken": "a"}), (200, {}, {"accessToken": "a", "refreshToken": "b", "expiresIn": "NaN", "scope": "x"})):
        set_row(access_expires=0, lease_until=0)
        linked.fail["/v2/oauth/token"] = [reply]
        with pytest.raises(minds.MindsError) as err:
            run(oauth.access_token(row().id))
        assert isinstance(err.value, oauth.Unclear) and row().lease_until > now() + 30 and row().status == "active"


def test_a_refresh_that_never_left_can_be_sent_again(client, linked):
    attach(client, linked)
    for reply in (("network", {}, {}), (429, {"Retry-After": "1"}, {})):
        linked.expire_access()
        set_row(access_expires=0, lease_until=0)
        linked.fail["/v2/oauth/token"] = [reply]
        with pytest.raises(minds.MindsError) as err:
            run(oauth.access_token(row().id))
        assert err.value.transient and row().lease_until < now() + 10
        set_row(lease_until=0)
        assert run(oauth.access_token(row().id))[0] in linked.access
    assert linked.reuse == 0


def test_a_crash_during_a_refresh_frees_the_row_again(client, linked):
    attach(client, linked)
    linked.expire_access()
    set_row(access_expires=0, lease_id="a-process-that-died", lease_until=now() - 1)
    assert run(oauth.access_token(row().id))[0] in linked.access


def test_a_lease_outlives_the_request_it_covers():
    assert oauth.LEASE > oauth.REQUEST_TIMEOUT + 10


def test_a_database_fault_after_the_refresh_is_retried(client, linked, monkeypatch):
    attach(client, linked)
    linked.expire_access()
    set_row(access_expires=0)
    real, failures = oauth.SessionLocal, []

    async def break_next(_request):
        def flaky():
            if len(failures) < 2:
                failures.append(1)
                raise RuntimeError("database is away")
            return real()

        monkeypatch.setattr(oauth, "SessionLocal", flaky)

    linked.after_rotation = break_next
    assert run(oauth.access_token(row().id))[0] in linked.access
    assert len(failures) == 2 and linked.refreshes == 1 and linked.reuse == 0


def test_a_sign_in_that_ended_asks_the_member_and_never_uses_the_builder_key(client, linked):
    attach(client, linked)
    mine = mind()
    linked.end_grant("acct-maya")
    linked.who.clear()
    with pytest.raises(minds.MindsError) as err:
        run(minds.say(minds.conversation("you", mine, "x"), mine, "hello", 5))
    assert err.value.code == "reconnect_needed"
    assert not [w for w in linked.who if w[2] == "builder"]
    s = status(client)
    assert (s["state"], s["problem"], s["can_connect"]) == ("reconnect", "reconnect_needed", True)
    with SessionLocal() as db:
        assert connect.usable_mind(db, person(db, "maya")) == ""


def test_a_wrong_client_id_is_our_mistake_and_ends_no_ones_sign_in(client, linked, monkeypatch):
    attach(client, linked)
    set_row(access_expires=0)
    monkeypatch.setenv("MINDS_OAUTH_CLIENT_ID", "wrong")
    with pytest.raises(minds.MindsError) as err:
        run(oauth.access_token(row().id))
    assert err.value.code == "refresh_refused" and row().status == "active" and row().refresh_enc


@pytest.mark.parametrize(
    "status_code,body,ended",
    [
        (400, {"error": "invalid_grant"}, True),
        (400, {"error": {"type": "BAD_INPUT", "subType": "INVALID_REFRESH_TOKEN"}}, True),
        (401, {"error": {"type": "Unauthorized"}}, True),
        (401, {"error": "invalid_client"}, False),
        (400, {"error": "invalid_request"}, False),
        (403, {"error": {"type": "Forbidden"}}, False),
        (404, "<html>", False),
    ],
)
def test_which_refusals_end_a_sign_in(client, linked, status_code, body, ended):
    attach(client, linked)
    set_row(access_expires=0)
    linked.fail["/v2/oauth/token"] = [(status_code, {}, body)]
    with pytest.raises(minds.MindsError):
        run(oauth.access_token(row().id))
    assert row().status == ("reconnect" if ended else "active")


def test_a_token_withdrawn_early_is_replaced_once_and_the_message_sent_once(client, linked):
    attach(client, linked)
    linked.expire_access()  # our clock still believes in it
    alias = minds.conversation("you", mind(), "x")
    assert run(minds.say(alias, mind(), "hello", 20))
    sent = [m for m in linked.member_messages["acct-maya"][alias] if m["senderType"] == 1]
    assert len(sent) == 1 and linked.refreshes == 1


def test_a_token_refused_twice_is_not_tried_forever(client, linked):
    attach(client, linked)
    linked.fail["/v1/minds/"] = [(401, {}, {})] * 9
    with pytest.raises(minds.MindsError) as err:
        run(minds.get_mind(mind()))
    assert err.value.status == 401 and len(linked.fail["/v1/minds/"]) == 7


def test_a_sign_in_that_is_never_used_is_kept_alive(client, linked):
    attach(client, linked)
    run(connect.maintain())
    assert linked.refreshes == 0
    set_row(refreshed=now() - 4 * 86400)
    run(connect.maintain())
    assert linked.refreshes == 1 and row().refreshed > now() - 60


# Dates -----------------------------------------------------------------------------------------


@pytest.fixture()
def couple(client, login, linked, monkeypatch):
    """Maya's Mind is on her own account and Arjun's is on Soulplex's. A date between them is waiting."""

    async def clean(text):
        return None

    monkeypatch.setattr(ai, "moderate", clean)
    monkeypatch.setattr(worker, "run_dialogue", REAL_DIALOGUE)
    attach(client, linked)
    login("arjun")
    grant(client, allow_external_minds=True)
    drain()
    with SessionLocal() as db:
        linked.sid = date(db, person(db, "maya"), person(db, "arjun"), "queued")
    return linked


def spoken(server):
    return [m["messageText"] for alias, rows in server.member_messages["acct-maya"].items() if alias.startswith("date-") for m in rows if m["senderType"] == 1]


def test_each_mind_on_a_date_is_reached_with_its_own_credential(client, couple, monkeypatch):
    monkeypatch.setattr(minds, "_await_reply", minds._await_reply)
    grant(client, allow_partner_minds=True)  # Arjun
    s = finish(couple.sid)
    assert s.status == "completed", s.error
    assert s.output["engine"] == "hellominds" and len(s.output["dialogue"]) == 8
    assert len([a for a in couple.conversations if a.startswith("date-")]) == 1
    assert len([a for a in couple.member_conversations["acct-maya"] if a.startswith("date-")]) == 1
    owners = {path: account for method, path, account in couple.who if path.endswith("/credits")}
    assert owners[f"/v1/minds/{mind('maya')}/credits"] == "acct-maya" and owners[f"/v1/minds/{mind('arjun')}/credits"] == "builder"


def test_without_the_other_persons_permission_nothing_reaches_a_members_account(client, couple):
    with SessionLocal() as db:
        aa, bb = worker.actor_data(db, person(db, "maya")), worker.actor_data(db, person(db, "arjun"))
        assert aa["mind_id"] and bb["mind_id"]
        note = connect.hold_back(db, person(db, "maya"), person(db, "arjun"), aa, bb)
    assert aa["mind_id"] == bb["mind_id"] == ""
    assert note and "Maya" not in note and "Arjun" not in note and "permission" not in note
    finish(couple.sid)
    assert not spoken(couple)


def test_the_permission_is_off_until_chosen_and_can_be_taken_back(client, couple):
    asked = lambda: client.get("/api/privacy/permissions").json()["grants"]["allow_partner_minds"]
    assert asked() is False
    grant(client, allow_partner_minds=True)
    assert asked() is True and status(client)["partner_minds_allowed"]
    client.post("/api/privacy/revoke")
    assert asked() is False


def test_a_mind_on_a_members_account_is_not_told_who_the_other_person_is(client, couple, monkeypatch):
    grant(client, allow_partner_minds=True)
    couple.reply_for = lambda alias, text: "Lovely to meet you, I could talk about bookshops all day." if alias.startswith("date-") else "ok"
    finish(couple.sid)
    prompts = spoken(couple)
    assert len(prompts) == 4 and not [p for p in prompts if "Arjun" in p]
    assert "The other person: " in prompts[-1]


def test_a_mind_that_says_a_real_name_never_gets_it_onto_the_date(client, couple):
    grant(client, allow_partner_minds=True)
    couple.reply_for = lambda alias, text: "Lovely to meet you, I am Arjun and you are Maya." if alias.startswith("date-") else "ok"

    async def model(venue, a, b, scene_id=""):
        if a["mind_id"]:
            return await REAL_DIALOGUE(venue, a, b, scene_id)
        from provider_stub import run_dialogue

        return await run_dialogue(venue, a, b, scene_id)

    worker.run_dialogue = model
    s = finish(couple.sid)
    assert not [p for p in spoken(couple) if "Arjun" in p]  # refused, so never passed to Maya's own Mind
    assert s.status == "completed" and s.output["engine"] == "model"
    assert "I am Arjun" not in str(s.output)


def test_names_are_removed_as_words_only():
    line = "Al’s representative: Al also likes Alba. Hi al!"
    assert minds._unnamed(line, "Maya", "Al") == "The other person: the other person also likes Alba. Hi the other person!"
    assert minds._unnamed("Sam’s representative: I am Sam", "Sam", "Sam").endswith("I am Sam")


def test_a_lost_sign_in_hands_the_whole_date_to_the_model(client, couple):
    grant(client, allow_partner_minds=True)
    couple.end_grant("acct-maya")

    async def model(venue, a, b, scene_id=""):
        if a["mind_id"]:
            return await REAL_DIALOGUE(venue, a, b, scene_id)
        from provider_stub import run_dialogue

        return await run_dialogue(venue, a, b, scene_id)

    worker.run_dialogue = model
    s = finish(couple.sid)
    assert s.status == "completed" and s.output["engine"] == "model"
    assert row().status == "reconnect"


def test_the_judge_stays_on_soulplexs_account(client, couple, monkeypatch):
    monkeypatch.setenv("MINDS_JUDGE", "1")
    grant(client, allow_partner_minds=True)
    s = finish(couple.sid)
    assert s.status == "completed", s.error
    judge = [a for a in couple.conversations if a.startswith("judge-")]
    assert judge and not [a for a in couple.member_conversations["acct-maya"] if a.startswith("judge-")]


def test_a_mind_on_a_members_account_never_joins_a_circle(client, couple):
    with SessionLocal() as db:
        maya, arjun = person(db, "maya"), person(db, "arjun")
        assert maya.mind_email == ""
        payload = {"mind_a": maya.mind_id, "email_a": "maya@hellominds.ai", "mind_b": arjun.mind_id, "email_b": "a@hellominds.ai"}
        enqueue(db, maya.id, "link_pair", payload, coalesce=False)
        db.commit()
    drain()
    assert not couple.circles


def test_one_broken_account_does_not_stop_the_others(client, couple, monkeypatch):
    monkeypatch.setenv("MINDS_MAX_RETRIES", "0")
    couple.fail[f"/v1/minds/{mind('maya')}"] = [(500, {}, {})] * 30
    for _ in range(8):
        with pytest.raises(minds.MindsError) as err:
            run(minds.get_mind(mind("maya")))
    assert err.value.code == "circuit_open"
    assert run(minds.get_mind(mind("arjun")))["mindId"] == mind("arjun")
    assert minds.snapshot()["circuit"]["state"] == "closed"


def test_an_unreachable_service_is_everyones_problem(client, couple, monkeypatch):
    monkeypatch.setenv("MINDS_MAX_RETRIES", "0")
    couple.fail[f"/v1/minds/{mind('maya')}"] = [("network", {}, {})] * 5
    for _ in range(5):
        with pytest.raises(minds.MindsError):
            run(minds.get_mind(mind("maya")))
    with pytest.raises(minds.MindsError) as err:
        run(minds.get_mind(mind("arjun")))
    assert err.value.code == "circuit_open" and minds.snapshot()["circuit"]["state"] == "open"


def test_private_chat_and_the_persona_use_the_members_account(client, linked):
    attach(client, linked)
    linked.who.clear()
    assert client.post("/api/chat", json={"message": "I love long walks by the sea."}).status_code == 200
    with SessionLocal() as db:
        db.get(MindLink, person(db, "maya").id).persona_hash = ""
        enqueue(db, person(db, "maya").id, "sync_persona")
        db.commit()
    drain(1)
    assert linked.who and {account for _m, _p, account in linked.who} == {"acct-maya"}


# Moving from Soulplex's account ----------------------------------------------------------------


def hosted_first(client, server):
    grant(client, allow_external_minds=True)
    drain()
    old = mind()
    assert server.minds[old]["owner"] == "builder"
    return old


def test_the_old_mind_is_told_to_forget_only_after_the_new_one_is_ready(client, linked):
    old = hosted_first(client, linked)
    assert back(client, linked.sign_in(start(client))) == "/?minds=connecting"
    assert mind() == old and linked.minds[old]["isEnabled"] and status(client)["state"] == "connecting"
    drain()
    with SessionLocal() as db:
        me = person(db, "maya").id
    assert mind() != old and linked.minds[mind()]["owner"] == "acct-maya"
    assert texts(linked, "soul-" + me)[-1] == minds.FORGET and linked.minds[old]["isEnabled"] is False
    assert [w for w in linked.who if w[1] == f"/v1/minds/{old}"][-1][2] == "builder"


def test_if_the_new_mind_cannot_be_made_nothing_changes(client, linked):
    old = hosted_first(client, linked)
    back(client, linked.sign_in(start(client)))
    linked.fail["/v1/minds/awaken"] = [(403, {}, {"error": "no_seats"})]
    drain()
    assert mind() == old and linked.minds[old]["isEnabled"]
    s = status(client)
    assert (s["state"], s["home"], s["problem"]) == ("none", "soulplex", "awaken_failed")
    assert not linked.grants["grant-1"]["live"] and not row().refresh_enc


def test_no_hosted_mind_is_made_while_a_member_is_connecting(client, linked):
    grant(client, allow_external_minds=True)
    with SessionLocal() as db:
        db.execute(MindTask.__table__.delete())
        db.commit()
    back(client, linked.sign_in(start(client)))
    client.post("/api/chat", json={"message": "I love long walks by the sea."})
    assert mind() == "" and not linked.minds and not status(client)["can_host"]


def test_a_brief_outage_while_making_the_mind_is_waited_out(client, linked):
    grant(client, allow_external_minds=True)
    back(client, linked.sign_in(start(client)))
    linked.fail["/v1/minds/awaken"] = [(503, {}, {})]
    drain()
    assert status(client)["state"] == "connected"


def test_an_outage_that_never_ends_gives_the_sign_in_back(client, linked):
    grant(client, allow_external_minds=True)
    back(client, linked.sign_in(start(client)))
    linked.fail["/v1/minds/awaken"] = [(503, {}, {})] * 99
    for _ in range(12):
        minds.reset_breakers()
        drain(1)
    assert status(client)["state"] == "none" and row().last_error == "awaken_failed" and not linked.grants["grant-1"]["live"]


def test_a_late_hosted_mind_does_not_replace_the_members_own(client, linked):
    attach(client, linked)
    mine = mind()
    with SessionLocal() as db:
        me = person(db, "maya").id
    minds.keep_mind(me, "mind-late", "late@hellominds.ai")
    assert mind() == mine
    with SessionLocal() as db:
        assert [t.payload["mind_id"] for t in db.scalars(select(MindTask).where(MindTask.kind == "retire"))] == ["mind-late"]


# Disconnecting ---------------------------------------------------------------------------------


def told(server, account="acct-maya"):
    return [m["messageText"] for rows in server.member_messages.get(account, {}).values() for m in rows if m["messageText"] == minds.FORGET]


def test_disconnecting_forgets_switches_off_revokes_and_erases_in_that_order(client, linked):
    attach(client, linked)
    mine = mind()
    linked.calls.clear()
    assert client.post("/api/minds/connect/disconnect").json() == {"state": "disconnecting"}
    assert mind() == "" and status(client)["state"] == "disconnecting"  # at once, before the worker does anything
    with pytest.raises(minds.MindsError):
        run(minds.get_mind(mine))
    drain()
    order = [(m, p) for m, p, _b, _q in linked.calls if m in ("POST", "PATCH") and p != "/v1/messaging/conversation"]
    assert order == [("POST", "/v1/messaging/message"), ("PATCH", f"/v1/minds/{mine}"), ("POST", "/v2/oauth/revoke")]
    assert told(linked) and not linked.minds[mine]["isEnabled"] and not linked.grants["grant-1"]["live"]
    r = row()
    assert (r.status, r.access_enc, r.refresh_enc, r.user_slot, r.account_slot) == ("closed", "", "", None, None)
    assert status(client)["state"] == "none" and status(client)["problem"] == ""


def test_disconnecting_never_quietly_makes_a_hosted_mind(client, linked, login):
    attach(client, linked)
    client.post("/api/minds/connect/disconnect")
    drain()
    login("maya")
    client.post("/api/chat", json={"message": "I love long walks by the sea."})
    grant(client, allow_external_minds=True)
    drain()
    assert mind() == "" and [m["owner"] for m in linked.minds.values()] == ["acct-maya"]
    s = status(client)
    assert (s["home"], s["can_host"], s["can_connect"]) == ("none", True, True)
    assert client.post("/api/minds/connect/host").status_code == 200
    drain()
    assert linked.minds[mind()]["owner"] == "builder" and status(client)["home"] == "soulplex"


def test_hosting_is_refused_while_connected(client, linked):
    attach(client, linked)
    assert client.post("/api/minds/connect/host").status_code == 409


def test_disconnecting_twice_is_one_disconnect(client, linked):
    attach(client, linked)
    for _ in range(2):
        assert client.post("/api/minds/connect/disconnect").status_code == 200
    with SessionLocal() as db:
        assert len(db.scalars(select(MindTask).where(MindTask.kind == "disconnect")).all()) == 1
    drain()
    assert client.post("/api/minds/connect/disconnect").json() == {"state": "none"}


def test_disconnecting_renews_an_old_token_to_say_goodbye(client, linked):
    attach(client, linked)
    linked.expire_access()
    set_row(access_expires=0)
    client.post("/api/minds/connect/disconnect")
    drain()
    assert told(linked) and linked.refreshes == 1 and not linked.grants["grant-1"]["live"]


def test_disconnecting_during_an_outage_is_retried_then_erased_within_a_day(client, linked):
    attach(client, linked)
    linked.fail["/v2/oauth/revoke"] = [(503, {}, {})] * 99
    client.post("/api/minds/connect/disconnect")
    for _ in range(3):
        minds.reset_breakers()
        drain(1)
    assert row().status == "closing" and row().refresh_enc
    assert client.post("/api/minds/connect/start", json={}).status_code == 409  # the old sign-in is not gone yet
    set_row(closing_since=now() - connect.CLOSE_WITHIN - 1)
    run(connect.maintain())
    assert row().status == "closed" and not row().refresh_enc and not row().access_enc


def test_the_last_try_before_the_day_is_over_gives_up_cleanly(client, linked):
    attach(client, linked)
    linked.fail["/v1/messaging/conversation"] = [(503, {}, {})] * 99
    linked.fail["/v2/oauth/revoke"] = [(503, {}, {})] * 99
    client.post("/api/minds/connect/disconnect")
    set_row(closing_since=now() - connect.CLOSE_WITHIN + 60)
    for _ in range(4):
        minds.reset_breakers()
        drain(1)
    assert row().status == "closed" and not row().refresh_enc and status(client)["problem"] == "not_told"


def test_tokens_are_erased_even_when_hello_minds_is_switched_off_here(client, linked, monkeypatch):
    attach(client, linked)
    for name in ("MINDS_BUILDER_API_KEY", "MINDS_OAUTH_CLIENT_ID"):
        monkeypatch.setenv(name, "")
    assert not minds.enabled()
    assert client.post("/api/minds/connect/disconnect").status_code == 200
    with SessionLocal() as db:
        assert db.scalar(select(MindTask).where(MindTask.kind == "disconnect"))
    drain()
    set_row(closing_since=now() - connect.CLOSE_WITHIN - 1)
    run(connect.maintain())
    assert row().status == "closed" and not row().refresh_enc


def test_a_dropped_disconnect_is_started_again(client, linked):
    attach(client, linked)
    client.post("/api/minds/connect/disconnect")
    with SessionLocal() as db:
        db.execute(MindTask.__table__.delete())
        db.commit()
    run(connect.maintain())
    drain()
    assert row().status == "closed" and not linked.grants["grant-1"]["live"]


def test_a_dropped_connect_is_started_again(client, linked):
    grant(client, allow_external_minds=True)
    back(client, linked.sign_in(start(client)))
    with SessionLocal() as db:
        db.execute(MindTask.__table__.delete())
        db.commit()
    set_row(updated=now() - 700)
    run(connect.maintain())
    drain()
    assert status(client)["state"] == "connected"


def test_a_refresh_on_the_wire_during_a_disconnect_is_revoked_too(client, linked):
    attach(client, linked)
    linked.expire_access()
    set_row(access_expires=0)

    async def erase_meanwhile(_request):
        with SessionLocal() as db:
            oauth.wipe(db, db.scalar(select(MindConnection)))
            db.commit()

    linked.after_rotation = erase_meanwhile
    with pytest.raises(minds.MindsError) as err:
        run(oauth.access_token(row().id))
    assert err.value.code == "not_connected" and not linked.grants["grant-1"]["live"]
    assert row().status == "closed" and not row().refresh_enc


def test_a_refresh_before_the_worker_disconnects_leaves_the_newest_token_to_revoke(client, linked):
    attach(client, linked)
    linked.expire_access()
    set_row(access_expires=0)

    async def press_disconnect(_request):
        linked.after_rotation = None
        with SessionLocal() as db:
            connect.begin_disconnect(db, person(db, "maya"), connect.live(db, person(db, "maya").id))
            db.commit()

    linked.after_rotation = press_disconnect
    with pytest.raises(minds.MindsError):
        run(oauth.access_token(row().id))
    assert row().status == "closing" and row().refresh_enc
    drain()
    assert row().status == "closed" and linked.reuse == 0 and not linked.grants["grant-1"]["live"] and told(linked)


def test_disconnecting_while_the_mind_is_being_made_leaves_it_off(client, linked):
    grant(client, allow_external_minds=True)
    back(client, linked.sign_in(start(client)))

    async def press_disconnect(method, path):
        if path == "/v1/minds/awaken":
            linked.before_call = None
            with SessionLocal() as db:
                connect.begin_disconnect(db, person(db, "maya"), connect.live(db, person(db, "maya").id))
                db.commit()

    linked.before_call = press_disconnect
    drain()
    made = list(linked.minds.values())
    assert len(made) == 1 and not made[0]["isEnabled"] and mind() == ""
    assert not linked.member_messages.get("acct-maya")  # it was never told anything
    assert row().status == "closed" and not linked.grants["grant-1"]["live"]


def test_disconnecting_while_the_persona_is_on_its_way_still_forgets(client, linked):
    grant(client, allow_external_minds=True)
    back(client, linked.sign_in(start(client)))

    async def press_disconnect(method, path):
        if path == "/v1/messaging/message":
            linked.before_call = None
            with SessionLocal() as db:
                connect.begin_disconnect(db, person(db, "maya"), connect.live(db, person(db, "maya").id))
                db.commit()

    linked.before_call = press_disconnect
    drain()
    assert mind() == "" and told(linked) and not linked.grants["grant-1"]["live"]
    assert not list(linked.minds.values())[0]["isEnabled"]


def test_cancelling_before_the_swap_keeps_the_hosted_mind(client, linked):
    old = hosted_first(client, linked)
    back(client, linked.sign_in(start(client)))
    client.post("/api/minds/connect/disconnect")
    drain()
    assert mind() == old and linked.minds[old]["isEnabled"] and status(client)["home"] == "soulplex"


def test_withdrawing_permission_disconnects(client, linked):
    attach(client, linked)
    mine = mind()
    grant(client, allow_external_minds=False)
    assert mind() == ""
    drain()
    assert told(linked) and not linked.minds[mine]["isEnabled"] and not linked.grants["grant-1"]["live"]


def test_revoking_everything_disconnects(client, linked):
    attach(client, linked)
    assert client.post("/api/privacy/revoke").status_code == 200
    drain()
    assert told(linked) and row().status == "closed"


def test_permission_withdrawn_before_the_worker_made_the_mind(client, linked):
    grant(client, allow_external_minds=True)
    back(client, linked.sign_in(start(client)))
    grant(client, allow_external_minds=False)
    drain()
    assert not linked.minds and row().status == "closed" and not linked.grants["grant-1"]["live"]


def test_deleting_the_account_lets_go_of_everything(client, linked):
    attach(client, linked)
    mine, conn_id = mind(), row().id
    r = client.request("DELETE", "/api/account", json={"confirmation": "DELETE", "password": "fixture-password-ok"})
    assert r.status_code == 200, r.text
    drain()
    assert told(linked) and not linked.minds[mine]["isEnabled"] and not linked.grants["grant-1"]["live"]
    with SessionLocal() as db:
        assert db.get(MindConnection, conn_id) is None and not db.scalars(select(MindOAuthFlow)).all()


def test_deleting_the_account_while_hello_minds_is_down(client, linked):
    attach(client, linked)
    conn_id = row().id
    for path in ("/v1/", "/v2/oauth/"):
        linked.fail[path] = [(503, {}, {})] * 99
    client.request("DELETE", "/api/account", json={"confirmation": "DELETE", "password": "fixture-password-ok"})
    for _ in range(3):
        minds.reset_breakers()
        drain(1)
    with SessionLocal() as db:
        assert db.get(MindConnection, conn_id).status == "closing"
    set_row(closing_since=now() - connect.CLOSE_WITHIN - 1)
    run(connect.maintain())
    with SessionLocal() as db:
        assert db.get(MindConnection, conn_id) is None


def test_deleting_the_account_after_a_disconnect_leaves_no_row(client, linked):
    attach(client, linked)
    client.post("/api/minds/connect/disconnect")
    drain()
    client.request("DELETE", "/api/account", json={"confirmation": "DELETE", "password": "fixture-password-ok"})
    with SessionLocal() as db:
        assert not db.scalars(select(MindConnection)).all()


# Connecting again ------------------------------------------------------------------------------


def test_the_same_account_gets_its_earlier_mind_back(client, linked):
    attach(client, linked)
    mine = mind()
    client.post("/api/minds/connect/disconnect")
    drain()
    attach(client, linked)
    assert mind() == mine and linked.minds[mine]["isEnabled"] and len(linked.minds) == 1
    sent = [m["messageText"] for rows in linked.member_messages["acct-maya"].values() for m in rows if m["senderType"] == 1]
    assert "SOULPLEX PERSONA" in sent[-1]  # it was told to forget, so it is taught again


def test_an_earlier_mind_that_is_gone_is_replaced(client, linked):
    attach(client, linked)
    mine = mind()
    client.post("/api/minds/connect/disconnect")
    drain()
    del linked.minds[mine]
    linked.minds["filler"] = {"mindName": "x", "owner": "acct-maya"}
    linked.minds["filler-2"] = {"mindName": "y", "owner": "acct-maya"}
    attach(client, linked)
    assert mind() and mind() != mine and status(client)["state"] == "connected"
    # Its persona went to the new Mind, not into the conversation the earlier one had.
    with SessionLocal() as db:
        alias = minds.conversation("soul", mind(), person(db, "maya").id)
    assert linked.member_conversations["acct-maya"][alias] == mind()
    assert "SOULPLEX PERSONA" in linked.member_messages["acct-maya"][alias][0]["messageText"]


def test_another_account_gets_its_own_mind(client, linked):
    attach(client, linked, "acct-one")
    mine = mind()
    client.post("/api/minds/connect/disconnect")
    drain()
    attach(client, linked, "acct-two")
    assert mind() != mine and linked.minds[mind()]["owner"] == "acct-two" and not linked.minds[mine]["isEnabled"]


def test_signing_in_again_after_the_sign_in_ended_keeps_the_mind(client, linked):
    attach(client, linked)
    mine = mind()
    linked.end_grant("acct-maya")
    set_row(access_expires=0)
    with pytest.raises(minds.MindsError):
        run(oauth.access_token(row().id))
    assert status(client)["state"] == "reconnect"
    attach(client, linked)
    assert mind() == mine and status(client)["state"] == "connected" and len(linked.minds) == 1


def test_signing_in_with_another_account_after_the_sign_in_ended(client, linked):
    attach(client, linked, "acct-one")
    mine = mind()
    linked.end_grant("acct-one")
    set_row(access_expires=0)
    with pytest.raises(minds.MindsError):
        run(oauth.access_token(row().id))
    attach(client, linked, "acct-two")
    assert mind() != mine and linked.minds[mind()]["owner"] == "acct-two"
    with SessionLocal() as db:
        rows = db.scalars(select(MindConnection)).all()
        assert sorted(r.status for r in rows) == ["active", "closed"]


def test_already_connected_cannot_start_again(client, linked):
    attach(client, linked)
    assert client.post("/api/minds/connect/start", json={}).status_code == 409


def test_the_account_is_free_again_after_a_disconnect(client, linked, login):
    attach(client, linked, "acct-shared")
    client.post("/api/minds/connect/disconnect")
    drain()
    login("arjun")
    assert attach(client, linked, "acct-shared") == "/?minds=connecting"
    assert status(client)["state"] == "connected"


# The builder-key path --------------------------------------------------------------------------


def test_without_connect_the_builder_path_is_as_it_was(client, login, fake):  # noqa: F811
    login("maya")
    assert not oauth.ready() and oauth.problem() == "not configured"
    assert status(client)["available"] is False
    grant(client, allow_external_minds=True)
    drain()
    with SessionLocal() as db:
        me = person(db, "maya").id
    assert minds.conversation("soul", mind(), me) == "soul-" + me
    assert texts(fake, "soul-" + me) and {w[2] for w in fake.who} == {"builder"}


def test_connect_works_without_a_builder_key(client, linked, monkeypatch):
    monkeypatch.setenv("MINDS_BUILDER_API_KEY", "")
    attach(client, linked)
    assert status(client)["state"] == "connected" and {w[2] for w in linked.who} == {"acct-maya"}
    assert run(minds.say(minds.conversation("you", mind(), "x"), mind(), "hello", 20))
    assert not status(client)["can_host"]


def test_operators_see_counts_and_no_one(client, linked, login):
    attach(client, linked)
    with SessionLocal() as db:
        person(db, "arjun").role = "admin"
        db.commit()
    login("arjun")
    data = client.get("/api/admin/minds").json()["connect"]
    assert data["ready"] is True and data["connections"] == {"active": 1}
    assert not [s for s in [*linked.access, *linked.refresh_tokens, KEY, mind()] if s in str(data)]


def test_the_new_permission_is_asked_only_where_connecting_is_possible(client, linked, monkeypatch):
    asked = lambda: "allow_partner_minds" in [c["id"] for c in client.get("/api/onboarding/schema").json()["consents"]]
    assert asked()
    monkeypatch.setenv("MINDS_OAUTH_CLIENT_ID", "")
    assert not asked()


def test_skills_on_a_members_account_are_left_to_them(client, linked, monkeypatch):
    monkeypatch.setenv("MINDS_ALLOWED_SKILLS", "icebreakers")
    attach(client, linked)
    assert client.get("/api/agent/mind/skills").json() == {"allowed": [], "equipped": []}
    assert client.put("/api/agent/mind/skills", json={"ids": ["icebreakers"]}).status_code == 409


def test_the_live_check_renews_and_reads_and_prints_no_secret(client, linked, capsys):
    from app.minds_check import _check_connect

    attach(client, linked)
    assert run(_check_connect("maya@demo.soulplex.local")) is True
    out = capsys.readouterr().out
    assert "can renew" in out and REDIRECT in out and linked.refreshes == 1
    assert not [s for s in [*linked.access, *linked.refresh_tokens, KEY, CLIENT, mind(), "maya@"] if s in out]
    assert run(_check_connect("arjun@demo.soulplex.local")) is False


def test_the_upgrade_adds_two_tables_and_changes_nothing_else(client):
    from app.db import SCHEMA, Base, SchemaVersion

    with engine.begin() as conn:
        before = {t: [c["name"] for c in inspect(conn).get_columns(t)] for t in inspect(conn).get_table_names()}
        for table in ("mind_connections", "mind_oauth_flows"):
            Base.metadata.tables[table].drop(conn)
        conn.execute(update(SchemaVersion).values(version=11))
    init_db()
    init_db()
    with engine.begin() as conn:
        after = {t: [c["name"] for c in inspect(conn).get_columns(t)] for t in inspect(conn).get_table_names()}
        assert after == before and conn.scalar(select(SchemaVersion.version)) == SCHEMA


def test_the_settings_reach_both_services():
    """The worker refreshes too, so a setting on only one of the two would break every date later."""
    from pathlib import Path

    text = Path(__file__).resolve().parents[2].joinpath("render.yaml").read_text(encoding="utf-8")
    for name in ("MINDS_OAUTH_CLIENT_ID", "MINDS_OAUTH_REDIRECT_URI", "MINDS_TOKEN_KEYS"):
        assert text.count(f"- key: {name}") == (1 if text.index(name) < text.index("services:") else 2), name
    assert os.getenv("MINDS_TOKEN_KEYS") is None
