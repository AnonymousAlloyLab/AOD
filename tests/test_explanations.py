"""Exercise the BYOK adapters entirely offline with synthetic replies and keys."""

from http.client import HTTPException
import json
import unittest
from unittest.mock import patch

from explanations import ExplanationError, MODELS, explain, preview


OPENAI = "gpt-6.1-terra"
GEMINI = "gemini-3.5-flash-lite"
PLACEHOLDER = "offline-test-placeholder"
OPENAI_KEY = "sk-" + PLACEHOLDER
GEMINI_KEY = "AIza" + PLACEHOLDER
WORLD = {"frames": [{"frame": 1, "sets": {"File": {"members": ["File$0", "File$1"]}},
                     "fields": {"File.link": {"tuples": [["File$0", "File$1"]]}}}]}
QUESTION = {"kind": "question", "prompt": "Trace each link → another file.", "instance": WORLD}
HINT = {"scene": "Where do the links lead?", "details": "File$0 links to File$1.",
        "check": "Which file would you reach next?"}


def openai(text):
    return {"status": "completed", "output": [
        {"type": "reasoning", "summary": [{"text": PLACEHOLDER}]},
        {"type": "message", "content": [{"type": "output_text", "text": text}]},
    ]}


def gemini(text):
    return {"candidates": [{"finishReason": "STOP", "content": {"parts": [
        {"thought": True, "text": PLACEHOLDER}, {"text": text},
    ]}}]}


