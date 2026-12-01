"""An in-process Hello Minds API for tests, served through httpx.MockTransport.

It refuses what the published OpenAPI file (1.0.3, build.hellominds.ai/openapi.build.json) says the real API refuses,
and answers with only the fields that file lists: no envelope, newest-first history, participants on a conversation,
and an SSE stream that emits MessageRecord JSON. Each human message gets one Mind reply.

It also plays the sign-in service of Minds Connect (the routes the published browser library calls). Every account has its
own Minds and conversations, a token opens only its own account and only for the scopes it was granted, and a refresh
token works once: using an old one again ends the whole grant. Those rules are stricter than anything Hello Minds
documents, so passing here does not prove the real service behaves the same.
"""

import asyncio
import base64
import hashlib
import json
import re
import secrets
import time
from urllib.parse import parse_qs, urlsplit

import httpx


ALIAS = re.compile(r"[a-z0-9_-]{1,64}")
TYPES = {
    "mastermind", "generalassistant", "sales", "bizz", "superiortrader", "gamedesigner", "emailmanager", "scrummaster",
    "fitnesscoach", "personalchef", "recruiter", "football", "decision", "content", "research", "productbuilder",
    "learningcoach", "followup", "gtm", "chiefofstaff",
}


CLIENT = "soulplex-test-client"
REDIRECT = "http://testserver/api/minds/connect/callback"
ALLOWED = {
    "email", "minds:list", "minds:status", "minds:cognition", "minds:awaken", "minds:enable", "minds:disable",
    "conversations:create", "conversations:list", "conversations:read", "messaging:send", "messaging:history", "messaging:stream",
}


