import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

from datetime import datetime, timezone

from app.config import Settings
from app.db import Database
from app.main import State, create_app, handle_comment, handle_postback
from app.matcher import contains_keyword
from app.meta import MetaError
from app.posts import PostConfig, split_message
from app.webhook import Comment, Postback, parse_comments, parse_postbacks, valid_signature

SECRET = "segredo-teste"


class FakeMeta:
    def __init__(self, fail_dm=False, follows=True):
        self.dms, self.replies, self.fail_dm = [], [], fail_dm
        self.gates, self.buttons, self.texts, self.follows = [], [], [], follows
        self.timestamps, self.fail_ts = {}, False

    def private_reply_buttons(self, cid, text, buttons):
        if self.fail_dm:
            raise MetaError("boom")
        self.gates.append((cid, text, buttons))

    def send_buttons(self, uid, text, buttons):
        self.buttons.append((uid, text, buttons))

    def send_text(self, uid, text):
        self.texts.append((uid, text))

    def follows_business(self, uid):
        return self.follows

    def media_timestamp(self, media_id):
        if self.fail_ts:
            raise MetaError("ts")
        return self.timestamps[media_id]

    def private_reply(self, cid, text):
        if self.fail_dm:
            raise MetaError("boom")
        self.dms.append((cid, text))

    def reply_to_comment(self, cid, text):
        self.replies.append((cid, text))


POST = PostConfig("p", "M1", "skills", "Te mandei na DM ✓", links=["a: https://a", "b: https://b"], dm_text="Oi\n{links}")


def make_state(fake=None):
    s = Settings("IG", "tok", SECRET, "vt")
    return State(s, Database(":memory:"), fake or FakeMeta(), {"M1": POST})


def comment(cid="c1", user="u1", text="SKILLS", media="M1", reply=False):
    return Comment(cid, media, user, "fulano", text, reply)


@pytest.mark.parametrize("text", ["SKILLS", "skills", "Skills!", "quero as SKÍLLS"])
def test_keyword_variants(text):
    assert contains_keyword(text, "skills")


def test_keyword_negative():
    assert not contains_keyword("top demais", "skills")


def test_dm_then_public_reply_and_dedupe():
    st = make_state()
    handle_comment(comment("c1"), st)
    handle_comment(comment("c2"), st)  # mesma pessoa, mesmo post
    assert len(st.meta.dms) == 1 and len(st.meta.replies) == 1
    assert "1. a: https://a" in st.meta.dms[0][1]


def test_ignores_own_account_replies_and_other_posts():
    st = make_state()
    handle_comment(comment(user="IG"), st)
    handle_comment(comment("c3", reply=True), st)
    handle_comment(comment("c4", media="OUTRO"), st)
    assert st.meta.dms == []


def test_failure_marks_error_and_allows_retry():
    fake = FakeMeta(fail_dm=True)
    st = make_state(fake)
    handle_comment(comment("c1"), st)
    assert st.db.status_of("c1") == "error" and fake.replies == []
    fake.fail_dm = False
    handle_comment(comment("c2"), st)
    assert st.db.status_of("c2") == "sent"


def test_signature():
    body = b'{"a":1}'
    good = "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    assert valid_signature(body, good, SECRET)
    assert not valid_signature(body, "sha256=00", SECRET)
    assert not valid_signature(body, None, SECRET)
    assert not valid_signature(body, good, "")


def test_parse_both_formats():
    v = {"comment_id": "c1", "from": {"id": "u", "username": "x"}, "media": {"id": "M1"}, "text": "skills"}
    a = {"entry": [{"changes": [{"field": "comments", "value": v}]}]}
    b = {"entry": [{"value": {**v, "id": "c1"}}]}
    assert parse_comments(a)[0].comment_id == "c1"
    assert parse_comments(b)[0].media_id == "M1"


def test_endpoints():
    st = make_state()
    client = TestClient(create_app(st))
    assert client.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "vt", "hub.challenge": "123"}).text == "123"
    assert client.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "x", "hub.challenge": "1"}).status_code == 403
    payload = {"entry": [{"changes": [{"field": "comments", "value": {
        "comment_id": "c9", "from": {"id": "u9", "username": "z"}, "media": {"id": "M1"}, "text": "Skills"}}]}]}
    raw = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()
    assert client.post("/webhook", content=raw, headers={"X-Hub-Signature-256": "sha256=bad"}).status_code == 403
    assert client.post("/webhook", content=raw, headers={"X-Hub-Signature-256": sig}).status_code == 200
    assert len(st.meta.dms) == 1


GATED = PostConfig("g", "M1", "skills", "Te mandei na DM ✓", ["A: https://a", "B: https://b", "C: https://c", "D: https://d"],
                   gate=True, account="igorswrv", links_mode="buttons")


def gated_state(fake):
    st = make_state(fake)
    st.posts = {"M1": GATED}
    return st


