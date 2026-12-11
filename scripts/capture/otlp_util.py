"""Encode OpenTelemetry SDK spans as OTLP/JSON, exactly as an OTLP exporter would send them."""

from google.protobuf.json_format import MessageToDict
from opentelemetry.exporter.otlp.proto.common.trace_encoder import encode_spans


def spans_to_otlp_json(spans):
    return MessageToDict(encode_spans(spans))
