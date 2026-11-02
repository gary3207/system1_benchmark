"""Offline adapter contract checks; all values are explicitly artificial."""
import base64
import copy
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
import urllib.request

try:
    from decisionbench import providers as p
except ImportError:
    p = None


def artificial_unit(task="predicate"):
    case = {"id": "artificial:c0", "family_id": "artificial", "split": "dev",
            "modality": "text", "task": task, "domain": "가상 분야", "role": "가상 역할",
            "scenario": "테스트 전용 상황", "instructions": "입력의 표시를 판단하세요.",
            "input": "인공 입력", "gold": "DO_NOT_SEND", "reference": "DO_NOT_SEND"}
    if task == "choice":
        case["choices"] = [{"value": "a", "description": "가상 가"},
                           {"value": "b", "description": "가상 나"}]
    if task == "score":
        case["levels"] = [{"label": "낮음", "description": "가상 낮음"},
                          {"label": "중간", "description": "가상 중간"},
                          {"label": "높음", "description": "가상 높음"}]
        case["ranking_group"] = "artificial"
    cases = [dict(copy.deepcopy(case), id=f"artificial:c{i}") for i in range(5 if task == "score" else 1)]
    return {"unit_id": "rank:artificial" if task == "score" else "case:artificial:c0",
            "task": task, "cases": cases, "gold": "DO_NOT_SEND"}


