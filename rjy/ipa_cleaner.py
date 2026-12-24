"""深度 IPA 插件移除与体检扫描引擎（支持 64-bit / 32-bit / FAT Mach-O，零第三方依赖）。"""

import os
import plistlib
import shutil
import struct
import zipfile

from . import config

MH_MAGIC_64 = 0xFEEDFACF
MH_MAGIC_32 = 0xFEEDFACE
FAT_MAGIC = 0xCAFEBABE
FAT_MAGIC_64 = 0xCAFEBABF

# 仅包含真正的 dylib 加载命令，绝不包含 LC_DYLD_INFO (0x22) / LC_DYLD_INFO_ONLY (0x80000022)
DYLIB_LOAD_COMMANDS = frozenset((0x0C, 0x20, 0x80000018, 0x8000001F, 0x80000023))
LC_RPATH = 0x8000001C

NON_MACHO_EXTS = frozenset((
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".svg", ".pdf",
    ".plist", ".strings", ".stringsdict", ".json", ".xml", ".txt", ".md",
    ".html", ".htm", ".css", ".js", ".map", ".ttf", ".otf", ".woff", ".woff2",
    ".mp3", ".mp4", ".mov", ".m4a", ".wav", ".caf", ".aac", ".zip", ".gz",
    ".car", ".nib", ".storyboardc", ".mom", ".momd", ".sqlite", ".db",
    ".entitlements", ".mobileprovision", ".cert", ".cer", ".pem", ".dat",
))

# 移除插件后若变空且位于这些目录名下，则视为残留注入目录予以清理
INJECTION_DIR_NAMES = frozenset((
    "dylibs", "tweaks", "dynamiclibraries", "mobilesubstrate", "ellekit", "substitute",
))


def _is_symlink(item):
    return ((item.external_attr >> 16) & 0o170000) == 0o120000


def _clone_zipinfo(item):
    info = zipfile.ZipInfo(item.filename, item.date_time)
    info.compress_type = zipfile.ZIP_STORED if item.is_dir() else item.compress_type
    info.comment = item.comment
    info.extra = item.extra
    info.internal_attr = item.internal_attr
    info.external_attr = item.external_attr
    info.create_system = item.create_system
    info.create_version = item.create_version
    info.extract_version = item.extract_version
    return info


def is_macho_candidate(item):
    if item.is_dir() or _is_symlink(item):
        return False
    path = item.filename.replace("\\", "/")
    if not path.startswith("Payload/"):
        return False
    if item.file_size < 28:
        return False
    base = os.path.basename(path)
    ext = os.path.splitext(base)[1].lower()
    if ext in NON_MACHO_EXTS:
        return False
    if path.count("/") == 2:
        return True
    if ext in (".dylib", ".so"):
        return True
    if ".framework/" in path or ".appex/" in path:
        return True
    return False


def _read_cstring_cmd(buf, pos, cmdsize):
    if cmdsize < 12:
        return None
    nameoff = struct.unpack_from("<I", buf, pos + 8)[0]
    if not (12 <= nameoff < cmdsize):
        return None
    return buf[pos + nameoff:pos + cmdsize].split(b"\x00", 1)[0].decode("utf-8", "ignore")


def _iter_macho_slices(data):
    """返回 [(offset, header_size, is_64)]；异常数据返回空列表。"""
    if len(data) < 28:
        return []
    magic_be = struct.unpack_from(">I", data, 0)[0]
    if magic_be in (FAT_MAGIC, FAT_MAGIC_64):
        nfat = struct.unpack_from(">I", data, 4)[0]
        if not (1 <= nfat <= 16):
            return []
        arch_size = 20 if magic_be == FAT_MAGIC else 32
        if 8 + nfat * arch_size > len(data):
            return []
        slices = []
        for i in range(nfat):
            if magic_be == FAT_MAGIC:
                off = struct.unpack_from(">I", data, 8 + i * arch_size + 8)[0]
            else:
                off = struct.unpack_from(">Q", data, 8 + i * arch_size + 8)[0]
            if off >= 0 and off + 28 <= len(data):
                m = struct.unpack_from("<I", data, off)[0]
                if m == MH_MAGIC_64 and off + 32 <= len(data):
                    slices.append((off, 32))
                elif m == MH_MAGIC_32:
                    slices.append((off, 28))
        return slices
    magic_le = struct.unpack_from("<I", data, 0)[0]
    if magic_le == MH_MAGIC_64 and len(data) >= 32:
        return [(0, 32)]
    if magic_le == MH_MAGIC_32:
        return [(0, 28)]
    return []


