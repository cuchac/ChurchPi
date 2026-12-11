"""Shared upload validation used before OpenLP changes the current service."""
import json
from pathlib import PurePosixPath
import shutil
import stat
from zipfile import ZipFile

MAX_UPLOAD = 512 * 1024 * 1024
MAX_EXPANDED = 2 * 1024 * 1024 * 1024


def validate_theme(path):
    """Check an .otz theme archive before OpenLP extracts it into its data folder."""
    with ZipFile(path) as archive:
        entries = archive.infolist()
        if not entries or len(entries) > 500:
            raise ValueError("Invalid theme archive")
        names = set()
        size = 0
        for entry in entries:
            name = entry.filename
            parts = PurePosixPath(name).parts
            if (name.startswith("/") or "\\" in name or ".." in parts or "\x00" in name
                    or ":" in name or name in names
                    or stat.S_ISLNK(entry.external_attr >> 16) or entry.flag_bits & 1):
                raise ValueError("Unsafe theme archive")
            names.add(name)
            size += entry.file_size
        if size > 256 * 1024 * 1024 or size > shutil.disk_usage(path.parent).free // 2:
            raise ValueError("Theme is too large")
        lower = [e.filename.lower() for e in entries]
        json_count = sum(n.endswith(".json") for n in lower)
        xml_count = sum(n.endswith(".xml") for n in lower)
        # OpenLP accepts exactly one JSON description, or (legacy) exactly one XML one.
        if not (json_count == 1 or (json_count == 0 and xml_count == 1)):
            raise ValueError("Expected exactly one OpenLP theme description")
        if archive.testzip() is not None:
            raise ValueError("Corrupt theme archive")


def validate_service(path):
    with ZipFile(path) as archive:
        entries = archive.infolist()
        if len(entries) > 20000:
            raise ValueError("Too many files in service")
        size = 0
        names = set()
        for entry in entries:
            name = entry.filename
            parts = PurePosixPath(name).parts
            if (not parts or name.startswith("/") or ".." in parts or "\\" in name
                    or ":" in name or "\x00" in name or name in names
                    or stat.S_ISLNK(entry.external_attr >> 16) or entry.flag_bits & 1):
                raise ValueError("Unsafe service archive")
            names.add(name)
            size += entry.file_size
        if size > MAX_EXPANDED or size + MAX_UPLOAD > shutil.disk_usage(path.parent).free:
            raise ValueError("Service is too large or disk space is insufficient")
        metadata = [e for e in entries if e.filename.endswith(".osj")]
        if len(metadata) != 1 or metadata[0].file_size > 16 * 1024 * 1024:
            raise ValueError("Expected one OpenLP JSON service description")
        items = json.loads(archive.read(metadata[0]))
        if not isinstance(items, list) or not items or not all(isinstance(i, dict) for i in items):
            raise ValueError("Invalid OpenLP service description")
        core = items[0].get("openlp_core")
        if (not isinstance(core, dict) or core.get("openlp-servicefile-version") != 3
                or core.get("lite-service", False)):
            raise ValueError("Upload a full OpenLP 3 .osz service, not a lite service")
        if any("serviceitem" not in item or not isinstance(item["serviceitem"], dict)
               for item in items[1:]):
            raise ValueError("Invalid service items")
        for item in items[1:]:
            service = item["serviceitem"]
            header = service.get("header")
            required = {"title", "name", "type", "theme", "footer", "audit",
                        "notes", "from_plugin", "capabilities"}
            if (not isinstance(header, dict) or not required <= header.keys()
                    or not isinstance(service.get("data"), list)
                    or not all(isinstance(slide, dict) for slide in service["data"])):
                raise ValueError("Invalid service item header or slides")
        if archive.testzip() is not None:
            raise ValueError("Corrupt service archive")
