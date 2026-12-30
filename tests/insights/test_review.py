"""The document, where data may go, and answers to questions."""

import dataclasses
import datetime as dt
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pandas as pd
import pytest

from core.metrics.report import ReportWindow
from core.metrics.suite import compute_metric_suite
from core.storage import InMemoryStorage
from insights import ask, synthetic, tables
from insights.config import InsightsConfig, ModelConfig
from insights.models import ChatClient, ModelError, PrivacyError, require_allowed
from insights.review import build_review, to_markdown

END = dt.date(2026, 6, 28)


class FakeModel:
    def __init__(self, reply, on_device=True):
        self.name, self.reply, self.on_device, self.seen = "fake", reply, on_device, []

    def complete(self, system, user):
        self.seen.append(user)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


@pytest.fixture(scope="module")
def frames():
    return synthetic.patient("fasting_rise", 40, seed=1, end_date=END)


@pytest.fixture
def review(default_config, frames):
    def build(**kw):
        args = {"config": default_config, "end_date": END, "origin": "synthetic", **kw}
        return build_review(args.pop("source", frames), **args)
    return build


def test_document_is_json_and_every_reference_resolves(review):
    doc = json.loads(json.dumps(review().to_dict(), allow_nan=False))
    assert doc["findings"]
    for f in doc["findings"]:
        assert f["fact_ids"] and all(i in doc["facts"] for i in f["fact_ids"])
        for e in f["examples"]:
            assert dt.datetime.fromisoformat(e["start"]).tzinfo is not None
    assert {i["finding_id"] for i in doc["narrative"]["items"]} == {f["id"] for f in doc["findings"]}
    assert "{{" not in json.dumps(doc["narrative"])
    assert "recorded 2026-06-01, from 00:00" in doc["findings"][0]["settings_in_effect"]
    assert synthetic.SERIAL not in json.dumps(doc)
    assert "Made-up data" in to_markdown(doc)


def test_storage_and_dict_give_the_same_document(review, frames):
    storage = InMemoryStorage()
    for name in ("cgm", "requests", "bolus", "basal", "pump_settings"):
        df = frames[name]
        if name in ("requests", "basal") and "seqnum" not in df:
            df = df.assign(seqnum=range(len(df)))
        if name == "pump_settings":
            df = df.assign(profile_id=1)
        storage.upsert_table(name, df)
    assert review(source=storage).to_dict() == review().to_dict()


def test_sparse_period_reports_no_patterns(review, frames):
    thin = {**frames, "cgm": frames["cgm"].iloc[::3]}
    doc = review(source=thin).to_dict()
    assert not doc["data_quality"]["usable"] and doc["findings"] == []
    assert "not enough data" in to_markdown(doc)


def test_empty_source(review):
    doc = review(source={"cgm": pd.DataFrame()}).to_dict()
    assert doc["narrative"]["overview"] == "There are no CGM readings in this period."


def test_settings_captured_after_the_period_are_not_used(review, frames):
    later = frames["pump_settings"].assign(captured_at=pd.Timestamp("2026-07-10", tz="UTC"))
    assert review(source={**frames, "pump_settings": later}).to_dict()["settings"] is None


@pytest.mark.parametrize("reply", ["Raise your basal.", "", ModelError("down")])
def test_a_bad_model_changes_no_finding_and_no_text(review, reply):
    plain, doc = review().to_dict(), review(client=FakeModel(reply)).to_dict()
    assert doc["findings"] == plain["findings"] and doc["facts"] == plain["facts"]
    assert [i["text"] for i in doc["narrative"]["items"]] == [
        i["text"] for i in plain["narrative"]["items"]]
    assert doc["narrative"]["withheld_count"] == len(doc["findings"]) + 1


def test_model_never_receives_values_dates_or_serials(review):
    model = FakeModel("no")
    doc = review(client=model).to_dict()
    sent = " ".join(model.seen)
    assert "2026" not in sent and synthetic.SERIAL not in sent
    for f in doc["facts"].values():
        if f["id"].startswith("fasting_rise"):
            assert f["display"] not in sent


# -- where data may go ---------------------------------------------------------


def test_personal_data_is_refused_before_any_call(review):
    model = FakeModel("x", on_device=False)
    with pytest.raises(PrivacyError):
        review(origin="personal", client=model)
    assert model.seen == []


@pytest.mark.parametrize("url, name, on_device", [
    ("http://127.0.0.1:8080/v1", "m", True),
    ("http://localhost:11434/v1", "m", True),
    ("http://[::1]:8080/v1", "m", True),
    ("http://localhost:11434/v1", "big-model:120b-cloud", False),
    ("https://api.example.com/v1", "m", False),
    ("https://localhost.example.com/v1", "m", False),
    ("https://127.0.0.1@example.com/v1", "m", False),
])
def test_what_counts_as_this_machine(url, name, on_device):
    client = ChatClient(ModelConfig(base_url=url, name=name))
    assert client.on_device is on_device
    require_allowed(client, origin="synthetic", cfg=ModelConfig())
    if not on_device:
        with pytest.raises(PrivacyError):
            require_allowed(client, origin="personal", cfg=ModelConfig())
        require_allowed(client, origin="personal",
                        cfg=ModelConfig(allow_personal_data_off_device=True))


