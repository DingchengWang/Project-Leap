"""Lightweight localization checks; no GUI windows or scientific runtime."""
from __future__ import annotations

import ast
from collections import Counter
import json
import os
from pathlib import Path
import re
from string import Formatter
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication, QMessageBox
from leap_desktop import i18n

APP = None
CATALOG_PATH = ROOT / "app/leap_desktop/locales/en.json"
CATALOG_PATHS = {language: CATALOG_PATH.with_name(language + ".json") for language in ("en", "es")}


class LocaleManagerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Use the suite's QApplication when present; never install a core-only
        # singleton during test discovery that would block later widget tests.
        global APP
        APP = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="Leap-language-")
        self.home = Path(self.temp.name).resolve()
        self.manager = i18n.LocaleManager(self.home)

    def tearDown(self):
        if self.manager._installed_translator is not None:
            APP.removeTranslator(self.manager._installed_translator)
        self.temp.cleanup()

    def test_new_user_defaults_to_persisted_english(self):
        self.assertEqual(i18n.SUPPORTED_LANGUAGES, ("en", "es", "zh"))
        self.assertEqual(self.manager.language, "en")
        self.assertEqual(json.loads((self.home / "settings.json").read_text())["language"], "en")
        self.assertEqual(self.manager.translate("准备分析"), "Preparing analysis")

    def test_choice_survives_recreation_and_preserves_unrelated_settings(self):
        settings = self.home / "settings.json"
        settings.write_text(json.dumps({"schema_version": 1, "language": "en", "future_setting": "preserved"}))
        self.manager = i18n.LocaleManager(self.home)
        self.manager.set_language("zh")
        self.assertEqual(i18n.LocaleManager(self.home).language, "zh")
        self.assertEqual(json.loads(settings.read_text())["future_setting"], "preserved")
        self.assertEqual(self.manager.translate("准备分析"), "准备分析")

    def test_all_languages_survive_recreation_and_preserve_other_preferences(self):
        self.manager.set_preference("future_setting", {"path": "/tmp/设置/Mature.tif"})
        for language in ("es", "zh", "en", "es"):
            with self.subTest(language=language):
                self.manager.set_language(language)
                reopened = i18n.LocaleManager(self.home)
                self.assertEqual(reopened.language, language)
                self.assertEqual(reopened.preference("future_setting"), {"path": "/tmp/设置/Mature.tif"})
                self.assertEqual(reopened.translate("设置"), self.manager.translate("设置"))
                reopened.install_on(APP)
                try:
                    self.assertEqual(QCoreApplication.translate("Main", "设置"), self.manager.translate("设置"))
                finally:
                    APP.removeTranslator(reopened._installed_translator)

    def test_spanish_switch_refreshes_qt_buttons_and_english_source_labels(self):
        class Engine:
            calls = 0
            def retranslate(self):
                self.calls += 1
        engine = Engine()
        signals = []
        spanish = i18n.TranslationCatalog(language="es")
        self.manager.changed.connect(signals.append)
        self.manager.install_on(APP, engine)
        self.manager.set_language("es")
        self.assertEqual(QCoreApplication.translate("Main", "设置"), spanish.messages["设置"])
        self.assertEqual(self.manager.translate("Mature"), "Maduro")
        self.assertEqual(QCoreApplication.translate("QPlatformTheme", "&Yes"), "Sí")
        self.assertEqual(QCoreApplication.translate("QMessageBox", "Cancel"), "Cancelar")
        buttons = QMessageBox.StandardButton
        dialog = QMessageBox()
        dialog.setStandardButtons(buttons.Yes | buttons.No | buttons.Ok | buttons.Cancel | buttons.Save)
        for button, expected in ((buttons.Yes, "Sí"), (buttons.No, "No"), (buttons.Ok, "Aceptar"),
                                 (buttons.Cancel, "Cancelar"), (buttons.Save, "Guardar")):
            self.assertEqual(dialog.button(button).text(), expected)
        dialog.deleteLater()
        for language in ("zh", "en", "es"):
            self.manager.set_language(language)
            expected = "Maduro" if language == "es" else "Mature"
            self.assertEqual(self.manager.translate("Mature"), expected)
            self.assertEqual(QCoreApplication.translate("Main", "Mature"), expected)
        self.assertEqual(signals, ["es", "zh", "en", "es"])
        self.assertEqual(engine.calls, 5)
        self.assertEqual(self.manager.catalog.language, "en")  # Existing callers keep the English catalog.

    def test_qt_switch_refreshes_static_text_dynamic_text_and_buttons(self):
        class Engine:
            calls = 0
            def retranslate(self):
                self.calls += 1
        engine = Engine()
        signals = []
        self.manager.changed.connect(signals.append)
        self.manager.install_on(APP, engine)
        self.assertEqual(QCoreApplication.translate("Main", "设置"), "Settings")
        self.assertEqual(QCoreApplication.translate("Main", "Unknown source"), "Unknown source")
        self.manager.set_language("zh")
        self.assertEqual(QCoreApplication.translate("Main", "设置"), "设置")
        self.assertEqual(QCoreApplication.translate("QPlatformTheme", "&Yes"), "是")
        self.assertEqual(QCoreApplication.translate("QMessageBox", "Cancel"), "取消")
        self.assertEqual(QCoreApplication.translate("Main", "Cancel"), "Cancel")
        buttons = QMessageBox.StandardButton
        dialog = QMessageBox()
        dialog.setStandardButtons(buttons.Yes | buttons.No | buttons.Ok | buttons.Cancel)
        for button, expected in ((buttons.Yes, "是"), (buttons.No, "否"), (buttons.Ok, "确定"), (buttons.Cancel, "取消")):
            self.assertEqual(dialog.button(button).text(), expected)
        dialog.deleteLater()
        self.assertEqual(self.manager.translate("正在拆分 GFAP：3/9"), "正在拆分 GFAP：3/9")
        self.manager.set_language("en")
        self.assertEqual(QCoreApplication.translate("Main", "设置"), "Settings")
        self.assertEqual(QCoreApplication.translate("QPlatformTheme", "&Yes"), "&Yes")
        self.assertEqual(self.manager.translate("正在拆分 GFAP：3/9"), "Splitting GFAP: 3/9")
        self.assertEqual(signals, ["zh", "en"])
        self.assertEqual(engine.calls, 3)

    def test_failed_save_does_not_change_language_or_existing_file(self):
        before = (self.home / "settings.json").read_bytes()
        changed = []
        self.manager.changed.connect(changed.append)
        with mock.patch.object(i18n.os, "replace", side_effect=PermissionError("write blocked")):
            with self.assertRaises(PermissionError):
                self.manager.set_language("zh")
        self.assertEqual(self.manager.language, "en")
        self.assertEqual((self.home / "settings.json").read_bytes(), before)
        self.assertEqual(changed, [])
        self.assertFalse(list(self.home.glob(".settings-*.tmp")))

    def test_failed_spanish_save_keeps_the_active_translator_and_existing_file(self):
        self.manager.install_on(APP)
        previous = self.manager._installed_translator
        before = (self.home / "settings.json").read_bytes()
        changes = []
        self.manager.changed.connect(changes.append)
        with mock.patch.object(i18n.os, "replace", side_effect=PermissionError("write blocked")):
            with self.assertRaises(PermissionError):
                self.manager.set_language("es")
        self.assertEqual(self.manager.language, "en")
        self.assertIs(self.manager._installed_translator, previous)
        self.assertEqual(QCoreApplication.translate("Main", "设置"), "Settings")
        self.assertEqual((self.home / "settings.json").read_bytes(), before)
        self.assertEqual(changes, [])
        self.assertFalse(list(self.home.glob(".settings-*.tmp")))

    def test_missing_or_invalid_new_catalog_cannot_persist_language(self):
        self.manager.install_on(APP)
        previous = self.manager._installed_translator
        before = (self.home / "settings.json").read_bytes()
        with tempfile.TemporaryDirectory(prefix="leap-invalid-language-") as directory:
            root = Path(directory)
            with mock.patch.object(i18n, "resource_root", return_value=root):
                with self.assertRaises(FileNotFoundError):
                    self.manager.set_language("es")
                catalog = root / "app/leap_desktop/locales/es.json"
                catalog.parent.mkdir(parents=True)
                catalog.write_text(json.dumps({"schema_version": 1, "language": "es",
                                               "messages": {"通道 %1": "Canal %2"}}))
                with self.assertRaises(ValueError):
                    self.manager.set_language("es")
        self.assertEqual(self.manager.language, "en")
        self.assertIs(self.manager._installed_translator, previous)
        self.assertEqual((self.home / "settings.json").read_bytes(), before)

    def test_invalid_language_is_rejected_without_changing_settings(self):
        before = (self.home / "settings.json").read_bytes()
        with self.assertRaises(ValueError):
            self.manager.set_language("fr")
        self.assertEqual((self.home / "settings.json").read_bytes(), before)

    def test_damaged_settings_preserved_until_explicit_selection(self):
        path = self.home / "settings.json"
        path.write_text("{broken")
        self.manager = i18n.LocaleManager(self.home)
        self.assertEqual(self.manager.language, "en")
        self.assertTrue(self.manager.load_error)
        self.assertEqual(path.read_text(), "{broken")
        self.manager.set_language("en")
        self.assertEqual(json.loads(path.read_text())["language"], "en")
        self.assertFalse(self.manager.load_error)

    def test_settings_symlink_is_never_followed(self):
        target = self.home / "original.txt"
        target.write_text("keep")
        path = self.home / "settings.json"
        path.unlink()
        path.symlink_to(target)
        with self.assertRaises(ValueError):
            self.manager.set_language("zh")
        with self.assertRaises(ValueError):
            i18n.LocaleManager(self.home)
        self.assertEqual(target.read_text(), "keep")

    def test_templates_preserve_paths_biomarkers_dimensions_and_diagnostics(self):
        path = "/tmp/设置/脑切片 GFAP 01.tif"
        detail = "[Errno 13] permission denied: " + path
        self.assertEqual(self.manager.translate("组件含失效符号链接：" + path),
                         "The component contains a broken symbolic link: " + path)
        self.assertEqual(self.manager.translate("无法打开应用组件锁：" + detail),
                         "The application component lock could not be opened: " + detail)
        self.assertEqual(self.manager.translate(detail + "；未提交组件清理失败：" + path),
                         detail + "\nCleanup of uncommitted components failed: " + path)
        self.assertEqual(self.manager.translate("组件内容校验失败；安装源可能损坏。；本次新增 Fiji 回滚失败：" + detail),
                         "Component verification failed. The installation source may be damaged.\n"
                         "Rollback of the newly added Fiji component failed: " + detail)
        self.assertEqual(self.manager.translate(detail + "；未提交组件清理失败：" + path + "；本次新增 Fiji 回滚失败：" + path),
                         detail + "\nCleanup of uncommitted components failed: " + path +
                         "\nRollback of the newly added Fiji component failed: " + path)
        self.assertEqual(self.manager.translate("计算与比较 ROI 候选：已完成 90/90"),
                         "Computing and comparing ROI candidates: 90/90 complete")
        self.assertEqual(self.manager.translate("需要明确的 Z、Y、X 轴及可选 C/T 轴；实际 axes=TCZYX, shape=(2, 4, 8, 512, 512)。"),
                         "Explicit Z, Y, X axes with optional C/T axes are required; actual axes=TCZYX, shape=(2, 4, 8, 512, 512).")
        for value in (path, "DAPI", "eGFP", "GFAP", "KCNN2", "KCNJ10", "Ignore", "RAW LOG: 准备分析", "用户自定义中文诊断"):
            self.assertEqual(self.manager.translate(value), value)

    def test_every_language_preserves_raw_values_and_unmatched_diagnostics(self):
        raw_values = ("/tmp/设置/Mature GFAP 01.tif", "DAPI", "eGFP", "GFAP", "KCNN2", "KCNJ10",
                      "Ignore", "cell-counting", "page:analysis", "age:mature", "#12AB34", "C1", "TCZYX",
                      "RAW LOG: 准备分析", "用户自定义中文诊断", "FATAL: /tmp/设置/Mature GFAP 01.tif", 128, None)
        for language in i18n.SUPPORTED_LANGUAGES:
            self.manager.set_language(language)
            for value in raw_values:
                with self.subTest(language=language, value=value):
                    self.assertEqual(self.manager.translate(value), value)


class CatalogValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="leap-catalog-validation-")
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "es.json"
        self.value = {"schema_version": 1, "language": "es", "messages": {"设置": "Ajustes", "通道 %1": "Canal %1"},
                      "templates": [{"source": "问题：{detail}；原始路径：{path}",
                                     "target": "Problema: {detail}; ruta original: {path}", "translate_fields": ["detail"]}]}

    def load(self, value=None, language="es"):
        self.path.write_text(json.dumps(self.value if value is None else value, ensure_ascii=False), encoding="utf-8")
        return i18n.TranslationCatalog(self.path, language=language)

    def test_catalog_language_is_explicit_and_default_path_call_stays_english(self):
        self.assertEqual(self.load().language, "es")
        with self.assertRaises(ValueError):
            self.load(language="en")
        self.value["language"] = "en"
        self.path.write_text(json.dumps(self.value))
        self.assertEqual(i18n.TranslationCatalog(self.path).language, "en")
        with self.assertRaises(ValueError):
            self.load(language="zh")

    def test_invalid_placeholders_and_template_contracts_are_rejected(self):
        invalid = [
            {**self.value, "messages": {"通道 %1": "Canal %2"}},
            {**self.value, "messages": {"通道 %1": "Canal %1 %1"}},
            {**self.value, "messages": {"通道 %1": ""}},
            {**self.value, "templates": {}},
        ]
        for template in (
            {"source": "路径：{path}", "target": "Ruta: {other}"},
            {"source": "路径：{path}", "target": "Ruta: {path} {path}"},
            {"source": "路径：{path}", "target": "Ruta: {path!r}"},
            {"source": "通道 %1：{path}", "target": "Canal %2: {path}"},
            {"source": "路径：{path}", "target": "Ruta: {path}", "translate_fields": ["other"]},
            {"source": "路径：{path}", "target": "Ruta: {path}", "translate_fields": "path"},
            {"source": "路径：{path}", "target": "Ruta: {path}", "translate_fields": ["path", "path"]},
            {"source": "{path}", "target": "{path}"},
        ):
            invalid.append({**self.value, "templates": [template]})
        invalid.append({**self.value, "templates": self.value["templates"] * 2})
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.load(value)

    def test_templates_translate_only_audited_fields_and_preserve_source_boundaries(self):
        catalog = self.load()
        path = "/tmp/设置/原始路径：DAPI {path} #A0B1C2.tif"
        self.assertEqual(catalog.translate("问题：设置；原始路径：" + path),
                         "Problema: Ajustes; ruta original: " + path)
        for value in (path, "DAPI", "RAW LOG: 设置", "custom: 问题：设置；原始路径：" + path):
            self.assertEqual(catalog.translate(value), value)

    def test_spanish_standard_buttons_are_scoped_to_qt_button_contexts(self):
        translator = i18n._CatalogTranslator(self.load(), None, i18n._QT_ES_BUTTONS)
        for source, expected in i18n._QT_ES_BUTTONS.items():
            for context in i18n._QT_BUTTON_CONTEXTS:
                self.assertEqual(translator.translate(context, source), expected)
            self.assertEqual(translator.translate("ScientificWorker", source), source)


