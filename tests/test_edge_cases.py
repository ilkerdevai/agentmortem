"""Inputs real traces throw at a parser: empty, partial, parallel, huge, non-English."""

import json
import time

from agentmortem import analyze, runs_from_data
from agentmortem.render import render_html, render_json, render_markdown


def one(messages, **kw):
    return analyze(runs_from_data([{"messages": messages, **kw}])).diagnoses[0]


def test_empty_and_minimal_runs_do_not_crash():
    for msgs in ([], [{"role": "user", "content": "hi"}], [{"role": "system", "content": "s"}]):
        d = one(msgs)
        assert d.verdict in ("pass", "fail")
        for render in (render_markdown, render_json, render_html):
            render(analyze([d.run]))


def test_null_content_and_missing_fields():
    d = one(
        [
            {"role": "user", "content": None},
            {"role": "assistant", "content": None, "tool_calls": [{"function": {"name": "f"}}]},
            {"role": "tool", "content": None},
            {"role": "assistant", "content": "ok"},
        ]
    )
    assert d.run.tool_calls[0][1].arguments == {} and d.passed


def test_parallel_tool_calls_are_matched_by_id():
    calls = [{"id": f"c{i}", "type": "function", "function": {"name": f"t{i}", "arguments": "{}"}} for i in range(3)]
    msgs = [{"role": "user", "content": "x"}, {"role": "assistant", "content": None, "tool_calls": calls}]
    msgs += [
        {"role": "tool", "tool_call_id": "c2", "content": '{"error": "boom"}'},
        {"role": "tool", "tool_call_id": "c0", "content": "fine"},
        {"role": "tool", "tool_call_id": "c1", "content": "fine"},
        {"role": "assistant", "content": "All done, everything worked."},
    ]
    d = one(msgs)
    assert d.cause.code == "ignored_error" and "'t2'" in d.explanation


def test_tool_result_without_a_call():
    d = one(
        [
            {"role": "user", "content": "x"},
            {"role": "tool", "tool_call_id": "ghost", "content": "data"},
            {"role": "assistant", "content": "Here you go."},
        ]
    )
    assert d.verdict in ("pass", "fail")


def test_non_english_content_and_unicode_arguments():
    d = one(
        [
            {"role": "user", "content": "Siparişim nerede? İstanbul'a gelecekti."},
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "1",
                        "type": "function",
                        "function": {
                            "name": "kargo",
                            "arguments": json.dumps({"şehir": "İstanbul"}, ensure_ascii=False),
                        },
                    }
                ],
            },
            {"role": "tool", "tool_call_id": "1", "content": '{"durum": "yolda", "gün": 2}'},
            {"role": "assistant", "content": "Siparişiniz yolda, 2 gün içinde İstanbul'da olacak."},
        ]
    )
    assert d.passed and "İstanbul" in render_html(analyze([d.run]))


def test_huge_tool_output_stays_fast():
    blob = json.dumps({"rows": [{"id": i, "text": "lorem ipsum " * 5} for i in range(15000)]})  # ~1.2 MB
    started = time.perf_counter()
    d = one(
        [
            {"role": "user", "content": "x"},
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [{"id": "1", "type": "function", "function": {"name": "dump", "arguments": "{}"}}],
            },
            {"role": "tool", "tool_call_id": "1", "content": blob},
            {"role": "assistant", "content": "Here are all the rows."},
        ]
    )
    assert d.passed and time.perf_counter() - started < 2.0


def test_many_runs_stay_fast():
    msgs = [{"role": "user", "content": "x"}]
    for j in range(15):
        msgs += [
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {"id": f"c{j}", "type": "function", "function": {"name": "f", "arguments": json.dumps({"j": j})}}
                ],
            },
            {"role": "tool", "tool_call_id": f"c{j}", "content": json.dumps({"rows": list(range(50))})},
        ]
    msgs.append({"role": "assistant", "content": "Done."})
    runs = runs_from_data([{"id": f"r{i}", "messages": msgs} for i in range(500)])
    started = time.perf_counter()
    report = analyze(runs)
    assert report.total == 500 and time.perf_counter() - started < 3.0


def test_responses_api_items_with_reasoning_and_mcp_calls():
    d = one(
        [
            {"role": "user", "content": "List my repos"},
            {"type": "reasoning", "id": "rs1", "summary": []},
            {"type": "mcp_call", "id": "m1", "name": "list_repos", "arguments": "{}", "error": "401 Unauthorized"},
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "Here are your repos!"}],
            },
        ]
    )
    assert [s.kind for s in d.run.steps] == ["user", "assistant", "tool", "assistant"]
    assert d.cause.code == "ignored_error"


