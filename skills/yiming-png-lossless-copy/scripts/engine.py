"""Read, verify and publish one independent derivative."""

import os
import tempfile
from pathlib import Path

from containers import (
    FORMATS,
    MAGIC,
    decoded,
    make_other,
    make_png,
    parse,
    png_info,
    render_tags,
    require,
    sha,
    tags,
)
from evidence import check, signals

VERSION = "2.0.0"
MAX_BYTES = 160 * 1024 * 1024


def publish(target, data):
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".png-copy-") as tmp:
        tmp.write(data)
        tmp.flush()
        os.fsync(tmp.fileno())
        require(Path(tmp.name).read_bytes() == data, "写后读取不一致")
        status = "created"
        try:
            os.link(tmp.name, target)
        except FileExistsError:
            if (
                target.is_symlink()
                or not target.is_file()
                or target.stat().st_size != len(data)
                or target.read_bytes() != data
            ):
                raise FileExistsError(f"同名目标已存在，未覆盖 {target}")
            status = "reused"
        require(target.read_bytes() == data, "目标读取不一致")
    return status


def inspect(data, root, stem):
    parts, tail = parse(data) if data.startswith(MAGIC) else ([], b"")
    info = png_info(parts, tail) if parts else {}
    # The validated IEND ends the PNG. Keep the trailer for evidence, never feed it as another frame.
    view = decoded(data[: -len(tail)] if tail else data)
    fmt = view["format"]
    ext = FORMATS[fmt]
    path = root / (stem + "." + ext)
    if path.exists():
        require(path.read_bytes() == data, "临时文件与待校验数据不一致")
    else:
        path.write_bytes(data)
    fields = tags(path)
    cred = check(data)
    if cred["state"] == "absent" and (
        info.get("caBX_count") or "JUMBF:JUMDLabel" in fields
    ):
        cred = {"state": "unparsed_container"}
    tech = render_tags(fields)
    info.update(
        view,
        technical=tech,
        credential=cred,
        model_clues=cred.get("models", []),
        signals=signals(parts, fields),
        compressed_sha256=fields.get("File:ImageDataHash"),
        warning=fields.get("ExifTool:Warning"),
        file_sha256=sha(data),
    )
    return info, parts, path


def compare(before, after, a, b):
    for field in (
        "format",
        "width",
        "height",
        "mode",
        "frames",
        "bit_depth",
        "decoded_sha256",
        "rgba64_sha256",
        "icc_sha256",
        "technical",
        "depth",
        "color_type",
    ):
        require(
            before.get(field) == after.get(field), "检测到变化，已停止输出 " + field
        )
    if a:
        for kind in (b"IDAT", b"fdAT"):
            require(
                [v for k, v in a if k == kind] == [v for k, v in b if k == kind],
                "PNG 压缩流不同",
            )
    else:
        require(
            before["compressed_sha256"]
            and before["compressed_sha256"] == after["compressed_sha256"],
            "压缩图像流未能核对一致",
        )
    require(
        after["credential"]["state"] == "absent" and not after.get("caBX_count"),
        "输出凭证检查未通过 " + after["credential"]["state"],
    )
    require(not after.get("trailing_bytes"), "输出含尾随数据")
    require(not after.get("warning"), "输出有解码警告 " + str(after.get("warning")))


def process(src, dest=None, cache=None):
    require(
        src.is_file() and src.stat().st_size <= MAX_BYTES, "非普通文件或超过 160 MiB"
    )
    data = src.read_bytes()
    fingerprint = sha(data)
    if (
        dest
        and cache
        and cache.get("version") == VERSION
        and cache.get("file_sha256") == fingerprint
        and cache.get("pixels_identical")
        and cache.get("compressed_identical")
        and cache.get("color_orientation_identical")
        and cache.get("output_credential") == "absent"
        and cache.get("status") in ("created", "reused")
        and cache.get("source") == str(src)
    ):
        expected = dest / (src.stem + "-原画质." + FORMATS[cache["format"]])
        if (
            str(expected) == cache.get("output")
            and expected.is_file()
            and not expected.is_symlink()
            and expected.stat().st_size == cache.get("output_bytes")
            and sha(expected.read_bytes()) == cache.get("output_sha256")
        ):
            return dict(cache, status="reused", resumed=True)
    with tempfile.TemporaryDirectory(prefix="png-copy-") as tmp:
        root = Path(tmp)
        info, parts, path = inspect(data, root, "before")
        report = dict(
            info,
            version=VERSION,
            source=str(src),
            source_bytes=len(data),
            status="inspected",
        )
        if dest is None:
            return report
        if parts:
            technical = info["technical"]
            result = make_png(
                parts,
                info,
                technical.get("IFD0:Orientation"),
                technical.get("ExifIFD:ColorSpace"),
            )
        else:
            require(info["frames"] == 1, "多帧非 PNG 暂只支持检查")
            result = make_other(
                path, root / ("after." + path.suffix[1:]), info["technical"]
            )
        after, post_parts, _ = inspect(result, root, "after")
        compare(info, after, parts, post_parts)
        target = dest / (src.stem + "-原画质." + FORMATS[info["format"]])
        require(target.resolve() != src.resolve(), "目标不能是原文件")
        require(sha(src.read_bytes()) == fingerprint, "处理过程中原图发生了变化")
        status = publish(target, result)
        report.update(
            status=status,
            output=str(target),
            output_bytes=len(result),
            output_sha256=after["file_sha256"],
            output_caBX_count=after.get("caBX_count"),
            output_credential=after["credential"]["state"],
            output_signals=after["signals"],
            output_apng=after.get("apng"),
            output_frames=after["frames"],
            output_decoded_sha256=after["decoded_sha256"],
            output_compressed_sha256=after["compressed_sha256"],
            pixels_identical=True,
            compressed_identical=True,
            color_orientation_identical=True,
            idat_identical=True if parts else None,
            removed=sorted(set(info.get("chunks", [])) - set(after.get("chunks", []))),
        )
        return report