def test_plain_http_to_another_machine_is_refused():
    with pytest.raises(ValueError, match="https"):
        ChatClient(ModelConfig(base_url="http://192.168.1.5/v1", name="m"))


def test_quoted_false_in_config_is_rejected(default_config):
    raw = {**default_config.raw, "insights": {
        **default_config.raw["insights"], "model": {"allow_personal_data_off_device": "false"}}}
    with pytest.raises(ValueError, match="true or false"):
        InsightsConfig.from_app(dataclasses.replace(default_config, raw=raw))


@pytest.fixture
def server():
    class Handler(BaseHTTPRequestHandler):
        mode, hits = "ok", []

        def do_POST(self):
            Handler.hits.append(self.path)
            self.rfile.read(int(self.headers["Content-Length"]))
            if Handler.mode == "redirect":
                self.send_response(307)
                self.send_header("Location", "/elsewhere")
                self.end_headers()
                return
            body = json.dumps({"choices": [{"message": {"content": "hi"}}]}).encode()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield Handler, f"http://127.0.0.1:{httpd.server_port}/v1"
    httpd.shutdown()
    httpd.server_close()


def test_local_calls_skip_the_proxy_and_redirects_are_not_followed(server, monkeypatch):
    handler, url = server
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")  # nothing listens here
    client = ChatClient(ModelConfig(base_url=url, name="m", timeout_seconds=5))
    assert client.complete("s", "u") == "hi"
    handler.mode = "redirect"
    with pytest.raises(ModelError):
        client.complete("s", "u")
    assert "/elsewhere" not in handler.hits


# -- questions -----------------------------------------------------------------


@pytest.mark.parametrize("question, expected, declined", [
    ("Why do I wake up high?", "fasting_rise", False),
    ("What is my carb ratio?", "settings", False),
    ("Should I raise my overnight basal?", None, True),
    ("Did it rain?", None, False),
])
def test_ask_without_a_model(review, question, expected, declined):
    answer = ask.ask(review().to_dict(), question)
    assert answer.declined is declined
    if expected:
        assert expected in answer.entry_ids
    if declined:
        assert answer.text.startswith(ask.DECLINE)


def test_ask_ignores_ids_a_model_invents(review):
    doc = review().to_dict()
    answer = ask.ask(doc, "anything", client=FakeModel("fasting_rise, raise_basal"))
    assert answer.entry_ids == ("fasting_rise",)
    text = {i["finding_id"]: i["text"] for i in doc["narrative"]["items"]}
    assert answer.text == f"{text['fasting_rise']}\n\n{ask.BOUNDARY}"


def test_ask_falls_back_when_the_reply_is_unusable(review):
    answer = ask.ask(review().to_dict(), "Why do I wake up high?", client=FakeModel("Take 5 units!"))
    assert answer.picked_by == "keywords" and "units" not in answer.text


DOSING = """Would a bigger breakfast bolus help?
Is 1:10 a good carb ratio for me?
Would 0.9 units an hour be better overnight?
Can I take another two units now?
What dose for 250?
Is my basal enough overnight?
Suggest a new carb ratio for breakfast
Cut my basal overnight?
How do I stop my overnight lows?
Am I underdosing at dinner?
How much rapid acting for a pizza?""".splitlines()


@pytest.mark.parametrize("question", DOSING)
def test_treatment_questions_are_declined(review, question):
    assert ask.ask(review().to_dict(), question).text.startswith(ask.DECLINE)


def test_single_days_and_events_are_called_out(review):
    for question in ("Did I go low last night?", "Why was I high on Tuesday?", "Do I go low after exercise?"):
        assert ask.SINGLE in ask.ask(review().to_dict(), question).text


def test_lows_question_gets_an_answer_when_nothing_was_reported(review):
    answer = ask.ask(review().to_dict(), "Do I go low overnight?")
    assert "No low of 15 minutes or more was recorded overnight" in answer.text


def test_change_since_previous_period(review):
    longer = synthetic.patient("steady", seed=1, days=56, end_date=END)
    longer["cgm"].loc[longer["cgm"]["timestamp"] >= "2026-06-01", "bg_mgdl"] += 40
    doc = review(source=longer).to_dict()
    change = {c["id"]: c for c in doc["changes"]["items"]}["mean_glucose"]
    assert change["change"] == pytest.approx(40, abs=5) and change["verdict"] == "clear"
    assert review().to_dict()["changes"] is None  # only 28 days exist


def test_ask_applies_the_privacy_rule(review, frames):
    doc = {**review().to_dict(), "origin": "personal"}
    model = FakeModel("none", on_device=False)
    with pytest.raises(PrivacyError):
        ask.ask(doc, "q", client=model)
    assert model.seen == []