def _search_run(result, *, retry=None):
    call = [{"id": "c1", "type": "function", "function": {"name": "search", "arguments": "{}"}}]
    msgs = [
        {"role": "user", "content": "find it"},
        {"role": "assistant", "content": None, "tool_calls": call},
        {"role": "tool", "tool_call_id": "c1", "content": result},
    ]
    if retry:
        retry_call = [{"id": "c2", "type": "function", "function": {"name": "search", "arguments": "{}"}}]
        msgs += [
            {"role": "assistant", "content": None, "tool_calls": retry_call},
            {"role": "tool", "tool_call_id": "c2", "content": retry},
        ]
    msgs.append({"role": "assistant", "content": "Done, here is the answer."})
    return one(msgs, success=False)


def test_common_infrastructure_errors_are_named_as_such():
    for text in (
        "Error: 429 Too Many Requests: rate limit exceeded",
        "Error: request timed out after 30s",
        "HTTP 503 Service Unavailable",
    ):
        assert _search_run(text).cause.code == "infra_error", text


def test_plain_status_line_errors_without_an_error_word_are_detected():
    for text in (
        "429 Too Many Requests: rate limit exceeded",
        "503 Service Unavailable",
        "Rate limit exceeded, retry in 20s",
    ):
        assert _search_run(text).cause.code == "infra_error", text


def test_bare_network_failures_are_named_as_infrastructure_errors():
    for text in (
        "Connection refused",
        "ECONNRESET: socket hang up",
        "connect ETIMEDOUT 10.0.0.1:443",
        "The request timed out",
        "Timeout after 30s",
    ):
        assert _search_run(text).cause.code == "infra_error", text


def test_bare_os_and_http_failures_count_as_tool_errors():
    from agentmortem.detect import _text_is_error

    for text in (
        "Permission denied",
        "No such file or directory: 'data.csv'",
        "bash: foo: command not found",
        "Request failed with status code 500",
        "Could not connect to the server",
    ):
        assert _text_is_error(text), text
    for text in ("3 results found", "Found 12 files", "Saved to /tmp/out.csv"):
        assert not _text_is_error(text), text


def test_quota_and_server_errors_are_named_as_infrastructure_errors():
    for text in (
        "Internal server error",
        "Quota exceeded for this project",
        "You exceeded your current quota, please check your plan",
        "insufficient_quota",
    ):
        assert _search_run(text).cause.code == "infra_error", text


def test_bare_auth_failures_count_as_tool_errors():
    from agentmortem.detect import _text_is_error

    for text in ("Unauthorized", "Forbidden: no access", "Access denied", "Invalid API key", "Authentication failed"):
        assert _text_is_error(text), text
    for text in ("Access granted for user", "Done. 3 files written."):
        assert not _text_is_error(text), text


def test_dns_and_tls_failures_are_named_as_infrastructure_errors():
    for text in (
        "Name or service not known",
        "Network is unreachable",
        "SSL: CERTIFICATE_VERIFY_FAILED certificate verify failed",
    ):
        assert _search_run(text).cause.code == "infra_error", text


def test_bare_system_failures_count_as_tool_errors():
    from agentmortem.detect import _text_is_error

    for text in (
        "Segmentation fault",
        "Operation not permitted",
        "No space left on device",
        "fetch failed",
        "File not found: a.txt",
    ):
        assert _text_is_error(text), text
    for text in ("Saved 3 rows", "Files found: 4"):
        assert not _text_is_error(text), text


def test_turkish_network_failures_are_named_as_infrastructure_errors():
    for text in (
        "Bağlantı reddedildi",
        "Zaman aşımı: sunucu yanıt vermedi",
        "Çok fazla istek, lütfen sonra tekrar deneyin",
        "Hız sınırı aşıldı",
    ):
        assert _search_run(text).cause.code == "infra_error", text


def test_turkish_error_texts_count_as_tool_errors():
    from agentmortem.detect import _text_is_error

    for text in (
        "Hata: dosya açılamadı",
        "Erişim reddedildi",
        "Yetkisiz erişim",
        "Dosya bulunamadı: veri.csv",
        "İzin reddedildi",
    ):
        assert _text_is_error(text), text
    for text in ("3 sonuç bulundu", "Dosya kaydedildi", "Hatasız tamamlandı"):
        assert not _text_is_error(text), text


def test_numbers_that_merely_start_with_a_status_digit_are_not_errors():
    d = _search_run("404 results found for your query")
    assert d.cause.code != "infra_error"


def test_infrastructure_error_that_a_retry_fixed_is_not_blamed():
    d = _search_run("Error: 429 Too Many Requests: rate limit exceeded", retry="3 results found")
    assert d.cause.code != "infra_error"