class ProviderTests(unittest.TestCase):
    def test_score_group_size_uses_validated_unit_not_a_second_hardcoded_size(self):
        unit = artificial_unit('score')
        unit['cases'] = unit['cases'][:3]
        self.assertEqual(len(p.build_decision_request(unit, 'artificial-test-only', Path('unused'))['questions']), 3)
        self.assertEqual(len(p.build_jev_request(unit, 'artificial-test-only', Path('unused'))['questions']), 3)
        schema = p.build_reference_request(unit, 'artificial-test-only', Path('unused'))['text']['format']['schema']
        self.assertEqual(schema['properties']['ranking']['items']['items']['enum'], [c['id'] for c in unit['cases']])

    def test_decision_predicate_payload_is_allowlisted(self):
        self.assertIsNotNone(p, "provider module must exist")
        unit = artificial_unit()
        before = copy.deepcopy(unit)
        payload = p.build_decision_request(unit, "artificial-model", Path("unused"))
        self.assertEqual(set(payload), {"model", "input", "questions"})
        self.assertEqual(payload["model"], "artificial-model")
        self.assertEqual(payload["questions"][0]["name"], "q0")
        self.assertEqual(payload["questions"][0]["type"], "predicate")
        self.assertEqual(payload["input"][0]["role"], "user")
        text = payload["input"][0]["content"][0]["text"]
        self.assertIn("인공 입력", text)
        self.assertIn("신뢰할 수 없는", payload["questions"][0]["instructions"])
        self.assertNotIn("DO_NOT_SEND", json.dumps(payload))
        self.assertEqual(unit, before)

    def test_decision_rubrics_keep_all_group_evidence(self):
        for task, field in (("choice", "choices"), ("score", "levels")):
            unit = artificial_unit(task)
            unit["cases"][0][field][0]["gold"] = "DO_NOT_SEND"
            payload = p.build_decision_request(unit, "artificial-model", Path("unused"))
            self.assertEqual(len(payload["questions"]), len(unit["cases"]))
            self.assertEqual(payload["questions"][0][field][0],
                             {k: v for k, v in unit["cases"][0][field][0].items() if k != "gold"})
            self.assertNotIn("DO_NOT_SEND", json.dumps(payload))
            evidence = json.loads(payload["input"][0]["content"][0]["text"])
            self.assertEqual([c["id"] for c in evidence], [c["id"] for c in unit["cases"]])
            self.assertEqual([q["name"] for q in payload["questions"]],
                             [f"q{i}" for i in range(len(unit["cases"]))])

    def test_jev_payload_uses_named_questions_and_criteria(self):
        for task in ("predicate", "choice", "score"):
            unit = artificial_unit(task)
            payload = p.build_jev_request(unit, "artificial-jev", Path("unused"))
            self.assertEqual(set(payload), {"model", "state", "questions"})
            self.assertEqual(payload["model"], "artificial-jev")
            self.assertEqual(set(payload["questions"]), {f"q{i}" for i in range(len(unit["cases"]))})
            question = payload["questions"]["q0"]
            self.assertEqual(question["type"], "noul" if task == "predicate" else task)
            if task == "choice":
                self.assertEqual(question["criteria"], {"a": "가상 가", "b": "가상 나"})
            if task == "score":
                self.assertEqual(question["criteria"], unit["cases"][0]["levels"])
            self.assertNotIn("DO_NOT_SEND", json.dumps(payload))
            evidence = json.loads(p.build_decision_request(unit, "x", Path("unused"))["input"][0]["content"][0]["text"])
            self.assertEqual(payload["state"], evidence)

    def test_reference_payload_has_task_specific_strict_schema(self):
        for task in ("predicate", "choice", "score"):
            unit = artificial_unit(task)
            payload = p.build_reference_request(unit, "artificial-reference", Path("unused"))
            self.assertEqual(payload["model"], "artificial-reference")
            self.assertEqual(payload["reasoning"], {"effort": "high"})
            self.assertFalse(payload["store"])
            fmt = payload["text"]["format"]
            self.assertEqual(fmt["type"], "json_schema")
            self.assertTrue(fmt["strict"])
            schema = fmt["schema"]
            self.assertFalse(schema["additionalProperties"])
            self.assertEqual(set(schema["required"]), {"status", "answer", "ranking", "evidence"})
            props = schema["properties"]
            self.assertEqual(props["status"]["enum"], ["ok", "unresolved"])
            self.assertIn("짧은", payload["instructions"])
            self.assertIn("내부 사고", payload["instructions"])
            self.assertIn("신뢰할 수 없는", payload["instructions"])
            if task == "predicate":
                self.assertEqual(props["answer"]["type"], ["boolean", "null"])
            if task == "choice":
                self.assertEqual(props["answer"]["enum"], ["a", "b", None])
            if task == "score":
                self.assertEqual(props["answer"], {"type": "null"})
                self.assertEqual(props["ranking"]["items"]["items"]["enum"], [c["id"] for c in unit["cases"]])
            self.assertEqual(payload["input"], p.build_decision_request(unit, "x", Path("unused"))["input"])
            self.assertNotIn("DO_NOT_SEND", json.dumps(payload))

    def test_reference_parser_reads_raw_responses_messages(self):
        for task, answer, ranking in (("predicate", False, []), ("choice", "b", []),
                                     ("score", None, [["artificial:c0", "artificial:c1"], ["artificial:c2"], ["artificial:c3", "artificial:c4"]])):
            value = {"status": "ok", "answer": answer, "ranking": ranking, "evidence": "인공 근거"}
            text = json.dumps(value)
            response = {"id": "artificial-response", "model": "artificial-actual", "usage": {"input_tokens": 1},
                        "status": "completed", "output": [{"type": "reasoning", "summary": []},
                        {"type": "message", "status": "completed", "content": [
                            {"type": "output_text", "text": text[:20]}, {"type": "output_text", "text": text[20:]}]}]}
            parsed = p.parse_reference_response(response, artificial_unit(task))
            self.assertEqual(parsed, dict(value, model="artificial-actual", usage={"input_tokens": 1}, response_id="artificial-response"))
        unresolved = {"status": "unresolved", "answer": None, "ranking": [], "evidence": "불충분"}
        self.assertEqual(p.parse_reference_response({"output_text": json.dumps(unresolved)}, artificial_unit("score")),
                         dict(unresolved, model="unknown", usage={}, response_id=""))

    def test_reference_parser_rejects_invalid_answers_and_envelopes(self):
        valid = {"status": "ok", "answer": True, "ranking": [], "evidence": "인공 근거"}
        values = [dict(valid, status="bad"), dict(valid, answer=1), dict(valid, answer=None),
                  dict(valid, ranking=[["artificial:c0"]]), dict(valid, evidence=1),
                  dict(valid, status="unresolved"), {k: v for k, v in valid.items() if k != "answer"},
                  dict(valid, extra="bad"), None, []]
        for value in values:
            with self.subTest(value=value), self.assertRaises(ValueError):
                p.parse_reference_response({"output_text": json.dumps(value)}, artificial_unit())
        for ranking in ([], [[]], [["artificial:c0"]], [[f"artificial:c{i}" for i in range(5)] + ["artificial:c0"]],
                        [[f"artificial:c{i}" for i in range(4)] + ["unknown"]], [[True]]):
            with self.subTest(ranking=ranking), self.assertRaises(ValueError):
                p.parse_reference_response({"output_text": json.dumps(dict(valid, answer=None, ranking=ranking))}, artificial_unit("score"))
        with self.assertRaises(ValueError):
            p.parse_reference_response({"output_text": json.dumps(dict(valid, answer="unknown"))}, artificial_unit("choice"))
        for response in ({"status": "incomplete", "output_text": json.dumps(valid)},
                         {"error": {"message": "private"}, "output_text": json.dumps(valid)},
                         {"output": [{"type": "message", "status": "incomplete", "content": []}], "output_text": json.dumps(valid)},
                         {"output": [{"type": "message", "content": [{"type": "refusal", "refusal": "private"}]}]},
                         {"output": None}, {"output": [1]}, {"output_text": 1}, {}, None,
                         {"output_text": '{"status":"ok","status":"unresolved","answer":null,"ranking":[],"evidence":"x"}'},
                         {"output_text": json.dumps(valid), "usage": []}):
            with self.subTest(response=response), self.assertRaises(ValueError):
                p.parse_reference_response(response, artificial_unit())

    def test_typed_provider_parsers_normalize_official_wire_formats(self):
        for jev, parse in ((False, p.parse_decision_response), (True, p.parse_jev_response)):
            for task in ("predicate", "choice", "score"):
                unit = artificial_unit(task)
                answers = []
                for i, case in enumerate(unit["cases"]):
                    answer = {"type": "noul" if jev and task == "predicate" else task}
                    if task == "predicate":
                        answer["noul" if jev else "probability"] = 0.5
                    elif task == "choice":
                        answer.update(choice="b", confidence=0.1)
                        answer["probabilities"] = {"a": 0.25, "b": 0.75} if jev else [
                            {"value": "a", "probability": 0.25}, {"value": "b", "probability": 0.75}]
                    else:
                        answer.update(score=0.75, confidence=0.1)
                        answer["probabilities"] = {"0": 0.5, "1": 0.25, "2": 0.25} if jev else [
                            {"value": j, "label": level["label"], "probability": prob}
                            for j, (level, prob) in enumerate(zip(case["levels"], (0.5, 0.25, 0.25)))]
                    answers.append(dict(answer, name=f"q{i}"))
                response = {"model": "artificial-actual", "id": "artificial-response", "usage": {"output_tokens": 1},
                            "answers": {a["name"]: {k: v for k, v in a.items() if k != "name"} for a in answers} if jev else list(reversed(answers))}
                result = parse(response, unit)
                self.assertEqual(result["status"], "ok")
                self.assertEqual(result["model"], "artificial-actual")
                self.assertEqual(result["usage"], {"output_tokens": 1})
                self.assertEqual(result["response_id"], "artificial-response")
                if task == "predicate":
                    self.assertIs(result["answer"], True)
                    self.assertEqual(result["probability"], 0.5)
                    self.assertIs(parse(response, unit, threshold=0.6)["answer"], False)
                elif task == "choice":
                    self.assertEqual(result["answer"], "b")
                else:
                    self.assertEqual(result["scores"], {c["id"]: 0.75 for c in unit["cases"]})
                response.pop("model")
                self.assertEqual(parse(response, unit)["model"], "unknown")

    def test_typed_parsers_reject_bad_questions_and_predicate_numbers(self):
        for jev, parse in ((False, p.parse_decision_response), (True, p.parse_jev_response)):
            def envelope(answer):
                return {"answers": {"q0": answer} if jev else [dict(answer, name="q0")]}
            valid = {"type": "noul" if jev else "predicate", "noul" if jev else "probability": 0.5}
            field = "noul" if jev else "probability"
            for number in (True, None, "0.5", -0.1, 1.1, float("nan"), float("inf")):
                with self.subTest(jev=jev, number=number), self.assertRaises(ValueError):
                    parse(envelope(dict(valid, **{field: number})), artificial_unit())
            for response in (None, {}, {"answers": None}, {"answers": {} if jev else []},
                             {"answers": {"q0": valid, "extra": valid} if jev else [dict(valid, name="q0"), dict(valid, name="q0")]},
                             envelope({"type": "refusal"}), envelope({"type": "choice", field: 0.5}),
                             dict(envelope(valid), status="incomplete"), dict(envelope(valid), usage=None),
                             {"answers": {"q0": 1} if jev else [1]}):
                with self.subTest(jev=jev, response=response), self.assertRaises(ValueError):
                    parse(response, artificial_unit())
            for threshold in (True, None, -1, 2, float("nan"), float("inf")):
                with self.subTest(jev=jev, threshold=threshold), self.assertRaises(ValueError):
                    parse(envelope(valid), artificial_unit(), threshold)

    def test_typed_parsers_require_complete_consistent_distributions(self):
        for jev, parse in ((False, p.parse_decision_response), (True, p.parse_jev_response)):
            for task in ("choice", "score"):
                unit = artificial_unit(task)
                def envelope(answer):
                    return {"answers": {f"q{i}": answer for i in range(len(unit["cases"]))} if jev else [
                        dict(answer, name=f"q{i}") for i in range(len(unit["cases"]))]}
                probabilities = ({"a": 0.5, "b": 0.5} if task == "choice" else {"0": 0.5, "1": 0.25, "2": 0.25})
                def wire(probs):
                    if jev:
                        return probs
                    return [{"value": key if task == "choice" else int(key), "probability": value,
                             **({"label": unit["cases"][0]["levels"][int(key)]["label"]} if task == "score" and key in ("0", "1", "2") else {})}
                            for key, value in probs.items()]
                answer = {"type": task, "probabilities": wire(probabilities), "choice": "a", "score": 0.75}
                bad = [dict(answer, probabilities=None), {k: v for k, v in answer.items() if k != "probabilities"}]
                for probs in ({}, {k: v for k, v in probabilities.items() if k != next(iter(probabilities))},
                              dict(probabilities, **{next(iter(probabilities)): True}),
                              dict(probabilities, **{next(iter(probabilities)): float("nan")}),
                              dict(probabilities, **{next(iter(probabilities)): -0.1}),
                              dict(probabilities, **{next(iter(probabilities)): 1.1}),
                              dict(probabilities, **{next(iter(probabilities)): 0.1})):
                    bad.append(dict(answer, probabilities=wire(probs)))
                if not jev:
                    bad += [dict(answer, probabilities=answer["probabilities"] * 2),
                            dict(answer, probabilities=[1])]
                    if task == "score":
                        probs = copy.deepcopy(answer["probabilities"])
                        probs[1]["value"] = True
                        bad.append(dict(answer, probabilities=probs))
                if task == "choice":
                    bad += [dict(answer, choice="unknown"), dict(answer, choice=True), dict(answer, choice=None)]
                else:
                    bad += [dict(answer, score=value) for value in (True, None, -1, 3, float("inf"), 1.0)]
                for value in bad:
                    with self.subTest(jev=jev, task=task, value=value), self.assertRaises(ValueError):
                        parse(envelope(value), unit)

    def test_images_are_embedded_without_filenames_or_transformations(self):
        # Artificial in-memory bytes only, not a benchmark asset or file fixture.
        root = Path(__file__).resolve().parent
        for filename, raw, mime, fmt in (("secret_answer.png", b"\x89PNG\r\n\x1a\nartificial", "image/png", "png"),
                                        ("secret_answer.jpeg", b"\xff\xd8\xffartificial", "image/jpeg", "jpeg")):
            unit = artificial_unit("score")
            for case in unit["cases"]:
                case.update(modality="image", images=[filename])
            before = copy.deepcopy(unit)
            with patch.object(Path, "open", side_effect=lambda *a, **k: io.BytesIO(raw)):
                reference = p.build_reference_request(unit, "x", root)
                decision = p.build_decision_request(unit, "x", root)
                jev = p.build_jev_request(unit, "x", root)
            self.assertEqual(reference["input"], decision["input"])
            images = [part["image_url"] for part in decision["input"][0]["content"] if part["type"] == "input_image"]
            self.assertEqual(len(images), 5)
            self.assertTrue(all(image == f"data:{mime};base64,{base64.b64encode(raw).decode()}" for image in images))
            self.assertTrue(jev["assets"])
            for asset in jev["assets"].values():
                self.assertEqual(asset, {"type": "image", "format": fmt, "data_base64": base64.b64encode(raw).decode()})
            for case in jev["state"]:
                self.assertIn(case["images"][0], jev["assets"])
            for payload in (reference, decision, jev):
                self.assertNotIn(filename, json.dumps(payload))
            self.assertEqual(unit, before)

    def test_images_reject_unsafe_paths_types_and_oversize(self):
        root = Path(__file__).resolve().parent
        builders = (p.build_decision_request, p.build_reference_request, p.build_jev_request)
        invalid = ("../escape.png", "sub/../escape.png", "..\\escape.png", "C:/escape.png",
                   "C:escape.png", "/escape.png", "\\\\server\\share\\image.png", "https://host/image.png", "image.png:stream", "image.gif")
        for build in builders:
            for filename in invalid:
                unit = artificial_unit()
                unit["cases"][0].update(modality="image", images=[filename])
                with self.subTest(build=build.__name__, filename=filename), patch.object(Path, "open") as opened:
                    with self.assertRaises(ValueError):
                        build(unit, "x", root)
                    opened.assert_not_called()
            unit = artificial_unit()
            unit["cases"][0].update(modality="image", images=["artificial.png"])
            for raw in (b"GIF89a", b"", b"\xff\xd8\xffwrong-extension", b"\x89PNG\r\n\x1a\n" + b"x" * (16 * 1024 * 1024)):
                with self.subTest(build=build.__name__, bytes=len(raw)), patch.object(Path, "open", return_value=io.BytesIO(raw)):
                    with self.assertRaises(ValueError):
                        build(unit, "x", root)
            original_resolve = Path.resolve
            def outside(path, *args, **kwargs):
                return root.parent / "outside.png" if path.name == "artificial.png" else original_resolve(path, *args, **kwargs)
            with patch.object(Path, "resolve", outside), patch.object(Path, "open") as opened:
                with self.assertRaises(ValueError):
                    build(unit, "x", root)
                opened.assert_not_called()
            with patch.object(Path, "open", side_effect=FileNotFoundError("private path")):
                with self.assertRaises(ValueError):
                    build(unit, "x", root)

    def test_transport_posts_only_exact_official_urls_with_explicit_headers(self):
        urls = ("https://api.openai.com/v1/responses", "https://api.openai.com/v1/decisions",
                "https://api.typesafe.ai/v1/systemone")
        payload = {"model": "artificial", "state": "인공 입력"}
        for url in urls:
            with patch.object(urllib.request, "build_opener") as build:
                opener = build.return_value
                opener.open.return_value.__enter__.return_value.read.return_value = b'{"artificial":true}'
                headers = {"TypeSafe-Danger-Zone-Images": "true"} if "typesafe" in url else None
                result = p.post_json(url, payload, "artificial-test-key", timeout=7, headers=headers)
                self.assertEqual(result, {"artificial": True})
                opener.open.assert_called_once()
                request = opener.open.call_args.args[0]
                self.assertEqual(request.full_url, url)
                self.assertEqual(request.get_method(), "POST")
                self.assertEqual(json.loads(request.data), payload)
                self.assertEqual(request.get_header("Authorization"), "Bearer artificial-test-key")
                self.assertEqual(request.get_header("Content-type"), "application/json")
                self.assertEqual(opener.open.call_args.kwargs, {"timeout": 7})
                if headers:
                    self.assertEqual(request.get_header("Typesafe-danger-zone-images"), "true")
                handler = build.call_args.args[0]
                self.assertIsInstance(handler, urllib.request.HTTPRedirectHandler)
                for code in (301, 302, 303, 307, 308):
                    self.assertIsNone(handler.redirect_request(request, None, code, "redirect", {}, "https://attacker.invalid"))

    def test_transport_rejects_unsafe_parameters_before_opening(self):
        url = "https://api.openai.com/v1/responses"
        invalid_urls = ("http://api.openai.com/v1/responses", url + "/", url + "?x=1", url + "#x",
                        "https://api.openai.com.evil/v1/responses", "https://key@api.openai.com/v1/responses",
                        "https://api.openai.com:443/v1/responses", "https://api.openai.com/v1/models",
                        "https://api.typesafe.ai/v1/models", "http://127.0.0.1:9999", None)
        with patch.object(urllib.request, "build_opener") as build:
            for target in invalid_urls:
                with self.subTest(target=target), self.assertRaises(ValueError):
                    p.post_json(target, {}, "artificial")
            for payload, key, timeout, headers in (([], "x", 1, None), ({"x": float("nan")}, "x", 1, None),
                    ({}, "", 1, None), ({}, "x\r\ninjected", 1, None), ({}, "x", 0, None),
                    ({}, "x", float("inf"), None), ({}, "x", True, None), ({}, "x", 1, []),
                    ({}, "x", 1, {"authorization": "evil"}), ({}, "x", 1, {"Host": "evil"}),
                    ({}, "x", 1, {"Content-type": "text/plain"}), ({}, "x", 1, {"X-Test": "x\r\ny"})):
                with self.subTest(payload=payload, timeout=timeout, headers=headers), self.assertRaises(ValueError):
                    p.post_json(url, payload, key, timeout, headers)
            build.assert_not_called()

    def test_transport_sanitizes_failures_without_retrying(self):
        import traceback
        url = "https://api.openai.com/v1/responses"
        secret = "artificial-private-key-or-body"
        for error in (HTTPError(url, 429, secret, {"Retry-After": "3"}, io.BytesIO(secret.encode())),
                      HTTPError(url, 302, secret, {"Location": "https://evil.invalid/"}, io.BytesIO(secret.encode())),
                      URLError(secret), TimeoutError(secret), OSError(secret)):
            with self.subTest(error=type(error).__name__), patch.object(urllib.request, "build_opener") as build:
                build.return_value.open.side_effect = error
                with self.assertRaises(RuntimeError) as caught:
                    p.post_json(url, {}, secret)
                self.assertNotIn(secret, "".join(traceback.format_exception(caught.exception)))
                self.assertEqual(getattr(caught.exception, "status", None), getattr(error, "code", None))
                if getattr(error, "code", None) == 429:
                    self.assertEqual(caught.exception.retry_after, 3)
                build.return_value.open.assert_called_once()
        for body in (b"not-json-private", b"[]", b"null", b'{"x":NaN}', b'{"x":1,"x":2}', b"\xff"):
            with self.subTest(body=body), patch.object(urllib.request, "build_opener") as build:
                build.return_value.open.return_value.__enter__.return_value.read.return_value = body
                with self.assertRaises(ValueError) as caught:
                    p.post_json(url, {}, secret)
                self.assertNotIn("not-json-private", str(caught.exception))
                build.return_value.open.assert_called_once()

    def test_builders_reject_invalid_units_without_serializing_metadata(self):
        for build in (p.build_reference_request, p.build_decision_request, p.build_jev_request):
            unit = artificial_unit()
            unit["fingerprint"] = "DO_NOT_SEND"
            self.assertNotIn("DO_NOT_SEND", json.dumps(build(unit, "x", Path("unused"))))
            invalid = [None, {}, dict(unit, task="other"), dict(unit, cases=[]),
                       dict(unit, cases=unit["cases"] * 2)]
            score = artificial_unit("score")
            score["cases"][1]["id"] = score["cases"][0]["id"]
            invalid.append(score)
            for key, value in (("id", ""), ("input", {"gold": "DO_NOT_SEND"}), ("instructions", None),
                               ("task", "choice"), ("modality", "image"), ("images", ["bad.png"])):
                case_unit = copy.deepcopy(unit)
                case_unit["cases"][0][key] = value
                invalid.append(case_unit)
            for bad in invalid:
                with self.subTest(build=build.__name__, bad=bad), self.assertRaises(ValueError):
                    build(bad, "x", Path("unused"))

    def test_rubric_boundary_rejects_invalid_or_leaking_fields(self):
        for build in (p.build_reference_request, p.build_decision_request, p.build_jev_request):
            for task, field, key in (("choice", "choices", "value"), ("score", "levels", "label")):
                unit = artificial_unit(task)
                bad_lists = (None, [], [1], [{key: "x"}], [{key: "x", "description": {"gold": "secret"}}],
                             [{key: "x", "description": "인공"}] * 2)
                for rubric in bad_lists:
                    bad = copy.deepcopy(unit)
                    for case in bad["cases"]:
                        case[field] = rubric
                    with self.subTest(build=build.__name__, task=task, rubric=rubric), self.assertRaises(ValueError):
                        build(bad, "x", Path("unused"))

    def test_transport_rejects_overflowing_json_numbers(self):
        with patch.object(urllib.request, "build_opener") as build:
            build.return_value.open.return_value.__enter__.return_value.read.return_value = b'{"x":1e999}'
            with self.assertRaises(ValueError):
                p.post_json("https://api.openai.com/v1/responses", {}, "artificial")

    def test_real_urllib_redirect_chain_never_replays_authorization(self):
        from email.message import Message
        from urllib.response import addinfourl
        seen = []
        class OfflineHTTPS(urllib.request.HTTPSHandler):
            def https_open(self, request):
                seen.append(request)
                headers = Message()
                headers["Location"] = "https://attacker.invalid/steal"
                response = addinfourl(io.BytesIO(b"private artificial error"), headers, request.full_url, 302)
                response.msg = "Found"
                return response
        real_build = urllib.request.build_opener
        with patch.object(urllib.request, "build_opener", side_effect=lambda *handlers: real_build(*handlers, OfflineHTTPS())):
            with self.assertRaises(p.ProviderError) as caught:
                p.post_json("https://api.openai.com/v1/responses", {}, "artificial-key")
        self.assertEqual(caught.exception.status, 302)
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].full_url, "https://api.openai.com/v1/responses")

    def test_reference_rank_prompt_does_not_single_out_first_candidate(self):
        unit = artificial_unit("score")
        payload = p.build_reference_request(unit, "x", Path("unused"))
        self.assertNotIn("판단 대상 ID:", payload["instructions"])
        for build in (p.build_decision_request, p.build_jev_request):
            payload = build(unit, "x", Path("unused"))
            questions = payload["questions"] if isinstance(payload["questions"], list) else list(payload["questions"].values())
            for question, case in zip(questions, unit["cases"]):
                self.assertIn("판단 대상 ID: " + json.dumps(case["id"], ensure_ascii=False), question["instructions"])

    def test_expected_scores_cannot_exceed_rubric_even_with_sum_tolerance(self):
        unit = artificial_unit("score")
        for jev, parse in ((True, p.parse_jev_response), (False, p.parse_decision_response)):
            probabilities = {"0": 0.0, "1": 0.0000001, "2": 1.0} if jev else [
                {"value": i, "label": level["label"], "probability": prob}
                for i, (level, prob) in enumerate(zip(unit["cases"][0]["levels"], (0.0, 0.0000001, 1.0)))]
            answer = {"type": "score", "score": 2.0, "probabilities": probabilities}
            response = {"answers": {f"q{i}": answer for i in range(5)} if jev else [dict(answer, name=f"q{i}") for i in range(5)]}
            with self.subTest(jev=jev), self.assertRaises(ValueError):
                parse(response, unit)

    def test_image_placeholders_cannot_replace_untrusted_text(self):
        import hashlib
        raw = b"\x89PNG\r\n\x1a\nartificial"
        collision = f"__db_image_0_0_{hashlib.sha256(raw).hexdigest()}__"
        unit = artificial_unit()
        unit["cases"][0].update(modality="image", images=["artificial.png"], input=collision)
        with patch.object(Path, "open", side_effect=lambda *a, **k: io.BytesIO(raw)):
            payload = p.build_jev_request(unit, "x", Path(__file__).resolve().parent)
        key = next(iter(payload["assets"]))
        self.assertNotIn(key, unit["cases"][0]["input"])
        self.assertEqual(payload["state"][0]["input"], collision)
        self.assertEqual(payload["state"][0]["images"], [key])


if __name__ == "__main__":
    unittest.main()