def b64(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def needed_scope(method, path, body):
    """Which scope a member's token needs for a route. None: no token may use it."""
    if path == "/v1/minds/awaken":
        return "minds:awaken"
    if re.fullmatch(r"/v1/minds/[^/]+", path):
        if method == "PATCH":
            return "minds:enable" if body.get("isEnabled") else "minds:disable"
        return "minds:status"
    if re.fullmatch(r"/v1/minds/[^/]+/(credits|cognition/usage-by-tool)", path):
        return "minds:cognition"
    if path == "/v1/messaging/conversation":
        return "conversations:create"
    if path == "/v1/messaging/conversations":
        return "conversations:list"
    if path.startswith("/v1/messaging/conversations/"):
        return "conversations:read"
    if path == "/v1/messaging/message":
        return "messaging:send"
    if path.startswith("/v1/messaging/histories/"):
        return "messaging:history"
    if path == "/v1/messaging/events":
        return "messaging:stream"
    return None


def refuse(status, kind, message):
    return httpx.Response(status, json={"error": {"type": kind, "message": message}})


class FakeMinds:
    def __init__(self, stream=True, crlf=True):
        self.stream = stream
        self.crlf = crlf
        self.minds = {}
        self.conversations = {}
        self.messages = {}
        self.circles = {}
        self.skills = {}
        self.credits = 500
        self.silent = False
        self.calls = []
        self.fail = {}  # path prefix -> list of (status, headers, body) to return first
        self.counter = 0
        self.who = []  # (method, path, account) of every answered call
        self.member_conversations = {}
        self.member_messages = {}
        self.codes = {}
        self.grants = {}
        self.refresh_tokens = {}  # every refresh token ever issued -> (grant id, still usable)
        self.access = {}
        self.expires_in = 3600
        self.refreshes = 0
        self.reuse = 0
        self.after_rotation = None  # runs after a refresh was carried out, before the reply leaves
        self.before_call = None

    # Sign-in: what the browser and the person do at Hello Minds --------------------------------

    def sign_in(self, url, account="acct-maya", scopes=None, error=None):
        """Follow the login address as the person would. Returns the query Hello Minds sends back."""
        parts = urlsplit(url)
        q = {k: v[0] for k, v in parse_qs(parts.query).items()}
        assert (parts.scheme, parts.netloc, parts.path) == ("https", "api.oauth.hellominds.ai", "/v2/oauth/login")
        assert q["response_type"] == "code" and q["client_id"] == CLIENT and q["redirect_uri"] == REDIRECT
        assert q["code_challenge_method"] == "S256" and q["state"]
        asked = set(q["scope"].split())
        assert asked and asked <= ALLOWED, asked - ALLOWED
        if error:
            return {"error": error, "error_description": "<script>from outside</script>", "state": q["state"]}
        code = secrets.token_urlsafe(16)
        self.codes[code] = {"account": account, "challenge": q["code_challenge"], "scopes": asked if scopes is None else set(scopes)}
        return {"code": code, "state": q["state"]}

    def _issue(self, grant_id):
        grant = self.grants[grant_id]
        refresh = secrets.token_urlsafe(24)
        payload = b64(json.dumps({"sub": grant["account"], "n": secrets.token_hex(4)}).encode())
        access = f"{b64(b'{}')}.{payload}.sig"
        self.refresh_tokens[refresh] = [grant_id, True]
        self.access[access] = {"grant": grant_id, "until": time.time() + self.expires_in}
        return {"accessToken": access, "refreshToken": refresh, "expiresIn": self.expires_in, "scope": " ".join(sorted(grant["scopes"]))}

    def end_grant(self, account):
        """The person removed Soulplex in their Hello Minds account."""
        for grant in self.grants.values():
            if grant["account"] == account:
                grant["live"] = False

    def expire_access(self):
        for token in self.access.values():
            token["until"] = 0

    async def _oauth(self, path, request):
        if request.method != "POST" or not request.headers.get("content-type", "").startswith("application/json"):
            return httpx.Response(400, json={"error": "invalid_request"})
        body = json.loads(request.content)
        if body.get("client_id") != CLIENT:
            return httpx.Response(401, json={"error": "invalid_client"})
        if path == "/v2/oauth/revoke":
            found = self.refresh_tokens.get(body.get("token"))
            if found:
                self.grants[found[0]]["live"] = False
            return httpx.Response(200, json={})
        if path != "/v2/oauth/token":
            return httpx.Response(404, json={"error": "not_found"})
        if body.get("grant_type") == "authorization_code":
            code = self.codes.pop(body.get("code"), None)
            proof = b64(hashlib.sha256(body.get("code_verifier", "").encode()).digest())
            if not code or body.get("redirect_uri") != REDIRECT or proof != code["challenge"]:
                return httpx.Response(400, json={"error": "invalid_grant"})
            grant_id = f"grant-{len(self.grants) + 1}"
            self.grants[grant_id] = {"account": code["account"], "scopes": code["scopes"], "live": True}
            return httpx.Response(200, json=self._issue(grant_id))
        if body.get("grant_type") == "refresh_token":
            self.refreshes += 1
            found = self.refresh_tokens.get(body.get("refresh_token"))
            if found and not found[1]:
                self.reuse += 1
                self.grants[found[0]]["live"] = False  # an old token came back: assume it was stolen
            if not found or not found[1] or not self.grants[found[0]]["live"]:
                return httpx.Response(400, json={"error": "invalid_grant"})
            found[1] = False
            reply = httpx.Response(200, json=self._issue(found[0]))
            if self.after_rotation:
                await self.after_rotation(request)
            return reply
        return httpx.Response(400, json={"error": "unsupported_grant_type"})

    def _account(self, request, path, method, body):
        """(account, refusal) for this call's credential."""
        bearer = request.headers.get("authorization", "")
        if not bearer:
            if path != "/v1/minds/check/name" and not request.headers.get("x-api-key"):
                return None, refuse(401, "unauthorized", "Not authenticated")
            return "builder", None
        assert not request.headers.get("x-api-key"), "a call must carry one credential, never both"
        token = self.access.get(bearer.removeprefix("Bearer "))
        if not token or token["until"] < time.time() or not self.grants[token["grant"]]["live"]:
            return None, refuse(401, "Unauthorized", "Token is not valid")
        grant = self.grants[token["grant"]]
        if path != "/v1/minds/check/name" and needed_scope(method, path, body) not in grant["scopes"]:
            return None, refuse(403, "Forbidden", "Missing scope")
        return grant["account"], None

    def transport(self):
        return httpx.MockTransport(self.handle)

    def _fp(self):
        self.counter += 1
        return f"fp-{self.counter:05d}"

    def reply_for(self, alias, text):
        if "predictions" in text:
            labels = sorted(set(re.findall(r'"id": "(q\d+)"', text)), key=lambda x: int(x[1:]))
            return json.dumps({"predictions": [{"id": label, "value": 4} for label in labels]})
        if alias.startswith("judge-"):
            return '{"score": 80}'
        if alias.startswith("date-"):
            return "I love a slow weekend with long lunches, what about you?"
        if alias.startswith("soul-"):
            return "Understood."
        return "Hello from your Mind."

    async def handle(self, request: httpx.Request):
        path = request.url.path
        method = request.method
        body = json.loads(request.content) if request.content else None
        self.calls.append((method, path, body, dict(request.url.params)))
        if self.before_call:
            await self.before_call(method, path)
        for prefix, queue in self.fail.items():
            if path.startswith(prefix) and queue:
                status, headers, payload = queue.pop(0)
                if status == "network":
                    raise httpx.ConnectError("boom", request=request)
                return httpx.Response(status, headers=headers, json=payload)
        if path.startswith("/v2/oauth/"):
            return await self._oauth(path, request)
        account, refusal = self._account(request, path, method, body)
        if refusal:
            return refusal
        self.who.append((method, path, account))
        if account == "builder":
            conversations, messages = self.conversations, self.messages
        else:
            conversations = self.member_conversations.setdefault(account, {})
            messages = self.member_messages.setdefault(account, {})
        if path == "/v1/minds/check/name":
            taken = any(m["mindName"] == request.url.params.get("name") for m in self.minds.values())
            return httpx.Response(200, json={"isAvailable": not taken})
        if path == "/v1/minds/awaken" and method == "POST":
            if body["id"] not in TYPES or any(m["mindName"] == body["mindName"] for m in self.minds.values()):
                return refuse(400, "validation", "Invalid id or name")
            mind_id = f"mind-{len(self.minds) + 1}"
            self.minds[mind_id] = {
                "mindId": mind_id,
                "mindName": body["mindName"],
                "mindEmail": f"{mind_id}@hellominds.ai",
                "isEnabled": True,
                "type": body["id"],
                "owner": account,
            }
            return httpx.Response(201, json={"mindId": mind_id, "name": body["mindName"], "email": f"{mind_id}@hellominds.ai", "isEnabled": True})
        m = re.fullmatch(r"/v1/minds/([^/]+)(/.*)?", path)
        if m and m.group(1) in self.minds and self.minds[m.group(1)].get("owner", "builder") != account:
            return refuse(404, "NotFound", "Mind not found")
        if m and m.group(1) in self.minds:
            mind = self.minds[m.group(1)]
            rest = m.group(2) or ""
            if rest == "" and method == "GET":
                return httpx.Response(200, json={"mindId": mind["mindId"], "email": mind["mindEmail"], "isEnabled": mind["isEnabled"]})
            if rest == "" and method == "PATCH":
                mind["isEnabled"] = body["isEnabled"]
                return httpx.Response(200, json={"msg": "ok", "result": None})
            if rest == "/credits":
                return httpx.Response(200, json={"mindId": mind["mindId"], "swarm": self.credits})
            if rest == "/cognition/usage-by-tool":
                return httpx.Response(200, json={"summary": [], "timeline": []})
            if rest == "/skills":
                have = self.skills.setdefault(mind["mindId"], set())
                if method == "GET":
                    return httpx.Response(200, json=[{"skillId": s, "source": "mind"} for s in sorted(have)])
                if method == "PUT":
                    have.update(body["ids"])
                else:
                    have.difference_update(body["ids"])
                return httpx.Response(200, json={"results": [{"skillId": s, "changed": True} for s in body["ids"]]})
        if path == "/v1/messaging/conversation" and method == "POST":
            if not ALIAS.fullmatch(body["alias"]):
                return refuse(400, "validation", "Invalid alias")
            if body["alias"] in conversations:
                return refuse(409, "conflict", "exists")
            if body["mindId"] in self.minds and self.minds[body["mindId"]].get("owner", "builder") != account:
                return refuse(404, "NotFound", "Mind not found")
            if account != "builder" and body["mindId"] not in self.minds:
                return refuse(404, "NotFound", "Mind not found")
            conversations[body["alias"]] = body["mindId"]
            messages.setdefault(body["alias"], [])
            return httpx.Response(200, json={"conversationId": "c-" + body["alias"], "alias": body["alias"]})
        if path == "/v1/messaging/conversations":
            return httpx.Response(200, json=[{"alias": a} for a in conversations])
        m = re.fullmatch(r"/v1/messaging/(conversations|histories)/(.+)", path)
        if m:
            kind, alias = m.groups()
            if not ALIAS.fullmatch(alias):
                return refuse(400, "validation", "Invalid alias format")
            if alias not in conversations:
                return refuse(404, "not_found", "Alias not found for this user")
            if kind == "conversations":
                people = [{"partyId": conversations[alias], "partyType": 0}, {"partyId": "steward", "partyType": 1}]
                return httpx.Response(200, json={"conversationId": "c-" + alias, "alias": alias, "participants": people})
            rows = list(reversed(messages.get(alias, [])))
            return httpx.Response(200, json=rows[: int(request.url.params.get("limit", 50))])
        if path == "/v1/messaging/message" and method == "POST":
            alias = body["alias"]
            if alias not in conversations:
                return refuse(404, "not_found", "Alias not found for this user")
            log = messages.setdefault(alias, [])
            row = {"conversationId": "c-" + alias, "status": "sent"}
            log.append({**row, "fingerprint": self._fp(), "messageText": body["messageText"], "senderType": 1, "senderId": "steward"})
            if not self.silent:
                log.append({**row, "fingerprint": self._fp(), "messageText": self.reply_for(alias, body["messageText"]), "senderType": 0, "senderId": conversations[alias]})
            return httpx.Response(200, json={"alias": alias})
        if path == "/v1/messaging/events":
            if not self.stream:
                return httpx.Response(404, json={"error": "not_found"})
            alias = request.url.params.get("alias")
            if not ALIAS.fullmatch(alias or ""):
                return refuse(400, "validation", "Invalid alias format")
            start = len(self.messages.get(alias, []))
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=self._events(alias, start))
        m = re.fullmatch(r"/v1/circles/([^/]+)", path)
        if m:
            members = self.circles.setdefault(m.group(1), set())
            if method == "POST":
                members.update(body["emails"])
            elif method == "DELETE":
                members.difference_update(body["emails"])
            return httpx.Response(200, json={"items": sorted(members)})
        return httpx.Response(404, json={"error": "not_found", "message": path})

    async def _events(self, alias, start):
        nl = "\r\n" if self.crlf else "\n"
        yield f": connected{nl}{nl}".encode()
        sent = start
        for _ in range(500):
            rows = self.messages.get(alias, [])
            while sent < len(rows):
                row = rows[sent]
                sent += 1
                data = json.dumps(row)
                # Split one event across two data lines (between JSON keys) to exercise multi-line parsing.
                head, tail = data.split(", ", 1)
                yield f"event: message{nl}data: {head},{nl}data:{tail}{nl}{nl}".encode()
            await asyncio.sleep(0.01)
