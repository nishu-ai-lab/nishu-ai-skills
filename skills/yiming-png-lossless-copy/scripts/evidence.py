"""Local provenance checks. Never follow a remote manifest or upload the asset."""

import io
import json
import re
import zlib

import c2pa

LIMIT = 1024 * 1024
OPTIONS = {
    "core": {"allowed_network_hosts": [], "allow_redirects": False},
    "verify": {
        "verify_after_reading": True,
        "remote_manifest_fetch": False,
        "ocsp_fetch": False,
        "verify_trust": False,
        "verify_timestamp_trust": False,
    },
    "cawg_trust": {"verify_trust_list": False},
}


def bounded_text(kind, payload):
    key, _, value = payload.partition(b"\0")
    compressed = kind == b"zTXt"
    if kind == b"iTXt":
        compressed = value[:1] == b"\1"
        value = value[2:].split(b"\0", 2)[-1]
    elif compressed:
        value = value[1:]
    if compressed:
        stream = zlib.decompressobj()
        value = stream.decompress(value, LIMIT + 1)
        if not stream.eof:
            raise ValueError("压缩文本过大或不完整")
    if len(value) > LIMIT:
        raise ValueError("文本过大")
    return key.decode("latin-1"), value.decode("utf-8", errors="replace")


def signals(parts, tags):
    # Category names only. No prompts, workflow bodies, locations or log IDs in the report.
    flags = set()
    for k in tags:
        if k.endswith(":AIGC"):
            flags.add("AIGC 字段")
        elif k.endswith(":DigitalSourceType"):
            flags.add("DigitalSourceType")
    for kind, raw in parts:
        if kind not in (b"tEXt", b"iTXt", b"zTXt"):
            continue
        try:
            key, text = bounded_text(kind, raw[8:-4])
        except (ValueError, zlib.error):
            flags.add("部分文本未解析")
            continue
        if key.lower() in ("parameters", "workflow", "prompt"):
            flags.add("生成参数或工作流字段")
        value = (key + " " + text).lower()
        if re.search(
            r"\baigc\b|tc260|contentproducer|contentpropagator|produceid", value
        ):
            flags.add("AIGC/TC260 线索")
        if "digitalsourcetype" in value or "trainedalgorithmicmedia" in value:
            flags.add("数字来源声明")
        if "xmp" in key.lower():
            flags.add("XMP")
    return sorted(flags)


def strings(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, str):
                yield k.lower().replace("_", ""), v
            elif isinstance(v, (dict, list)):
                yield from strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from strings(v)


def summarize(store):
    manifest = store["manifests"][store["active_manifest"]]
    assertions = manifest.get("assertions") or []
    details = (store.get("validation_results") or {}).get("activeManifest") or {}
    ok = {x.get("code") for x in details.get("success", [])}
    fields = list(strings(assertions))

    def values(*names):
        return sorted({v[:140] for k, v in fields if k in names and v.strip()})[:12]

    agents = set()
    for assertion in assertions:
        data = assertion.get("data")
        if isinstance(data, dict):
            for action in data.get("actions", []) or []:
                if not isinstance(action, dict):
                    continue
                agent = action.get("softwareAgent")
                if isinstance(agent, dict):
                    agent = agent.get("name")
                if isinstance(agent, str):
                    agents.add(agent[:120])
    return {
        "state": store.get("validation_state", "Unknown"),
        "signature_valid": "claimSignature.validated" in ok,
        "binding_valid": bool(
            ok.intersection(
                {
                    "assertion.dataHash.match",
                    "assertion.bmffHash.match",
                    "assertion.boxesHash.match",
                }
            )
        ),
        "failures": [x.get("code") for x in details.get("failure", [])],
        "signer": (manifest.get("signature_info") or {}).get("common_name"),
        "models": values("modelname", "model", "modelid"),
        "agents": sorted(agents),
        "sources": [s.rsplit("/", 1)[-1] for s in values("digitalsourcetype")],
        "soft_binding_declared": any(
            str(a.get("label", "")).startswith("c2pa.soft-binding") for a in assertions
        ),
    }


def check(data):
    try:
        with (
            c2pa.Context.from_dict(OPTIONS) as ctx,
            c2pa.Reader(io.BytesIO(data), context=ctx) as reader,
        ):
            return summarize(json.loads(reader.json()))
    except c2pa.C2paError.ManifestNotFound:
        return {"state": "absent"}
    except c2pa.C2paError.RemoteManifest:
        return {"state": "remote_unchecked"}
    except (c2pa.C2paError, ValueError, TypeError, KeyError, AttributeError) as exc:
        return {"state": "unreadable", "reason": type(exc).__name__}
