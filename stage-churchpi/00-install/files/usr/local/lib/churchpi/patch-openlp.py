#!/usr/bin/python3
"""Extract the pinned upstream importer; do not reimplement settings semantics."""
import ast
import hashlib
from pathlib import Path

SOURCE = Path("/usr/lib/python3/dist-packages/openlp/core/ui/mainwindow.py")
EXPECTED = "409528d1df0ed1d45441bb4263f6bbf1ae1bd0abb54e6cd7b5aa78a76df63c93"
MARKER = "# ChurchPi built-in importer adapter v1\n"
SERVICE = SOURCE.with_name("servicemanager.py")
SERVICE_EXPECTED = "cc7f1e7046422d50448ab20e6d18dde73d9b156f5d65d56aeb88db8e77aabc73"
SERVICE_MARKER = "# ChurchPi headless service errors v1\n"


def transform(source):
    if hashlib.sha256(source.encode()).hexdigest() != EXPECTED:
        raise ValueError("Unsupported OpenLP mainwindow.py; refusing to patch")
    tree = ast.parse(source)
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef)
               and node.name == "MainWindow")
    method = next(node for node in cls.body if isinstance(node, ast.FunctionDef)
                  and node.name == "on_settings_import_item_clicked")
    lines = source.splitlines(keepends=True)
    original = "".join(lines[method.lineno - 1:method.end_lineno])
    split = original.index("        setting_sections = []")
    handler = original[:split] + "        return self.import_settings_file(import_file_path)\n"
    core = original[split:]
    # Keep upstream validation/migration/copy logic intact; only adapt UI boundaries.
    core = core.replace("QtWidgets.QMessageBox.critical(self,",
                        "self.churchpi_import_message(interactive, True,")
    core = core.replace("QtWidgets.QMessageBox.information(self,",
                        "self.churchpi_import_message(interactive, False,")
    ending = "        self.clean_up()\n        QtCore.QCoreApplication.exit()"
    if core.count(ending) != 1:
        raise ValueError("Unexpected upstream import shutdown")
    core = core.replace(ending,
                        "        if interactive:\n"
                        "            self.clean_up()\n"
                        "            QtCore.QCoreApplication.exit()\n"
                        "        return True")
    adapter = (
        "\n\n    def churchpi_import_message(self, interactive, error, title, message, *args):\n"
        "        if not interactive:\n"
        "            if error:\n"
        "                raise ValueError(message)\n"
        "            return\n"
        "        method = QtWidgets.QMessageBox.critical if error else QtWidgets.QMessageBox.information\n"
        "        return method(self, title, message, *args)\n\n"
        "    def import_settings_file(self, import_file_path, interactive=True):\n"
        + core + "\n")
    lines[method.lineno - 1:method.end_lineno] = [handler + adapter]
    result = MARKER + "".join(lines)
    compile(result, str(SOURCE), "exec")
    return result


def transform_service(source):
    if hashlib.sha256(source.encode()).hexdigest() != SERVICE_EXPECTED:
        raise ValueError("Unsupported OpenLP servicemanager.py; refusing to patch")
    tree = ast.parse(source)
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef)
               and node.name == "ServiceManager")
    method = next(node for node in cls.body if isinstance(node, ast.FunctionDef)
                  and node.name == "load_file")
    lines = source.splitlines(keepends=True)
    body = "".join(lines[method.lineno - 1:method.end_lineno])
    body = body.replace("def load_file(self, file_path):",
                        "def load_file(self, file_path, *, churchpi=False):")
    body = body.replace("except (NameError, OSError, ValidationError, zipfile.BadZipFile):",
                        "except (NameError, OSError, ValidationError, zipfile.BadZipFile,"
                        " ValueError, KeyError, TypeError) as error:")
    needle = "            critical_error_message_box("
    if body.count(needle) != 1:
        raise ValueError("Unexpected upstream service error handling")
    body = body.replace(needle,
                        "            if churchpi:\n"
                        "                self.main_window.finished_progress_bar()\n"
                        "                raise ValueError('Unable to load service: ' + str(error)) from error\n"
                        + needle)
    body += "\n        return True\n"
    lines[method.lineno - 1:method.end_lineno] = [body]
    result = SERVICE_MARKER + "".join(lines)
    compile(result, str(SERVICE), "exec")
    return result


def install(path, marker, transformation):
    source = path.read_text()
    if source.startswith(marker):
        # A previous build may resume; verify the exact generated adapter as well.
        original = path.with_suffix(".py.churchpi-original").read_text()
        if source != transformation(original):
            raise ValueError("Modified ChurchPi OpenLP adapter")
        return
    result = transformation(source)
    path.with_suffix(".py.churchpi-original").write_text(source)
    path.write_text(result)


def main():
    install(SOURCE, MARKER, transform)
    install(SERVICE, SERVICE_MARKER, transform_service)


if __name__ == "__main__":
    main()