class CatalogCoverageTests(unittest.TestCase):
    def setUp(self):
        self.raw_catalogs = {language: json.loads(path.read_text()) for language, path in CATALOG_PATHS.items()}
        self.catalogs = {language: i18n.TranslationCatalog(language=language) for language in CATALOG_PATHS}
        self.raw = self.raw_catalogs["en"]
        self.catalog = self.catalogs["en"]

    def test_catalog_is_loaded_from_resource_root_and_missing_catalog_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with mock.patch.object(i18n, "resource_root", return_value=root):
                with self.assertRaises(FileNotFoundError):
                    i18n.TranslationCatalog()
                for language, source in CATALOG_PATHS.items():
                    destination = root / "app/leap_desktop/locales" / (language + ".json")
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(source.read_bytes())
                    self.assertEqual(i18n.TranslationCatalog(language=language).translate("设置"),
                                     self.catalogs[language].messages["设置"])

    def test_all_catalogs_cover_qml_and_native_display_sources(self):
        found = []
        for path in (ROOT / "app/leap_desktop/qml").rglob("*.qml"):
            for match in re.finditer(r'qsTr\(\s*("(?:[^"\\]|\\.)*")\s*\)', path.read_text()):
                source = json.loads(match.group(1))
                found.append(source)
                for language, catalog in self.catalogs.items():
                    self.assertIn(source, catalog.messages, (language, path, source))
                    target = catalog.messages[source]
                    self.assertEqual(Counter(i18n._QT_PLACEHOLDERS.findall(source)),
                                     Counter(i18n._QT_PLACEHOLDERS.findall(target)), (language, source))
                    self.assertFalse(re.search(r"[\u4e00-\u9fff]", target), (language, source))
        native_path = ROOT / "app/leap_desktop/native_style.py"
        native_tree = ast.parse(native_path.read_text())
        native_sources = set()
        for function in native_tree.body:
            if isinstance(function, ast.FunctionDef) and function.name in ("navigation_state", "age_state"):
                for node in ast.walk(function):
                    if (isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant)
                            and isinstance(node.args[0].value, str)
                            and ((isinstance(node.func, ast.Name) and node.func.id == "translate")
                                 or (isinstance(node.func, ast.Attribute) and node.func.attr == "translate"))):
                        native_sources.add(node.args[0].value)
                    elif isinstance(node, ast.Constant) and isinstance(node.value, str) and re.search(r"[\u4e00-\u9fff]", node.value):
                        native_sources.add(node.value)
        for source in native_sources:
            for language, catalog in self.catalogs.items():
                self.assertIn(source, catalog.messages, (language, native_path, source))
                self.assertFalse(re.search(r"[\u4e00-\u9fff]", catalog.messages[source]), (language, source))
        self.assertTrue({"Mature", "Neonatal"}.issubset(native_sources))
        self.assertTrue({"设置", "功能与维护", "分析工作台", "任务与结果"}.issubset(set(found) | native_sources))

    def test_catalog_keys_template_fields_and_audited_recursion_agree(self):
        english = self.raw_catalogs["en"]
        spanish = self.raw_catalogs["es"]
        self.assertEqual(set(english["messages"]), set(spanish["messages"]))
        originals = {entry["source"]: entry for entry in english["templates"]}
        translated = {entry["source"]: entry for entry in spanish["templates"]}
        self.assertEqual(set(originals), set(translated))
        formatter = Formatter()
        for language, raw in self.raw_catalogs.items():
            for source, target in raw["messages"].items():
                self.assertEqual(Counter(i18n._QT_PLACEHOLDERS.findall(source)),
                                 Counter(i18n._QT_PLACEHOLDERS.findall(target)), (language, source))
            for entry in raw["templates"]:
                source_fields = Counter(name for _, name, _, _ in formatter.parse(entry["source"]) if name is not None)
                target_fields = Counter(name for _, name, _, _ in formatter.parse(entry["target"]) if name is not None)
                self.assertEqual(source_fields, target_fields, (language, entry["source"]))
                self.assertEqual(set(entry.get("translate_fields", [])),
                                 set(originals[entry["source"]].get("translate_fields", [])), (language, entry["source"]))
                self.assertFalse(re.search(r"[\u4e00-\u9fff]", entry["target"]), (language, entry["source"]))

    def test_english_source_labels_preserve_existing_english_and_chinese(self):
        for source in ("Mature", "Neonatal", "Astrocyte: %1", "High Likelihood: %1", "Unrecognized: %1", "Neurons: %1"):
            self.assertEqual(self.catalog.messages[source], source)
            self.assertIn(source, self.catalogs["es"].messages)

    def test_qml_chinese_text_is_wrapped_except_language_self_name(self):
        for path in (ROOT / "app/leap_desktop/qml").rglob("*.qml"):
            source = path.read_text()
            for match in re.finditer(r'"(?:[^"\\]|\\.)*"', source):
                value = json.loads(match.group())
                if re.search(r"[\u4e00-\u9fff]", value) and value != "中文":
                    prefix = source[max(0, match.start() - 80):match.start()]
                    self.assertRegex(prefix, r"qsTr\(\s*$", (path, value))

    def test_qml_owned_english_display_literals_are_wrapped(self):
        # Stable branding and technical identifiers are deliberately untranslated.
        stable = {"Project Leap", "Project Leap · v", "CPU", "GPU", "SWAP  ", "MIP", "C", "TIFF"}
        display_property = re.compile(
            r'(?:\b(?:text|title|placeholderText)|Accessible\.(?:name|description)|ToolTip\.text)\s*:\s*("(?:[^"\\]|\\.)*")')
        for path in (ROOT / "app/leap_desktop/qml").rglob("*.qml"):
            for match in display_property.finditer(path.read_text()):
                value = json.loads(match.group(1))
                if re.search(r"[A-Za-z]", value):
                    self.assertIn(value, stable, (path, value))

    def test_owned_python_messages_and_fstrings_have_catalog_coverage(self):
        templates = [item["source"] for item in self.raw["templates"]]
        for path in sorted((ROOT / "app/leap_desktop").glob("*.py")):
            name = path.name
            tree = ast.parse(path.read_text())
            parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and re.search(r"[\u4e00-\u9fff]", node.value):
                    if name == "i18n.py" and node.value in i18n._QT_ZH_BUTTONS.values():
                        continue
                    ancestor = parents.get(node)
                    raw_log = False
                    while ancestor is not None:
                        if isinstance(ancestor, ast.Call) and isinstance(ancestor.func, ast.Attribute) and ancestor.func.attr == "_append_log":
                            raw_log = True
                            break
                        ancestor = parents.get(ancestor)
                    if isinstance(parents.get(node), ast.JoinedStr) or raw_log:
                        continue
                    with self.subTest(file=name, line=node.lineno, text=node.value):
                        for language, catalog in self.catalogs.items():
                            self.assertTrue(node.value in catalog.messages or any(node.value in source for source in templates), language)
                elif isinstance(node, ast.JoinedStr):
                    sample = "".join(str(value.value) if isinstance(value, ast.Constant) else "VALUE" for value in node.values)
                    if re.search(r"[\u4e00-\u9fff]", sample):
                        with self.subTest(file=name, line=node.lineno, text=sample):
                            for language, catalog in self.catalogs.items():
                                self.assertFalse(re.search(r"[\u4e00-\u9fff]", catalog.translate(sample)), language)
                elif (isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant)
                      and isinstance(node.args[0].value, str) and isinstance(node.func, ast.Attribute)
                      and node.func.attr == "translate"):
                    for language, catalog in self.catalogs.items():
                        self.assertTrue(node.args[0].value in catalog.messages,
                                        (language, name, node.lineno, node.args[0].value))


if __name__ == "__main__":
    unittest.main()