def inspect_macho_loads(data):
    """只读分析 Mach-O 内的 dylib 加载命令与 rpath。"""
    dylibs = []
    rpaths = []
    for off, hdr_size in _iter_macho_slices(data):
        ncmds, sizeofcmds = struct.unpack_from("<II", data, off + 16)
        cmd_start = off + hdr_size
        cmd_end = cmd_start + sizeofcmds
        if cmd_end > len(data) or ncmds > 4096:
            continue
        pos = cmd_start
        for _ in range(ncmds):
            if pos + 8 > cmd_end:
                break
            cmd, cmdsize = struct.unpack_from("<II", data, pos)
            if cmdsize < 8 or pos + cmdsize > cmd_end:
                break
            if cmd in DYLIB_LOAD_COMMANDS:
                s = _read_cstring_cmd(data, pos, cmdsize)
                if s and s not in dylibs:
                    dylibs.append(s)
            elif cmd == LC_RPATH:
                s = _read_cstring_cmd(data, pos, cmdsize)
                if s and s not in rpaths:
                    rpaths.append(s)
            pos += cmdsize
    return dylibs, rpaths


def strip_macho_load_commands(data, remove_rules, dangling_names=None, removed_rpath_tails=None):
    """从 Mach-O（支持 64/32/FAT）移除命中的 dylib 加载命令、悬空引用与失效注入 rpath。"""
    slices = _iter_macho_slices(data)
    if not slices:
        return data, [], []
    dangling_lower = {n.lower() for n in (dangling_names or ()) if n}
    rpath_tails_lower = {t.lower().strip("/") for t in (removed_rpath_tails or ()) if t}

    removed_cmds = []
    removed_rpaths = []
    mut = None

    for off, hdr_size in slices:
        ncmds, sizeofcmds = struct.unpack_from("<II", data, off + 16)
        cmd_start = off + hdr_size
        cmd_end = cmd_start + sizeofcmds
        if cmd_end > len(data) or ncmds > 4096:
            continue

        pos = cmd_start
        kept = []
        slice_removed = 0
        abort_slice = False

        for _ in range(ncmds):
            if pos + 8 > cmd_end:
                abort_slice = True
                break
            cmd, cmdsize = struct.unpack_from("<II", data, pos)
            if cmdsize < 8 or pos + cmdsize > cmd_end:
                abort_slice = True
                break
            keep = True
            if cmd in DYLIB_LOAD_COMMANDS:
                raw_name = _read_cstring_cmd(data, pos, cmdsize)
                if raw_name:
                    hit_rule = config.matches_plugin_rule(raw_name, remove_rules)
                    norm_base = os.path.basename(raw_name.replace("\\", "/")).lower()
                    parent_fw = ""
                    parts = raw_name.replace("\\", "/").split("/")
                    for seg in parts:
                        if seg.lower().endswith(".framework"):
                            parent_fw = seg.lower()
                            break
                    hit_dangling = (norm_base in dangling_lower) or (parent_fw and parent_fw in dangling_lower)
                    if hit_rule or hit_dangling:
                        keep = False
                        slice_removed += 1
                        if raw_name not in removed_cmds:
                            removed_cmds.append(raw_name)
            elif cmd == LC_RPATH and rpath_tails_lower:
                raw_rp = _read_cstring_cmd(data, pos, cmdsize)
                if raw_rp:
                    rp_norm = raw_rp.replace("\\", "/").rstrip("/").lower()
                    if any(rp_norm.endswith("/" + tail) or rp_norm == tail for tail in rpath_tails_lower):
                        keep = False
                        slice_removed += 1
                        if raw_rp not in removed_rpaths:
                            removed_rpaths.append(raw_rp)

            if keep:
                kept.append(data[pos:pos + cmdsize])
            pos += cmdsize

        if abort_slice or not slice_removed:
            continue

        new_cmds = b"".join(kept)
        if len(new_cmds) > sizeofcmds:
            continue
        if mut is None:
            mut = bytearray(data)
        mut[cmd_start:cmd_start + len(new_cmds)] = new_cmds
        mut[cmd_start + len(new_cmds):cmd_end] = b"\x00" * (sizeofcmds - len(new_cmds))
        struct.pack_into("<II", mut, off + 16, ncmds - slice_removed, len(new_cmds))

    return (bytes(mut) if mut is not None else data), removed_cmds, removed_rpaths