class ExplanationTests(unittest.TestCase):
    def setUp(self):
        transport = patch("explanations.http.client.HTTPSConnection")
        self.addCleanup(transport.stop)
        self.https = transport.start()
        self.connection = self.https.return_value
        self.response = self.connection.getresponse.return_value
        self.response.status = 200

    def reply(self, obj):
        self.response.read.return_value = json.dumps(obj).encode()

    def rejected(self, status=502, model=OPENAI, key=OPENAI_KEY, evidence=QUESTION):
        with self.assertRaises(ExplanationError) as caught:
            explain(evidence, model, key)
        self.assertEqual(caught.exception.status, status)
        self.assertNotIn(PLACEHOLDER, str(caught.exception))

    def request(self, host, path, auth):
        self.https.assert_called_once()
        self.assertEqual(self.https.call_args.args, (host,))
        self.assertGreater(self.https.call_args.kwargs["timeout"], 0)
        self.connection.request.assert_called_once()
        method, endpoint, body, headers = self.connection.request.call_args.args
        self.assertEqual((method, endpoint), ("POST", path))
        self.assertEqual(headers, {"Content-Type": "application/json", **auth})
        self.assertNotIn(PLACEHOLDER.encode(), body)
        self.connection.close.assert_called_once()
        return json.loads(body)

    def check_schema(self, schema):
        self.assertEqual(schema["type"], "object")
        self.assertIs(schema["additionalProperties"], False)
        self.assertCountEqual(schema["required"], HINT)
        self.assertEqual(schema["properties"], {k: {"type": "string"} for k in HINT})

    def test_preview_and_openai_request_match(self):
        data = preview(QUESTION)
        self.https.assert_not_called()
        self.assertCountEqual([m["id"] for m in data["models"]], MODELS)
        self.assertNotIn(PLACEHOLDER, json.dumps(data))
        self.reply(openai(json.dumps(HINT)))
        self.assertEqual(explain(QUESTION, OPENAI, OPENAI_KEY), {"model": OPENAI, "explanation": HINT})
        body = self.request("api.openai.com", "/v1/responses", {"Authorization": "Bearer " + OPENAI_KEY})
        self.assertEqual(body["model"], OPENAI)
        self.assertIs(body["store"], False)
        self.assertEqual(json.loads(body["input"]), data["evidence"])
        self.assertEqual(body["instructions"], data["instructions"])
        self.assertNotIn("referenceAccepts", body["instructions"])
        fmt = body["text"]["format"]
        self.assertEqual(fmt["type"], "json_schema")
        self.assertIs(fmt["strict"], True)
        self.check_schema(fmt["schema"])

    def test_gemini_pair_can_explain_original_verdict(self):
        pair = {"kind": "pair", "original": dict(WORLD, referenceAccepts=False, studentAccepts=True),
                "edited": WORLD}
        result = dict(HINT, details="The submission accepts this original. The exercise rejects it.")
        self.reply(gemini(json.dumps(result)))
        self.assertEqual(explain(pair, GEMINI, GEMINI_KEY), {"model": GEMINI, "explanation": result})
        body = self.request("generativelanguage.googleapis.com",
                            "/v1beta/models/" + GEMINI + ":generateContent", {"x-goog-api-key": GEMINI_KEY})
        self.assertEqual(body["systemInstruction"]["parts"][0]["text"], preview(pair)["instructions"])
        self.assertEqual(json.loads(body["contents"][0]["parts"][0]["text"]), pair)
        config = body["generationConfig"]
        self.assertEqual(config["responseMimeType"], "application/json")
        self.check_schema(config["responseJsonSchema"])

    def test_invalid_credentials_or_model_fail_before_transport(self):
        for model, key in [(OPENAI, GEMINI_KEY), (GEMINI, OPENAI_KEY), (OPENAI, None),
                           (OPENAI, OPENAI_KEY + "\r\nExtra: unsafe"), (OPENAI, OPENAI_KEY * 30),
                           (GEMINI, ""), ("https://example.invalid/" + PLACEHOLDER, OPENAI_KEY),
                           (GEMINI + "/custom", GEMINI_KEY), ([], OPENAI_KEY)]:
            with self.subTest(model=model):
                self.rejected(400, model, key)
        self.https.assert_not_called()

    def test_provider_errors_and_redirects_are_never_relayed_or_followed(self):
        self.response.getheader.return_value = "https://example.invalid/" + PLACEHOLDER
        self.reply({"error": {"message": OPENAI_KEY}})
        for code, status in [(301, 502), (302, 502), (307, 502), (308, 502), (401, 403),
                             (403, 403), (429, 429), (500, 502)]:
            with self.subTest(code=code):
                self.https.reset_mock()
                self.response.status = code
                self.rejected(status)
                self.https.assert_called_once()
                self.connection.request.assert_called_once()
                self.connection.close.assert_called_once()
                self.response.read.assert_not_called()

    def test_transport_failure_redaction(self):
        for error in (TimeoutError, OSError, HTTPException):
            with self.subTest(error=error):
                self.https.reset_mock()
                self.connection.getresponse.side_effect = error(OPENAI_KEY)
                self.rejected()
                self.connection.close.assert_called_once()

    def test_no_partial_or_refused_answers(self):
        incomplete = openai(json.dumps(HINT))
        incomplete["status"] = "incomplete"
        refusal = openai("")
        refusal["output"][1]["content"] = [{"type": "refusal", "refusal": OPENAI_KEY}]
        for value in [incomplete, refusal, {"error": OPENAI_KEY}, None]:
            self.reply(value)
            self.rejected()
        truncated = gemini(json.dumps(HINT))
        truncated["candidates"][0]["finishReason"] = "MAX_TOKENS"
        for value in [truncated, {"candidates": []}, {"promptFeedback": {"blockReason": "SAFETY"}}]:
            self.reply(value)
            self.rejected(model=GEMINI, key=GEMINI_KEY)

    def test_validate_response_before_display(self):
        self.response.read.return_value = OPENAI_KEY.encode()
        self.rejected()
        for obj in [[], {"scene": "Missing other fields"}, dict(HINT, answer=True),
                    dict(HINT, scene=None), dict(HINT, scene="  "), dict(HINT, details="a" * 601),
                    dict(HINT, details="Echo " + OPENAI_KEY)]:
            self.reply(openai(json.dumps(obj)))
            self.rejected()

    def test_unknown_atoms_and_internal_field_names_are_not_displayed(self):
        for detail in ["Follow File$23.", "Is Person$1 a teacher?", "Look at studentAccepts.",
                       "Check the referenceAccepts field.", "See observedFrame."]:
            with self.subTest(detail=detail):
                self.reply(openai(json.dumps(dict(HINT, details=detail))))
                self.rejected()

    def test_neutral_negative_observation_and_gemini_auth_key(self):
        hint = dict(HINT, details="File$1 has no outgoing links.")
        self.reply(gemini(json.dumps(hint)))
        out = explain(dict(QUESTION, kind="witness"), GEMINI, "AQ." + PLACEHOLDER)
        self.assertEqual(out, {"model": GEMINI, "explanation": hint})

    def test_question_and_witness_reject_explicit_verdicts_in_every_field(self):
        for kind in ("question", "witness"):
            evidence = dict(QUESTION, kind=kind)
            for field, text in [("scene", "Yes."), ("details", "The rule ACCEPTS it."),
                                ("check", "Would you reject this?"), ("scene", "It is invalid."),
                                ("details", "This violates the rule."), ("check", "Choose a file."),
                                ("scene", "No."), ("details", "No, because of File$1."),
                                ("details", "The answer is false."), ("scene", "It is TRUE."),
                                ("scene", "The rule is satisfied."), ("details", "The rule is violated."),
                                ("details", "It would pass."), ("details", "It would fail.")]:
                with self.subTest(kind=kind, text=text):
                    self.reply(gemini(json.dumps(dict(HINT, **{field: text}))))
                    self.rejected(model=GEMINI, key=GEMINI_KEY, evidence=evidence)
