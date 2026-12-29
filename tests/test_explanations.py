"""Exercise the explanation adapters offline with synthetic replies and keys."""

from http.client import HTTPException
import json
import unittest
from unittest.mock import patch

from explanations import ExplanationError, MODELS, _request, explain, explain_model, instructions, preview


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
EDGE = {"part": "details", "phrase": "links to", "world": "instance", "frame": 1,
        "relation": "File.link", "row": ["File$0", "File$1"]}
ATOM = dict(EDGE, phrase="File$0", relation="", row=["File$0"])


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
        self.assertCountEqual(schema["required"], [*HINT, "links"])
        fields = schema["properties"]
        self.assertCountEqual(fields, schema["required"])
        for name in HINT:
            self.assertEqual(fields[name], {"type": "string"})
        self.assertEqual(fields["links"]["type"], "array")
        item = fields["links"]["items"]
        self.assertEqual(item["type"], "object")
        self.assertIs(item["additionalProperties"], False)
        self.assertCountEqual(item["required"], EDGE)
        self.assertCountEqual(item["properties"], EDGE)
        self.assertCountEqual(item["properties"]["part"]["enum"], HINT)
        self.assertCountEqual(item["properties"]["world"]["enum"], ["original", "edited", "instance"])
        self.assertEqual(item["properties"]["frame"]["type"], "integer")
        self.assertEqual(item["properties"]["row"], {"type": "array", "items": {"type": "string"}})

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

    def test_anthropic_messages_use_structured_output_and_only_return_verified_text(self):
        text = json.dumps(dict(HINT, links=[EDGE, dict(EDGE, row=[])]))
        self.reply({"stop_reason": "end_turn", "content": [
            {"type": "thinking", "thinking": PLACEHOLDER}, {"type": "text", "text": text}]})
        actual = explain_model(QUESTION, "tutor", PLACEHOLDER, protocol="anthropic", upstream="claude-haiku-5-5")
        self.assertEqual(actual, {"model": "tutor", "explanation": HINT, "links": [EDGE]})
        body = self.request("api.anthropic.com", "/v1/messages",
                            {"x-api-key": PLACEHOLDER, "anthropic-version": "2026-10-21"})
        self.assertEqual(body["model"], "claude-haiku-5-5")
        self.assertEqual(body["system"], instructions("question", "anthropic"))
        self.assertEqual(json.loads(body["messages"][0]["content"]), QUESTION)
        self.assertEqual(body["output_config"]["format"]["type"], "json_schema")
        self.check_schema(body["output_config"]["format"]["schema"])

    def test_reasoning_controls_follow_the_upstream_model(self):
        for model, effort in [("gpt-6.3-astra", "low"), ("gpt-5.5-pro", "medium"),
                              ("future-model", None)]:
            with self.subTest(model=model):
                body = _request("openai", model, PLACEHOLDER, QUESTION, None)[3]
                self.assertEqual(body.get("reasoning"), {"effort": effort} if effort else None)
        for model, level in [("gemini-3.6-flash", "minimal"), ("gemini-3.8-flash", "low"),
                             ("gemini-4-carbon", "low"), ("gemini-4-neon", "low"),
                             ("gemini-4-hydrogen", "low"), ("future-model", None)]:
            with self.subTest(model=model):
                body = _request("gemini", model, PLACEHOLDER, QUESTION, None)[3]
                self.assertEqual(body["generationConfig"].get("thinkingConfig"),
                                 {"thinkingLevel": level} if level else None)
        self.https.assert_not_called()

    def test_compatible_chat_completion_uses_server_route_and_json_instructions(self):
        for host, prefix, model in [("api.deepseek.com", "", "deepseek-flash"),
                                    ("api.moonshot.ai", "/v1", "kimi-k3.1-pro"),
                                    ("api.moonshot.ai", "/v1", "kimi-k3.2-flash"),
                                    ("api.moonshot.ai", "/v1", "kimi-k2.6"),
                                    ("example.invalid", "/v1", "kimi-k3.1-pro"),
                                    ("example.invalid:9443", "/openai/v1", "group/model")]:
            with self.subTest(host=host, model=model):
                self.https.reset_mock()
                self.reply({"choices": [{"finish_reason": "stop", "message": {
                    "content": json.dumps(dict(HINT, links=[EDGE])), "reasoning_content": PLACEHOLDER}}]})
                actual = explain_model(QUESTION, "tutor", PLACEHOLDER, protocol="compatible",
                                       upstream=model, base_url="https://" + host + prefix)
                self.assertEqual(actual, {"model": "tutor", "explanation": HINT, "links": [EDGE]})
                body = self.request(host, prefix + "/chat/completions", {"Authorization": "Bearer " + PLACEHOLDER})
                self.assertEqual(body["model"], model)
                self.assertEqual(body["response_format"], {"type": "json_object"})
                self.assertEqual(body.get("thinking"), {"type": "disabled"} if host == "api.deepseek.com" else None)
                if host == "api.moonshot.ai":
                    self.assertEqual(body.get("reasoning_effort"), "low" if model.startswith("kimi-k3") else None)
                    self.assertEqual(body["max_completion_tokens"], 1400)
                    self.assertNotIn("max_tokens", body)
                else:
                    self.assertNotIn("reasoning_effort", body)
                    self.assertNotIn("max_completion_tokens", body)
                    self.assertEqual(body["max_tokens"], 1400)
                system, user = body["messages"]
                self.assertEqual(system, {"role": "system", "content": instructions("question", "compatible")})
                self.assertIn('"links"', system["content"])
                self.assertEqual(user["role"], "user")
                self.assertEqual(json.loads(user["content"]), QUESTION)

    def test_configured_provider_fails_before_transport_for_invalid_inputs(self):
        for params in [dict(key=key, protocol="anthropic") for key in
                       (None, "", "bad key", "x" * 4097, "key\n", "key\x7f", "key\u200b")] + [
            dict(key=PLACEHOLDER, protocol="unlisted"),
            dict(key=PLACEHOLDER, protocol="compatible", base_url="http://example.invalid/v1"),
            dict(key=PLACEHOLDER, protocol="compatible", base_url="https://u:p@example.invalid/v1"),
            dict(key=PLACEHOLDER, protocol="compatible", base_url="https://example.invalid/?key=x"),
        ]:
            with self.subTest(params=params), self.assertRaises(ExplanationError) as caught:
                explain_model(QUESTION, "tutor", upstream="tutor", **params)
            self.assertEqual(caught.exception.status, 400)
        self.https.assert_not_called()

    def test_new_adapters_reject_partial_refused_and_unsafe_answers(self):
        text = json.dumps(HINT)
        for protocol, response in [
            ("anthropic", {"stop_reason": "max_tokens", "content": [{"type": "text", "text": text}]}),
            ("anthropic", {"stop_reason": "refusal", "content": [{"type": "text", "text": text}]}),
            ("compatible", {"choices": [{"finish_reason": "length", "message": {"content": text}}]}),
            ("compatible", {"choices": [{"finish_reason": "stop", "message": {"content": "   "}}]}),
            ("compatible", {"choices": [{"finish_reason": "stop", "message": {
                "content": text, "refusal": PLACEHOLDER}}]}),
            ("compatible", {"choices": [{"finish_reason": "stop", "message": {
                "content": json.dumps(dict(HINT, details=PLACEHOLDER))}}]}),
            ("compatible", {"choices": [{"finish_reason": "stop", "message": {
                "content": json.dumps(dict(HINT, details="Accept it."))}}]}),
        ]:
            self.reply(response)
            with self.subTest(response=response), self.assertRaises(ExplanationError) as caught:
                explain_model(QUESTION, "tutor", PLACEHOLDER, protocol=protocol, upstream="tutor",
                              base_url="https://example.invalid/v1")
            self.assertEqual(caught.exception.status, 502)
            self.assertNotIn(PLACEHOLDER, str(caught.exception))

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

    def test_object_and_arrow_links_stay_separate_from_prose(self):
        for provider, model, key in [(openai, OPENAI, OPENAI_KEY), (gemini, GEMINI, GEMINI_KEY)]:
            with self.subTest(model=model):
                self.reply(provider(json.dumps(dict(HINT, links=[ATOM, EDGE, EDGE]))))
                self.assertEqual(explain(QUESTION, model, key),
                                 {"model": model, "explanation": HINT, "links": [ATOM, EDGE]})

    def test_references_belong_to_the_specified_world_and_frame(self):
        empty = {"frame": 1, "sets": {"File": {"members": []}}, "fields": {"File.link": {"tuples": []}}}
        edited = {"frames": [empty, dict(WORLD["frames"][0], frame=2)]}
        pair = {"kind": "pair", "original": {"frames": [empty]}, "edited": edited}
        arrow, atom = (dict(item, world="edited", frame=2) for item in [EDGE, ATOM])
        items = [EDGE, ATOM, arrow, atom]
        for item in (arrow, atom):
            items.extend([dict(item, world="original", frame=1), dict(item, frame=1),
                          dict(item, world="original"), dict(item, frame=0)])
        self.reply(openai(json.dumps(dict(HINT, links=items))))
        self.assertEqual(explain(pair, OPENAI, OPENAI_KEY)["links"], [arrow, atom])

    def test_sampled_ternary_relation_requires_full_row_in_order(self):
        row = ["Class$0", "Person$1", "Group$0"]
        frame = {"frame": 1, "sets": {a.split("$")[0]: {"members": [a]} for a in row},
                 "fields": {"Class.Groups": {"complete": False, "count": 70, "sampleTuples": [row]}}}
        instance = dict(QUESTION, kind="witness", instance={"frames": [frame]})
        hint = dict(HINT, details="Class$0 puts Person$1 in Group$0.")
        good = dict(EDGE, relation="Class.Groups", row=row, phrase="puts")
        links = [dict(good, row=row[::-1]), dict(good, row=row[::2]),
                 dict(good, row=["Class$0", "Person$0", "Group$0"]), dict(good, relation="Groups"), good]
        self.reply(gemini(json.dumps(dict(hint, links=links))))
        self.assertEqual(explain(instance, GEMINI, GEMINI_KEY)["links"], [good])

    def test_malformed_or_ambiguous_links_do_not_break_plain_text_or_leak_payloads(self):
        invalid = [None, 0, {}, [], dict(EDGE, part="scene"), dict(EDGE, phrase="link"),
                   dict(EDGE, phrase=" "), dict(EDGE, part=[]), dict(EDGE, world={}),
                   dict(EDGE, world="prompt"), dict(EDGE, frame=True), dict(EDGE, frame=1.0),
                   dict(EDGE, relation=[]), dict(EDGE, row=[{}]), dict(ATOM, row=["File$1"]),
                   dict(EDGE, phrase=OPENAI_KEY), dict(EDGE, url=OPENAI_KEY)]
        expected = {"model": OPENAI, "explanation": HINT}
        for links in [None, EDGE, OPENAI_KEY, [], invalid]:
            self.reply(openai(json.dumps(dict(HINT, links=links))))
            self.assertEqual(explain(QUESTION, OPENAI, OPENAI_KEY), expected)
        self.reply(openai(json.dumps(dict(HINT, links=invalid + [ATOM]))))
        self.assertEqual(explain(QUESTION, OPENAI, OPENAI_KEY), dict(expected, links=[ATOM]))
        repeated = dict(HINT, details=HINT["details"] + " It links to another file.")
        self.reply(openai(json.dumps(dict(repeated, links=[EDGE]))))
        self.assertNotIn("links", explain(QUESTION, OPENAI, OPENAI_KEY))

    def test_atom_name_prefix_is_not_a_reference(self):
        frame = {"frame": 1, "sets": {"File": {"members": ["File$1", "File$10"]}}, "fields": {}}
        evidence = dict(QUESTION, instance={"frames": [frame]})
        atom = dict(ATOM, phrase="File$1", row=["File$1"])
        for details, expected in [("Look at File$10.", []), ("Compare File$1 with File$10.", [atom])]:
            self.reply(openai(json.dumps(dict(HINT, details=details, links=[atom]))))
            self.assertEqual(explain(evidence, OPENAI, OPENAI_KEY).get("links", []), expected)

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