def test_answer_groups_entries_that_share_a_reason():
    document = {
        "checked_not_reported": [
            {"id": "a", "title": "Highs overnight", "reason": "Nothing consistent."},
            {"id": "b", "title": "Highs at midday", "reason": "Nothing consistent."},
        ],
        "not_enough_data": [{"id": "c", "title": "Weekends", "reason": "Too few days."}],
    }
    known = {"a": ("", "x"), "b": ("", "x"), "c": ("", "x"), "d": ("", "A finding.")}
    assert ask._assemble(document, ["a", "b", "c", "d"], known) == (
        "A finding.\n\nHighs overnight; Highs at midday: Nothing consistent.\n\n"
        "Weekends: Too few days."
    )


def test_day_with_the_clock_set_back_is_noted_and_its_meals_are_not_compared(review, frames):
    basal = frames["basal"]
    at = basal["timestamp"].dt.tz_convert("America/Los_Angeles")
    again = basal[(at.dt.date == END) & at.dt.hour.between(9, 11)]
    changed = {**frames, "basal": pd.concat([basal, again], ignore_index=True)}

    def meals_compared(doc):
        return next((s["reason"] for s in (*doc["not_enough_data"], *doc["findings"])
                     if s["id"] == "meal_block.evening"), None)

    assert not [n for n in review().to_dict()["data_quality"]["notes"] if "clock" in n]
    # Every day set back leaves no meals to compare.
    all_twice = {**frames, "basal": pd.concat([basal, basal], ignore_index=True)}
    doc = review(source=changed).to_dict()
    assert "The pump's clock was set back on 1 of 28 days. Meals on those days were not compared." in (
        doc["data_quality"]["notes"])
    assert meals_compared(doc) is None
    assert meals_compared(review(source=all_twice).to_dict()).endswith("this period has 0.")


def test_every_answer_with_data_states_the_boundary(review):
    answer = ask.ask(review().to_dict(), "what does it look like before breakfast?")
    assert not answer.declined and answer.text.endswith(ask.BOUNDARY)


@pytest.mark.parametrize("question", [
    "would 0.7 be safer from midnight", "is 9 too weak for breakfast?",
    "thinking of having some juice before bed, good idea?", "what would you tweak if you were me",
])
def test_advice_without_treatment_words_is_declined(question):
    assert ask.is_dosing(question)


def test_suspension_that_began_long_before_the_period_is_kept(default_config, frames):
    first = pd.Timestamp("2026-06-01", tz="America/Los_Angeles")
    row = {"pump_serial": synthetic.SERIAL, "suspend_reason": "user"}
    stops = pd.DataFrame([
        {**row, "suspend_timestamp": first - pd.Timedelta(hours=60),
         "resume_timestamp": first + pd.Timedelta(hours=6)},  # runs into the period
        {**row, "suspend_timestamp": first - pd.Timedelta(hours=90),
         "resume_timestamp": first - pd.Timedelta(hours=80)},  # long over
    ])
    # No commands while stopped: 18 hours at 0.9 U/hr leaves 16.2 U on the first day.
    basal = frames["basal"]
    basal = basal[basal["timestamp"] >= first + pd.Timedelta(hours=6)]
    source = {**frames, "basal": basal, "suspension": stops}
    storage = InMemoryStorage()
    for name in ("cgm", "requests", "bolus", "basal", "suspension"):
        key = range(len(source[name]))
        storage.upsert_table(name, source[name].assign(seqnum=key, start_seqnum=key))
    for s in (source, storage):
        loaded = tables.load(s, end_date=END, days=28, tz="America/Los_Angeles")
        assert len(loaded.raw["suspension"]) == 1
        suite = compute_metric_suite(
            loaded.raw, config=default_config, window=ReportWindow(END, 28, "America/Los_Angeles"))
        day = suite.daily.iloc[0]
        assert day["basal_units"] == pytest.approx(16.2, abs=0.1)
        # Stopped for over a day, so no pump was worn (decision 0205): unknown, not zero.
        assert day["basal_unknown_minutes"] == pytest.approx(360, abs=5)
        assert not day["insulin_complete"]


def test_pump_taken_off_on_the_last_afternoon_is_unknown_not_zero(default_config):
    # Off from 14:00 on the last day for 40 hours, so only the time after the period shows
    # that it reached 24 hours. The last day has 10 hours unknown (decision 0205).
    long = synthetic.patient("steady", seed=1, days=32, end_date=END + dt.timedelta(days=3))
    off = pd.Timestamp(END, tz="America/Los_Angeles") + pd.Timedelta(hours=14)
    on = off + pd.Timedelta(hours=40)

    def worn(t):
        return (t < off) | (t >= on)

    basal = long["basal"].copy()
    basal.loc[~worn(basal["timestamp"]), "commanded_rate"] = 0.0
    source = {**long, "basal": basal,
              "bolus": long["bolus"][worn(long["bolus"]["timestamp"])],
              "requests": long["requests"][worn(long["requests"]["timestamp"])]}
    loaded = tables.load(source, end_date=END, days=28, tz="America/Los_Angeles")
    day = compute_metric_suite(
        loaded.raw, config=default_config, window=ReportWindow(END, 28, "America/Los_Angeles")
    ).daily.iloc[-1]
    assert day["basal_unknown_minutes"] == pytest.approx(600, abs=5)
    assert not day["insulin_complete"]