def _find_bundle_container(path):
    """若路径位于 .framework/ 或 .bundle/ 内且命中插件规则，便于整目录删除。"""
    norm = path.replace("\\", "/").rstrip("/")
    parts = norm.split("/")
    for i, seg in enumerate(parts):
        if seg.endswith(".framework") or seg.endswith(".bundle"):
            yield "/".join(parts[:i + 1])


def clean_ipa(ipa_path, out_path, mode="deep", rules=None, options=None):
    """
    清理 IPA 文件并返回详细报告字典。
    mode:
      - 'passthrough': 原样搬运，不修改任何文件或签名
      - 'deep': 深度移除插件文件、同名 .plist、空注入目录、Mach-O 加载命令/悬空引用/失效 rpath 及损坏签名
    """
    orig_size = os.path.getsize(ipa_path)
    opts = options or {}
    if mode == "passthrough":
        shutil.copyfile(ipa_path, out_path)
        return {
            "mode": "passthrough",
            "orig_size": orig_size,
            "new_size": os.path.getsize(out_path),
            "removed_files": [],
            "removed_plists": [],
            "removed_empty_dirs": [],
            "removed_codesign": False,
            "macho_patches": [],
            "removed_cmd_count": 0,
            "removed_rpath_count": 0,
        }

    rules = list(rules or [])
    opt_plist = bool(opts.get("remove_plist", True))
    opt_empty_dirs = bool(opts.get("remove_empty_dirs", True))
    opt_codesign = bool(opts.get("remove_codesign", True))
    opt_rpath = bool(opts.get("remove_rpath", True))
    opt_dangling = bool(opts.get("strip_dangling", True))

    removed_files = []
    removed_plists = []
    removed_empty_dirs = []
    macho_patches = []
    removed_codesign = False
    removed_set = set()
    dangling_names = set()
    removed_fw_dirs = set()
    removed_stems = set()  # 同名 plist 清理

    with zipfile.ZipFile(ipa_path, "r") as zin:
        infos = zin.infolist()

        # Pass 1a: 匹配插件文件及整个 .framework / .bundle 目录
        for item in infos:
            norm = item.filename.replace("\\", "/")
            if not norm.startswith("Payload/"):
                continue
            # 检查是否位于已命中移除的目录树下
            in_removed_dir = False
            for fw_dir in removed_fw_dirs:
                if norm.startswith(fw_dir + "/"):
                    in_removed_dir = True
                    break
            if in_removed_dir:
                removed_set.add(item.filename)
                continue

            hit = config.matches_plugin_rule(norm, rules)
            if not hit:
                # 也检查任意父级 .framework / .bundle 是否命中规则
                for container in _find_bundle_container(norm):
                    if config.matches_plugin_rule(container, rules):
                        removed_fw_dirs.add(container)
                        hit = container
                        break
            if hit:
                removed_set.add(item.filename)
                if not item.is_dir():
                    removed_files.append(norm)
                norm_trim = norm.rstrip("/")
                base = os.path.basename(norm_trim)
                if base:
                    dangling_names.add(base)
                    stem, ext = os.path.splitext(base)
                    if ext.lower() in (".dylib", ".so", ".framework", ".bundle"):
                        removed_stems.add(stem.lower())
                        if ext.lower() == ".framework":
                            dangling_names.add(stem)
                            removed_fw_dirs.add(norm_trim)
                    elif ext.lower() == ".dylib":
                        removed_fw_dirs.add(norm_trim)
                for container in _find_bundle_container(norm):
                    if config.matches_plugin_rule(container, rules):
                        removed_fw_dirs.add(container)
                        dangling_names.add(os.path.basename(container))

        # 补漏：第一遍中途才加入 removed_fw_dirs 的前序条目
        if removed_fw_dirs:
            for item in infos:
                norm = item.filename.replace("\\", "/")
                if item.filename in removed_set:
                    continue
                for fw_dir in removed_fw_dirs:
                    if norm == fw_dir or norm == fw_dir + "/" or norm.startswith(fw_dir + "/"):
                        removed_set.add(item.filename)
                        if not item.is_dir():
                            removed_files.append(norm)
                        break

        # Pass 1b: 清理与被移除插件同名的 .plist（如 Substrate Filter plist）
        if opt_plist and removed_stems:
            for item in infos:
                if item.is_dir() or item.filename in removed_set:
                    continue
                norm = item.filename.replace("\\", "/")
                if not norm.startswith("Payload/"):
                    continue
                base = os.path.basename(norm)
                stem, ext = os.path.splitext(base)
                if ext.lower() == ".plist" and stem.lower() in removed_stems:
                    # 避免误删 Info.plist
                    if base.lower() != "info.plist":
                        removed_set.add(item.filename)
                        removed_plists.append(norm)

        # Pass 1c: 检测移除后变空的注入目录（如 Dylibs/ Tweaks/ DynamicLibraries/）
        removed_rpath_tails = set()
        if opt_empty_dirs:
            non_removed_files = [
                it.filename.replace("\\", "/")
                for it in infos
                if not it.is_dir() and it.filename not in removed_set
            ]
            for item in infos:
                if not item.is_dir():
                    continue
                norm = item.filename.replace("\\", "/").rstrip("/")
                base_lower = os.path.basename(norm).lower()
                if base_lower in INJECTION_DIR_NAMES:
                    has_remaining = any(f.startswith(norm + "/") for f in non_removed_files)
                    if not has_remaining:
                        removed_set.add(item.filename)
                        removed_empty_dirs.append(norm + "/")
                        removed_rpath_tails.add(os.path.basename(norm))

        # Pass 2: 写入新 ZIP，并对所有 Mach-O 做深度加载命令清理
        dangling_for_macho = dangling_names if opt_dangling else set()
        rpaths_for_macho = removed_rpath_tails if opt_rpath else set()

        # 先暂存 _CodeSignature 条目：仅在确认未修改任何内容时保留
        pending_codesign = []
        any_modified = bool(removed_files or removed_plists)

        with zipfile.ZipFile(out_path, "w") as zout:
            for item in infos:
                if item.filename in removed_set:
                    continue
                norm = item.filename.replace("\\", "/")
                if opt_codesign and ("/_CodeSignature/" in norm or norm.endswith("/_CodeSignature") or norm.endswith("/_CodeSignature/")):
                    pending_codesign.append(item)
                    continue

                new_info = _clone_zipinfo(item)
                if item.is_dir():
                    zout.writestr(new_info, b"")
                elif is_macho_candidate(item):
                    data = zin.read(item.filename)
                    patched, r_cmds, r_rpaths = strip_macho_load_commands(
                        data,
                        rules,
                        dangling_names=dangling_for_macho,
                        removed_rpath_tails=rpaths_for_macho,
                    )
                    if r_cmds or r_rpaths:
                        any_modified = True
                        macho_patches.append({
                            "file": norm,
                            "cmds": r_cmds,
                            "rpaths": r_rpaths,
                        })
                    zout.writestr(new_info, patched)
                else:
                    with zin.open(item, "r") as src, zout.open(new_info, "w", force_zip64=(item.file_size > 0xFFFFFFFF)) as dst:
                        shutil.copyfileobj(src, dst, config.HTTP_CHUNK_SIZE)

            # 如果实际发生任何文件删除或 Mach-O 修改，原签名必然失效；否则保留原签名
            if any_modified and pending_codesign:
                removed_codesign = True
            else:
                for cs_item in pending_codesign:
                    new_info = _clone_zipinfo(cs_item)
                    if cs_item.is_dir():
                        zout.writestr(new_info, b"")
                    else:
                        zout.writestr(new_info, zin.read(cs_item.filename))

    removed_cmd_count = sum(len(p["cmds"]) for p in macho_patches)
    removed_rpath_count = sum(len(p["rpaths"]) for p in macho_patches)
    return {
        "mode": "deep",
        "orig_size": orig_size,
        "new_size": os.path.getsize(out_path),
        "removed_files": sorted(set(removed_files)),
        "removed_plists": sorted(set(removed_plists)),
        "removed_empty_dirs": sorted(set(removed_empty_dirs)),
        "removed_codesign": removed_codesign,
        "macho_patches": macho_patches,
        "removed_cmd_count": removed_cmd_count,
        "removed_rpath_count": removed_rpath_count,
    }