def test_gate_sends_only_button_first():
    fake = FakeMeta()
    st = gated_state(fake)
    handle_comment(comment("c1"), st)
    assert len(fake.gates) == 1 and fake.dms == [] and len(fake.replies) == 1
    assert fake.gates[0][2][0] == {"type": "postback", "title": "➡️ CLICA AQUI ⬅️", "payload": "get:M1"}


def test_postback_follower_gets_links_in_groups_of_three():
    fake = FakeMeta(follows=True)
    st = gated_state(fake)
    handle_comment(comment("c1"), st)
    handle_postback(Postback("u1", "get:M1", "x"), st)
    assert [len(b[2]) for b in fake.buttons] == [3, 1]
    assert st.db.lookup("M1", "u1")[2] == "delivered"
    handle_postback(Postback("u1", "chk:M1", "x"), st)  # toque repetido não reenvia
    assert len(fake.buttons) == 2


def test_postback_non_follower_gets_follow_prompt_then_links_after_following():
    fake = FakeMeta(follows=False)
    st = gated_state(fake)
    handle_comment(comment("c1"), st)
    handle_postback(Postback("u1", "get:M1", "x"), st)
    assert len(fake.buttons) == 1 and "igorswrv" in fake.buttons[0][1]
    assert fake.buttons[0][2][1]["url"] == "https://instagram.com/igorswrv"
    assert st.db.lookup("M1", "u1")[2] == "gate_sent"
    fake.follows = True
    handle_postback(Postback("u1", "chk:M1", "x"), st)
    assert st.db.lookup("M1", "u1")[2] == "delivered"


def test_postback_from_stranger_or_bad_payload_is_ignored():
    fake = FakeMeta()
    st = gated_state(fake)
    handle_postback(Postback("nobody", "get:M1", "x"), st)
    handle_postback(Postback("u1", "lixo", "x"), st)
    assert fake.buttons == [] and fake.texts == []


def test_parse_postbacks():
    p = {"entry": [{"messaging": [{"sender": {"id": "U"}, "postback": {"payload": "get:M1", "title": "t"}}]}]}
    assert parse_postbacks(p) == [Postback("U", "get:M1", "t")]


def test_text_mode_sends_all_links_in_one_message():
    fake = FakeMeta(follows=True)
    st = gated_state(fake)
    st.posts = {"M1": PostConfig("g", "M1", "skills", "ok", ["A: https://a", "B: https://b", "C: https://c",
                                                           "D: https://d", "E: https://e"], gate=True, account="x")}
    handle_comment(comment("c1"), st)
    handle_postback(Postback("u1", "get:M1", "x"), st)
    assert fake.buttons == [] and len(fake.texts) == 1
    msg = fake.texts[0][1]
    assert all(f"https://{c}" in msg for c in "abcde") and len(msg.encode()) < 1000


def cutoff_state(fake):
    st = make_state(fake)
    st.posts = {"*": PostConfig("novo", "*", "skills", "ok", ["A: https://a"], gate=True, account="x",
                                only_posts_after="2026-11-24T08:30:00-03:00")}
    return st


def test_cutoff_old_post_ignored_new_post_served():
    fake = FakeMeta()
    fake.timestamps = {
        "OLD": datetime(2026, 11, 24, 1, 29, tzinfo=timezone.utc),   # 22:29 do dia 23, antes do corte
        "NEW": datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc),   # 09:00 em Brasília, depois do corte
    }
    st = cutoff_state(fake)
    handle_comment(comment("c1", media="OLD"), st)
    assert fake.gates == []
    handle_comment(comment("c2", media="NEW"), st)
    assert len(fake.gates) == 1
    assert fake.gates[0][2][0]["payload"] == "get:NEW"


def test_cutoff_fails_closed_when_timestamp_unavailable():
    fake = FakeMeta()
    fake.fail_ts = True
    st = cutoff_state(fake)
    handle_comment(comment("c1", media="NEW"), st)
    assert fake.gates == []


LONG = "\n\n".join(f"{i}. Item {i}\nhttps://github.com/x/{'y' * 100}{i}" for i in range(1, 10))


def test_split_message_respects_limit_and_keeps_text():
    chunks = split_message(LONG)
    assert len(chunks) > 1 and all(len(c.encode()) <= 900 for c in chunks)
    assert "\n\n".join(chunks) == LONG


def test_final_message_sent_verbatim_in_chunks():
    fake = FakeMeta(follows=True)
    st = make_state(fake)
    st.posts = {"M1": PostConfig("g", "M1", "skills", "ok", gate=True, account="x", final_message=LONG)}
    handle_comment(comment("c1"), st)
    handle_postback(Postback("u1", "get:M1", "x"), st)
    assert len(fake.texts) > 1 and all(len(t[1].encode()) <= 1000 for t in fake.texts)
    assert "\n\n".join(t[1] for t in fake.texts) == LONG