def summarize_report(report):
    if report.get("mode") == "passthrough":
        return "原样搬运（未改插件） · {}".format(config.format_size(report.get("new_size")))
    n_files = len(report.get("removed_files") or [])
    n_plists = len(report.get("removed_plists") or [])
    n_cmds = report.get("removed_cmd_count") or 0
    n_rpaths = report.get("removed_rpath_count") or 0
    parts = ["删 {} 文件".format(n_files)]
    if n_plists:
        parts.append("{} plist".format(n_plists))
    parts.append("清 {} 命令".format(n_cmds))
    if n_rpaths:
        parts.append("{} rpath".format(n_rpaths))
    if report.get("removed_codesign"):
        parts.append("去旧签名")
    return " / ".join(parts) + " · {}".format(config.format_size(report.get("new_size")))


def scan_ipa(ipa_path):
    """非破坏性扫描 IPA 内的 dylib、framework、appex 以及主程序 Mach-O 加载命令。"""
    dylibs = []
    frameworks = set()
    appex = set()
    main_exec = ""
    main_loads = []
    main_rpaths = []
    has_codesign = False
    binary_loads = []

    with zipfile.ZipFile(ipa_path, "r") as zin:
        for item in zin.infolist():
            norm = item.filename.replace("\\", "/")
            if "/_CodeSignature/" in norm:
                has_codesign = True
            if not norm.startswith("Payload/") or item.is_dir():
                continue
            if norm.lower().endswith(".dylib"):
                name = os.path.basename(norm)
                dylibs.append({
                    "name": name,
                    "path": norm,
                    "size": item.file_size,
                    "suspicious": config.looks_suspicious_plugin(name),
                })
            parts = norm.split("/")
            for seg in parts:
                if seg.endswith(".framework"):
                    frameworks.add(seg)
                elif seg.endswith(".appex"):
                    appex.add(seg)

            if is_macho_candidate(item):
                is_main = norm.count("/") == 2
                if is_main or norm.lower().endswith(".dylib"):
                    try:
                        # 为避免读取极大可执行文件卡顿，限制扫描前 256MB
                        if item.file_size <= 256 * 1024 * 1024:
                            data = zin.read(item.filename)
                            lds, rps = inspect_macho_loads(data)
                            if is_main and lds:
                                main_exec = norm
                                main_loads = [
                                    {
                                        "path": l,
                                        "name": os.path.basename(l),
                                        "is_system": l.startswith(("/System/", "/usr/lib/libSystem", "/usr/lib/libc++", "/usr/lib/libobjc", "/usr/lib/swift/")),
                                        "suspicious": config.looks_suspicious_plugin(l),
                                    }
                                    for l in lds
                                ]
                                main_rpaths = rps
                            elif lds:
                                non_sys = [l for l in lds if not l.startswith(("/System/", "/usr/lib/libSystem", "/usr/lib/libc++", "/usr/lib/libobjc", "/usr/lib/swift/"))]
                                if non_sys:
                                    binary_loads.append({"file": norm, "loads": non_sys})
                    except Exception:
                        pass

    fw_list = [
        {"name": fw, "suspicious": config.looks_suspicious_plugin(fw)}
        for fw in sorted(frameworks)
    ]
    return {
        "main_exec": main_exec,
        "has_codesign": has_codesign,
        "dylibs": sorted(dylibs, key=lambda x: (not x["suspicious"], x["name"].lower())),
        "frameworks": sorted(fw_list, key=lambda x: (not x["suspicious"], x["name"].lower())),
        "appex": sorted(appex),
        "main_loads": [l for l in main_loads if not l["is_system"]],
        "main_rpaths": main_rpaths,
        "dylib_deps": binary_loads[:30],
    }


def read_ipa_info_plist(ipa_path):
    """从 Payload/*.app/Info.plist 读取真实的 bundleIdentifier / 名称 / 版本（支持 XML 与二进制 plist）。"""
    try:
        with zipfile.ZipFile(ipa_path, "r") as zin:
            target = None
            for item in zin.infolist():
                norm = item.filename.replace("\\", "/")
                if norm.startswith("Payload/") and norm.endswith(".app/Info.plist") and norm.count("/") == 2:
                    target = item
                    break
            if not target or target.file_size > 2 * 1024 * 1024:
                return {}
            data = plistlib.loads(zin.read(target.filename))
            if not isinstance(data, dict):
                return {}
            return {
                "bundle_id": str(data.get("CFBundleIdentifier") or "").strip(),
                "version": str(data.get("CFBundleShortVersionString") or data.get("CFBundleVersion") or "").strip(),
                "name": str(data.get("CFBundleDisplayName") or data.get("CFBundleName") or "").strip(),
            }
    except Exception:
        return {}

