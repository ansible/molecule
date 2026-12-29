#  Copyright (c) 2015-2018 Cisco Systems, Inc.
#
#  Permission is hereby granted, free of charge, to any person obtaining a copy
#  of this software and associated documentation files (the "Software"), to
#  deal in the Software without restriction, including without limitation the
#  rights to use, copy, modify, merge, publish, distribute, sublicense, and/or
#  sell copies of the Software, and to permit persons to whom the Software is
#  furnished to do so, subject to the following conditions:
#
#  The above copyright notice and this permission notice shall be included in
#  all copies or substantial portions of the Software.
#
#  THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
#  IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
#  FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
#  AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
#  LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
#  FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
#  DEALINGS IN THE SOFTWARE.
"""Test the util module."""

# pylint: disable=too-many-lines

from __future__ import annotations

import binascii
import logging
import os
import sys
import tempfile

from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest
import yaml

from molecule import util
from molecule.constants import MOLECULE_COLLECTION_GLOB, MOLECULE_HEADER
from molecule.exceptions import ConfigLoadError, MoleculeError


if TYPE_CHECKING:
    from collections.abc import MutableMapping

    from molecule.app import App
    from molecule.types import Options


def test_print_environment_vars(  # noqa: D103
    caplog: pytest.LogCaptureFixture,
) -> None:
    env = {
        "ANSIBLE_FOO": "foo",
        "ANSIBLE_BAR": "bar",
        "ANSIBLE": "",
        "MOLECULE_FOO": "foo",
        "MOLECULE_BAR": "bar",
        "MOLECULE": "",
    }

    with caplog.at_level(logging.DEBUG):
        util.print_environment_vars(env)

    # Check that the expected debug messages were logged
    assert "ANSIBLE ENVIRONMENT:" in caplog.text
    assert "MOLECULE ENVIRONMENT:" in caplog.text
    assert "SHELL REPLAY:" in caplog.text
    assert "ANSIBLE_BAR: bar" in caplog.text
    assert "ANSIBLE_FOO: foo" in caplog.text
    assert "MOLECULE_BAR: bar" in caplog.text
    assert "MOLECULE_FOO: foo" in caplog.text


def test_sysexit() -> None:  # noqa: D103
    with pytest.raises(SystemExit) as e:
        util.sysexit()

    assert e.value.code == 1


def test_sysexit_with_custom_code() -> None:  # noqa: D103
    with pytest.raises(SystemExit) as e:
        util.sysexit(2)

    assert e.value.code == 2  # noqa: PLR2004


def test_sysexit_with_message(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Tests the sysexit_with_message function.

    Args:
        caplog: The log capture fixture.
    """
    message = "This should appear in the logs."
    with pytest.raises(SystemExit) as e:
        util.sysexit_with_message(message, 0)

    assert e.value.code == 0
    assert message in caplog.text


def test_sysexit_from_exception() -> None:
    """Tests the sysexit_from_exception function."""
    exc = MoleculeError(message="Test exception", code=3)
    with pytest.raises(SystemExit) as e:
        util.sysexit_from_exception(exc)

    assert e.value.code == exc.code


def test_run_command(app: App) -> None:  # noqa: D103
    cmd = ["ls"]
    x = app.run_command(cmd)

    assert x.returncode == 0


def test_run_command_with_debug(  # noqa: D103
    caplog: pytest.LogCaptureFixture,
    app: App,
) -> None:
    env = {"ANSIBLE_FOO": "foo", "MOLECULE_BAR": "bar"}
    with caplog.at_level(logging.DEBUG):
        app.run_command(["ls"], debug=True, env=env)

    # Check that environment variables were logged
    assert "ANSIBLE ENVIRONMENT:" in caplog.text
    assert "ANSIBLE_FOO: foo" in caplog.text
    assert "MOLECULE ENVIRONMENT:" in caplog.text
    assert "MOLECULE_BAR: bar" in caplog.text
    assert "SHELL REPLAY:" in caplog.text


def test_run_command_baked_cmd_env(app: App) -> None:  # noqa: D103
    cmd = ["printenv", "myvar"]
    result = app.run_command(cmd, env={"myvar": "value2"})
    assert result.returncode == 0

    cmd = ["printenv", "myvar2"]
    result = app.run_command(cmd, env={"myvar2": "value2"})
    assert result.returncode == 0

    # negative test
    cmd = ["printenv", "myvar"]
    result = app.run_command(cmd)
    assert result.returncode == 1


def test_run_command_with_debug_handles_no_env(  # noqa: D103
    caplog: pytest.LogCaptureFixture,
    app: App,
) -> None:
    cmd = ["ls"]
    with caplog.at_level(logging.DEBUG):
        app.run_command(cmd, debug=True)

    # When env is empty, print_environment_vars should not log anything
    # since the function has an early return when env is None/empty
    assert "ANSIBLE ENVIRONMENT:" not in caplog.text
    assert "MOLECULE ENVIRONMENT:" not in caplog.text


def test_os_walk(test_cache_path: Path) -> None:  # noqa: D103
    scenarios = ["scenario1", "scenario2", "scenario3"]
    mol_dir = test_cache_path / "molecule"
    for scenario in scenarios:
        scenario_directory = mol_dir / scenario
        molecule_file = scenario_directory / "molecule.yml"
        os.makedirs(scenario_directory, exist_ok=True)  # noqa: PTH103
        util.write_file(str(molecule_file), "")

    result = list(util.os_walk(mol_dir, "molecule.yml"))
    assert len(result) == 3  # noqa: PLR2004


def test_render_template() -> None:  # noqa: D103
    template = "{{ foo }} = {{ bar }}"

    assert util.render_template(template, foo="foo", bar="bar") == "foo = bar"


def test_render_template_quoted() -> None:  # noqa: D103
    template = """
    {{ 'url = "quoted_str"' }}
    """.strip()

    assert util.render_template(template) == 'url = "quoted_str"'


def test_write_file(test_cache_path: Path) -> None:
    """Test the `write_file` function.

    Args:
        test_cache_path: The path to the test cache directory for the test.
    """
    dest_file = test_cache_path / "test_util_write_file.tmp"
    contents = binascii.b2a_hex(os.urandom(15)).decode("utf-8")
    util.write_file(str(dest_file), contents)
    with dest_file.open() as stream:
        data = stream.read()
    x = f"# Molecule managed\n\n{contents}"
    assert x == data


def test_atomic_write_file(test_cache_path: Path) -> None:
    """Atomic write produces the same content as write_file and leaves no temp file.

    Args:
        test_cache_path: The path to the test cache directory for the test.
    """
    dest_file = test_cache_path / "test_util_atomic_write_file.tmp"
    contents = binascii.b2a_hex(os.urandom(15)).decode("utf-8")
    util.atomic_write_file(str(dest_file), contents)
    assert dest_file.read_text() == f"# Molecule managed\n\n{contents}"
    assert [p.name for p in test_cache_path.iterdir()] == [dest_file.name]


def test_atomic_write_file_never_truncates_target(
    test_cache_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A concurrent reader never sees a partial file: the target is swapped whole.

    Args:
        test_cache_path: The path to the test cache directory for the test.
        monkeypatch: Pytest monkeypatch fixture.
    """
    dest_file = test_cache_path / "state.yml"
    util.atomic_write_file(dest_file, "old", header="")

    observed: list[str] = []
    real_replace = Path.replace

    def spy(self: Path, target: str | Path) -> Path:
        observed.append(Path(target).read_text())
        return real_replace(self, target)

    monkeypatch.setattr(Path, "replace", spy)
    util.atomic_write_file(dest_file, "new", header="")

    assert observed == ["old"]
    assert dest_file.read_text() == "new"


def test_atomic_write_file_cleans_up_on_error(
    test_cache_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed replace leaves the original intact and drops no temp file behind.

    Args:
        test_cache_path: The path to the test cache directory for the test.
        monkeypatch: Pytest monkeypatch fixture.
    """
    dest_file = test_cache_path / "state.yml"
    util.atomic_write_file(dest_file, "old", header="")

    def boom(self: Path, target: str | Path) -> Path:
        raise OSError

    monkeypatch.setattr(Path, "replace", boom)
    with pytest.raises(OSError):  # noqa: PT011
        util.atomic_write_file(dest_file, "new", header="")

    assert dest_file.read_text() == "old"
    assert [p.name for p in test_cache_path.iterdir()] == [dest_file.name]


def test_molecule_prepender(tmp_path: Path) -> None:  # noqa: D103
    fname = tmp_path / "some.txt"
    fname.write_text("foo bar")
    x = f"{MOLECULE_HEADER}\n\nfoo bar"
    util.file_prepender(str(fname))
    assert x == fname.read_text()


def test_safe_dump() -> None:  # noqa: D103
    x = """
---
foo: bar
""".lstrip()

    assert x == util.safe_dump({"foo": "bar"})


def test_safe_dump_with_increase_indent() -> None:  # noqa: D103
    data = {"foo": [{"foo": "bar", "baz": "zzyzx"}]}

    x = """
---
foo:
  - baz: zzyzx
    foo: bar
""".lstrip()
    assert x == util.safe_dump(data)


def test_safe_load() -> None:  # noqa: D103
    assert util.safe_load("foo: bar") == {"foo": "bar"}


def test_safe_load_returns_empty_dict_on_empty_string() -> None:  # noqa: D103
    assert util.safe_load("") == {}


def test_safe_load_exits_when_cannot_parse() -> None:  # noqa: D103
    data = """
---
%foo:
""".strip()

    with pytest.raises(MoleculeError) as e:
        util.safe_load(data)

    assert e.value.code == 1


def test_safe_load_exits_on_unsupported_yaml_tag() -> None:
    """An unsupported YAML tag raises a MoleculeError naming the tag.

    Regression test for a `!unsafe` (or any unknown) tag causing an unhandled
    traceback rather than a readable error.
    """
    data = 'foo: !unsafe "{{ bar }}"'

    with pytest.raises(MoleculeError) as e:
        util.safe_load(data)

    assert e.value.code == 1
    assert "!unsafe" in e.value.message
    assert "not supported" in e.value.message


def test_safe_load_exits_on_yaml_syntax_error() -> None:
    """A malformed document raises a clean MoleculeError, not a traceback.

    `ParserError` is not a `ScannerError`, so it previously escaped uncaught.
    """
    with pytest.raises(MoleculeError) as e:
        util.safe_load("foo: [unclosed", filename="molecule.yml")

    assert e.value.code == 1
    assert "molecule.yml" in e.value.message


def test_safe_load_error_includes_filename() -> None:
    """The failure message names the source file when one is provided."""
    with pytest.raises(MoleculeError) as e:
        util.safe_load("foo: !unsafe bar", filename="molecule.yml")

    assert "molecule.yml" in e.value.message


def test_safe_load_raises_config_load_error() -> None:
    """A parse failure raises ConfigLoadError, still a MoleculeError for callers.

    Callers that only care about "something went wrong" keep catching
    MoleculeError, while ``command.base`` can tell a malformed file apart from
    an absent one.
    """
    with pytest.raises(ConfigLoadError) as e:
        util.safe_load("foo: !unsafe bar")

    assert isinstance(e.value, MoleculeError)
    assert e.value.code == 1


def test_safe_load_reports_non_tag_constructor_error() -> None:
    """A ConstructorError that is not an unknown tag keeps its own detail.

    The unknown-tag message is specific to the "constructor for the tag" case;
    any other construction failure (here an unhashable list key) must fall back
    to PyYAML's own reason rather than claiming a tag is unsupported.
    """
    data = "? [1, 2]\n: value"

    with pytest.raises(ConfigLoadError) as e:
        util.safe_load(data, filename="molecule.yml")

    assert "molecule.yml" in e.value.message
    assert "unhashable" in e.value.message
    assert "not supported" not in e.value.message


def test_safe_load_error_includes_yaml_context() -> None:
    """Both halves of PyYAML's reason (context and problem) reach the message.

    PyYAML splits some errors across ``context`` and ``problem``; keeping only
    one half yields a cropped, cryptic message.
    """
    data = "---\na: 1\n---\nb: 2\n"

    with pytest.raises(ConfigLoadError) as e:
        util.safe_load(data, filename="molecule.yml")

    assert "single document" in e.value.message
    assert "another document" in e.value.message


def test_safe_load_file_reports_filename(tmp_path: Path) -> None:
    """safe_load_file names the offending file and tag in its error.

    Args:
        tmp_path: pytest temporary-directory fixture.
    """
    bad_file = tmp_path / "molecule.yml"
    bad_file.write_text('foo: !unsafe "{{ bar }}"')

    with pytest.raises(ConfigLoadError) as e:
        util.safe_load_file(bad_file)

    assert str(bad_file) in e.value.message
    assert "!unsafe" in e.value.message


def test_safe_load_file(test_cache_path: Path) -> None:
    """Test the `safe_load_file` function.

    Args:
        test_cache_path: The path to the test cache directory for the test.
    """
    path = test_cache_path / "test_safe_load_file.yml"
    util.write_file(str(path), "foo: bar")

    assert util.safe_load_file(str(path)) == {"foo": "bar"}


def test_instance_with_scenario_name() -> None:  # noqa: D103
    assert util.instance_with_scenario_name("foo", "bar") == "foo-bar"


def test_verbose_flag() -> None:  # noqa: D103
    options: Options = {"verbose": True, "v": True}

    assert util.verbose_flag(options) == ["-v"]
    # pylint: disable=use-implicit-booleaness-not-comparison
    assert options == {}


def test_verbose_flag_extra_verbose() -> None:  # noqa: D103
    options: Options = {"verbose": True, "vvv": True}

    assert util.verbose_flag(options) == ["-vvv"]
    # pylint: disable=use-implicit-booleaness-not-comparison
    assert options == {}


def test_verbose_flag_preserves_verbose_option() -> None:  # noqa: D103
    options: Options = {"verbose": True}

    assert not util.verbose_flag(options)
    assert options == {"verbose": True}


def test_filter_verbose_permutation() -> None:  # noqa: D103
    options: Options = {
        "v": True,
        "vv": True,
        "vvv": True,
        "vfoo": True,
        "foo": True,
        "bar": True,
    }

    x = {"vfoo": True, "foo": True, "bar": True}
    assert x == util.filter_verbose_permutation(options)


def test_abs_path() -> None:
    """Test the `abs_path` function."""
    test_dir = "/foo/../foo"
    assert util.abs_path(test_dir) == "/foo"


def test_abs_path_with_path() -> None:
    """Test the `abs_path` function."""
    test_dir = Path("/foo/../foo")
    assert util.abs_path(test_dir) == Path("/foo")


def test_abs_path_with_empty_path() -> None:
    """Test the `abs_path` function with an empty path."""
    assert util.abs_path("") == ""


def test_abs_path_with_symlink() -> None:
    """Test the `abs_path` function not resolving symlinks."""
    with tempfile.NamedTemporaryFile() as tmp_file:
        tmpfile_path = Path(tmp_file.name)
        symlink_path = Path(tmp_file.name + "_sym")
        symlink_path.symlink_to(tmpfile_path)
        abs_path_result = util.abs_path(symlink_path)
        symlink_path.unlink()
    assert abs_path_result == symlink_path


@pytest.mark.parametrize(
    ("a", "b", "x"),
    (
        # Base of recursion scenarios
        ({"key": 1}, {"key": 2}, {"key": 2}),
        ({"key": {}}, {"key": 2}, {"key": 2}),
        ({"key": 1}, {"key": {}}, {"key": {}}),
        # Recursive scenario
        ({"a": {"x": 1}}, {"a": {"x": 2}}, {"a": {"x": 2}}),
        ({"a": {"x": 1}}, {"a": {"y": 2}}, {"a": {"x": 1, "y": 2}}),
        # example taken from python-anyconfig/anyconfig/__init__.py
        (
            {"b": [{"c": 0}, {"c": 2}], "d": {"e": "aaa", "f": 3}},
            {"a": 1, "b": [{"c": 3}], "d": {"e": "bbb"}},
            {"a": 1, "b": [{"c": 3}], "d": {"e": "bbb", "f": 3}},
        ),
    ),
)
def test_merge_dicts(a: MutableMapping, b: MutableMapping, x: MutableMapping) -> None:  # type: ignore[type-arg]  # noqa: D103
    assert x == util.merge_dicts(a, b)


@pytest.mark.parametrize(
    ("sequence", "output"),
    (
        ([], ""),
        (["item1"], "'item1'"),
        (["item1", False], "'item1' and 'False'"),
        (["item1", False, Path()], "'item1', 'False', and '.'"),
    ),
    ids=("empty", "one", "two", "three"),
)
def test_oxford_comma(sequence: list[str], output: str) -> None:
    """Test the oxford_comma function.

    Args:
        sequence: sequence of items.
        output: expected output string.
    """
    assert util.oxford_comma(sequence) == output


def test_get_collection_metadata_valid_collection(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Test get_collection_metadata with valid collection.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
    """
    # Create a valid galaxy.yml
    galaxy_content = {"name": "test_collection", "namespace": "test_namespace", "version": "1.0.0"}
    galaxy_file = tmp_path / "galaxy.yml"
    galaxy_file.write_text(yaml.dump(galaxy_content))

    # Change to the collection directory
    monkeypatch.chdir(tmp_path)

    # Clear cache to ensure fresh detection
    util.get_collection_metadata.cache_clear()

    collection_dir, collection_data = util.get_collection_metadata()

    assert collection_dir == tmp_path
    assert collection_data is not None
    assert collection_data["name"] == "test_collection"
    assert collection_data["namespace"] == "test_namespace"


def test_get_collection_metadata_missing_galaxy_file(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test get_collection_metadata with missing galaxy.yml.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
        caplog: pytest fixture for log capture.
    """
    # Change to directory without galaxy.yml
    monkeypatch.chdir(tmp_path)

    # Clear cache to ensure fresh detection
    util.get_collection_metadata.cache_clear()

    collection_dir, collection_data = util.get_collection_metadata()

    assert collection_dir is None
    assert collection_data is None
    assert "No galaxy.yml found" in caplog.text


def test_get_collection_metadata_missing_required_fields(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test get_collection_metadata with galaxy.yml missing required fields.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
        caplog: pytest fixture for log capture.
    """
    # Create galaxy.yml missing namespace
    galaxy_content = {"name": "test_collection", "version": "1.0.0"}
    galaxy_file = tmp_path / "galaxy.yml"
    galaxy_file.write_text(yaml.dump(galaxy_content))

    # Change to the collection directory
    monkeypatch.chdir(tmp_path)

    # Clear cache to ensure fresh detection
    util.get_collection_metadata.cache_clear()

    collection_dir, collection_data = util.get_collection_metadata()

    assert collection_dir is None
    assert collection_data is None
    assert "is missing required fields: 'namespace'" in caplog.text


def test_get_collection_metadata_invalid_yaml(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test get_collection_metadata with invalid YAML.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
        caplog: pytest fixture for log capture.
    """
    # Create invalid galaxy.yml
    galaxy_file = tmp_path / "galaxy.yml"
    galaxy_file.write_text("invalid: yaml: content: [")

    # Change to the collection directory
    monkeypatch.chdir(tmp_path)

    # Clear cache to ensure fresh detection
    util.get_collection_metadata.cache_clear()

    collection_dir, collection_data = util.get_collection_metadata()

    assert collection_dir is None
    assert collection_data is None
    assert "Failed to load galaxy.yml" in caplog.text


def test_get_collection_metadata_invalid_format(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test get_collection_metadata with non-dict galaxy.yml.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
        caplog: pytest fixture for log capture.
    """
    # Create galaxy.yml with non-dict content
    galaxy_file = tmp_path / "galaxy.yml"
    galaxy_file.write_text("- item1\n- item2")

    # Change to the collection directory
    monkeypatch.chdir(tmp_path)

    # Clear cache to ensure fresh detection
    util.get_collection_metadata.cache_clear()

    collection_dir, collection_data = util.get_collection_metadata()

    assert collection_dir is None
    assert collection_data is None
    assert "Invalid galaxy.yml format" in caplog.text


def test_get_effective_molecule_glob_collection_without_molecule_dir(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test get_effective_molecule_glob with collection but no molecule directories.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
        caplog: pytest fixture for log capture.
    """
    # Create valid collection but no extensions/molecule directory
    galaxy_content = {"name": "test_collection", "namespace": "test_namespace"}
    galaxy_file = tmp_path / "galaxy.yml"
    galaxy_file.write_text(yaml.dump(galaxy_content))

    # Change to collection directory
    monkeypatch.chdir(tmp_path)

    # Clear caches
    util.get_collection_metadata.cache_clear()
    util.get_effective_molecule_glob.cache_clear()

    result = util.get_effective_molecule_glob()

    assert result == MOLECULE_COLLECTION_GLOB
    assert "Collection 'test_namespace.test_collection' detected" in caplog.text


def test_get_effective_molecule_glob_extensions_dir_exists(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test get_effective_molecule_glob with extensions/molecule directory.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
        caplog: pytest fixture for log capture.
    """
    # Create valid collection
    galaxy_content = {"name": "test_collection", "namespace": "test_namespace"}
    galaxy_file = tmp_path / "galaxy.yml"
    galaxy_file.write_text(yaml.dump(galaxy_content))

    # Create the extensions/molecule directory structure
    extensions_molecule_dir = tmp_path / "extensions" / "molecule"
    extensions_molecule_dir.mkdir(parents=True)

    # Change to collection directory
    monkeypatch.chdir(tmp_path)

    # Clear caches
    util.get_collection_metadata.cache_clear()
    util.get_effective_molecule_glob.cache_clear()

    result = util.get_effective_molecule_glob()

    # Should detect collection since it's always enabled now
    assert result == MOLECULE_COLLECTION_GLOB
    assert "Collection 'test_namespace.test_collection' detected" in caplog.text


def test_get_effective_molecule_glob_respects_env_var(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Test get_effective_molecule_glob respects MOLECULE_GLOB environment variable.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
    """
    # Set custom MOLECULE_GLOB
    custom_glob = "custom/*/molecule.yml"
    monkeypatch.setenv("MOLECULE_GLOB", custom_glob)

    # Change to directory without galaxy.yml
    monkeypatch.chdir(tmp_path)

    # Clear caches
    util.get_collection_metadata.cache_clear()
    util.get_effective_molecule_glob.cache_clear()

    # Test that default MOLECULE_GLOB is returned since no collection
    result = util.get_effective_molecule_glob()

    assert result == custom_glob


def test_lookup_config_file_found_in_vcs_root(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test lookup_config_file finds config in VCS root.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
        caplog: pytest fixture for log capture.
    """
    # Create a git repository structure
    vcs_root = tmp_path / "vcs_root"
    vcs_root.mkdir()
    (vcs_root / ".git").mkdir()

    # Create config file in VCS root
    config_file = vcs_root / "molecule.yml"
    config_file.write_text("config: vcs_root")

    # Mock find_vcs_root to return our test directory
    monkeypatch.setattr("molecule.util.find_vcs_root", lambda default=None: str(vcs_root))  # noqa: ARG005

    # Change to a subdirectory
    subdir = vcs_root / "subdir"
    subdir.mkdir()
    monkeypatch.chdir(subdir)

    # Clear collection cache to avoid interference
    util.get_collection_metadata.cache_clear()

    result = util.lookup_config_file("molecule.yml")

    assert result == str(config_file)
    assert "Found config file" in caplog.text


def test_lookup_config_file_found_in_collection_extensions(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test lookup_config_file finds config in collection extensions directory.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
        caplog: pytest fixture for log capture.
    """
    # Create collection structure
    collection_root = tmp_path / "collection"
    collection_root.mkdir()

    # Create galaxy.yml
    galaxy_content = {"name": "test_collection", "namespace": "test_namespace"}
    galaxy_file = collection_root / "galaxy.yml"
    galaxy_file.write_text(yaml.dump(galaxy_content))

    # Create config in extensions/molecule/
    extensions_dir = collection_root / "extensions" / "molecule"
    extensions_dir.mkdir(parents=True)
    config_file = extensions_dir / "molecule.yml"
    config_file.write_text("config: collection_extensions")

    # Change to collection directory
    monkeypatch.chdir(collection_root)

    # Mock find_vcs_root to return empty (no VCS root)
    monkeypatch.setattr("molecule.util.find_vcs_root", lambda default="": default)

    # Clear caches
    util.get_collection_metadata.cache_clear()

    result = util.lookup_config_file("molecule.yml")

    assert result == str(config_file)
    assert "Found config file" in caplog.text


def test_lookup_config_file_found_in_home_directory(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test lookup_config_file finds config in home directory.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
        caplog: pytest fixture for log capture.
    """
    # Create a fake home directory
    fake_home = tmp_path / "home"
    fake_home.mkdir()

    # Create config file in home directory
    config_file = fake_home / ".molecule.yml"
    config_file.write_text("config: home")

    # Mock Path.home() to return our fake home
    monkeypatch.setattr("molecule.util.Path.home", lambda: fake_home)

    # Mock find_vcs_root to return empty (no VCS root)
    monkeypatch.setattr("molecule.util.find_vcs_root", lambda default="": default)

    # Change to a different directory (not a collection)
    work_dir = tmp_path / "workdir"
    work_dir.mkdir()
    monkeypatch.chdir(work_dir)

    # Clear collection cache
    util.get_collection_metadata.cache_clear()

    result = util.lookup_config_file(".molecule.yml")

    assert result == str(config_file)
    assert "Found config file" in caplog.text


def test_lookup_config_file_found_in_cwd_without_vcs(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Test lookup_config_file finds project config in cwd when there is no VCS root.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
    """
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    monkeypatch.setattr("molecule.util.Path.home", lambda: fake_home)
    monkeypatch.setattr("molecule.util.find_vcs_root", lambda default="": default)

    project = tmp_path / "project"
    config_file = project / ".config" / "molecule" / "config.yml"
    config_file.parent.mkdir(parents=True)
    config_file.write_text("config: project")
    subdir = project / "sub"
    subdir.mkdir()
    # ancestor walk requires trusted (not group-writable) dirs: do not depend on the umask
    for trusted in (project, config_file.parent.parent, config_file.parent):
        trusted.chmod(0o755)
    config_file.chmod(0o644)
    util.get_collection_metadata.cache_clear()

    for cwd in (project, subdir):
        monkeypatch.chdir(cwd)
        assert util.lookup_config_file(".config/molecule/config.yml") == str(config_file)


def test_lookup_config_file_cwd_beats_home_without_vcs(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Test project config takes precedence over home config, home is the fallback.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
    """
    filename = ".config/molecule/config.yml"
    fake_home = tmp_path / "home"
    home_config = fake_home / filename
    home_config.parent.mkdir(parents=True)
    home_config.write_text("config: home")
    monkeypatch.setattr("molecule.util.Path.home", lambda: fake_home)
    monkeypatch.setattr("molecule.util.find_vcs_root", lambda default="": default)

    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.chdir(project)
    util.get_collection_metadata.cache_clear()
    assert util.lookup_config_file(filename) == str(home_config)

    project_config = project / filename
    project_config.parent.mkdir(parents=True)
    project_config.write_text("config: project")
    assert util.lookup_config_file(filename) == str(project_config)


def test_lookup_config_file_collection_beats_home_without_vcs(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Test collection config takes precedence over home config when under home, no VCS root.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
    """
    filename = ".config/molecule/config.yml"
    fake_home = tmp_path / "home"
    home_config = fake_home / filename
    home_config.parent.mkdir(parents=True)
    home_config.write_text("config: home")
    monkeypatch.setattr("molecule.util.Path.home", lambda: fake_home)
    monkeypatch.setattr("molecule.util.find_vcs_root", lambda default="": default)

    collection_root = fake_home / "collection"
    collection_config = collection_root / "extensions" / "molecule" / "config.yml"
    collection_config.parent.mkdir(parents=True)
    collection_config.write_text("config: collection")
    (collection_root / "galaxy.yml").write_text(
        yaml.dump({"name": "test_collection", "namespace": "test_namespace"}),
    )
    monkeypatch.chdir(collection_root)
    util.get_collection_metadata.cache_clear()

    assert util.lookup_config_file(filename) == str(collection_config)


def test_lookup_config_file_collection_beats_symlinked_home_without_vcs(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Test collection config beats home config when HOME is a symlink, no VCS root.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
    """
    filename = ".config/molecule/config.yml"
    real_home = tmp_path / "real_home"
    home_config = real_home / filename
    home_config.parent.mkdir(parents=True)
    home_config.write_text("config: home")
    linked_home = tmp_path / "linked_home"
    try:
        linked_home.symlink_to(real_home, target_is_directory=True)
    except (OSError, NotImplementedError):  # pragma: no cover
        pytest.skip("symlinks are not available on this platform")
    monkeypatch.setattr("molecule.util.Path.home", lambda: linked_home)
    monkeypatch.setattr("molecule.util.find_vcs_root", lambda default="": default)

    collection_root = real_home / "collection"
    collection_config = collection_root / "extensions" / "molecule" / "config.yml"
    collection_config.parent.mkdir(parents=True)
    collection_config.write_text("config: collection")
    (collection_root / "galaxy.yml").write_text(
        yaml.dump({"name": "test_collection", "namespace": "test_namespace"}),
    )
    monkeypatch.chdir(collection_root)
    util.get_collection_metadata.cache_clear()

    assert util.lookup_config_file(filename) == str(collection_config)


def _fake_stat_for(
    monkeypatch: pytest.MonkeyPatch,
    overrides: dict[Path, tuple[int, int]],
    *,
    gid: int = 1000,
) -> None:
    """Make Path.stat report (mode, uid) for given directories and pretend uid is 1000.

    The .config and .config/molecule subdirectories and the config file of each given
    directory are reported as trusted (0o755/0o644, uid 1000) unless listed explicitly.

    Args:
        monkeypatch: pytest fixture for patching.
        overrides: Mapping of directory to (st_mode, st_uid).
        gid: Group id reported for every overridden entry.
    """
    real_stat = Path.stat
    overrides = {
        **{
            sub: (0o100644 if sub.name == "config.yml" else 0o40755, 1000)
            for directory in overrides
            for sub in (
                directory / ".config",
                directory / ".config" / "molecule",
                directory / ".config" / "molecule" / "config.yml",
            )
        },
        **overrides,
    }

    def fake_stat(self: Path, **kwargs: object) -> object:
        if self in overrides:
            real_stat(self)  # a missing entry must stay missing (is_file uses Path.stat)
            mode, uid = overrides[self]
            return SimpleNamespace(st_mode=mode, st_uid=uid, st_gid=gid)
        return real_stat(self, **kwargs)  # type: ignore[arg-type]

    # by default the group is shared with another user, so group-write is never trusted
    monkeypatch.setitem(
        sys.modules,
        "grp",
        SimpleNamespace(getgrgid=lambda _gid: SimpleNamespace(gr_mem=["me", "other"])),
    )
    monkeypatch.setitem(
        sys.modules,
        "pwd",
        SimpleNamespace(
            getpwuid=lambda _uid: SimpleNamespace(pw_name="me"),
            getpwall=list,
        ),
    )
    monkeypatch.setattr("molecule.util.os.getuid", lambda: 1000, raising=False)
    monkeypatch.setattr(Path, "stat", fake_stat)


def _setup_ancestor_walk(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> tuple[Path, Path, Path, str]:
    """Create tmp_path/shared/project/sub with config in shared and project.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.

    Returns:
        Tuple of shared dir, project dir, cwd and config filename.
    """
    filename = ".config/molecule/config.yml"
    shared = tmp_path / "shared"
    project = shared / "project"
    cwd = project / "sub"
    cwd.mkdir(parents=True)
    for directory in (shared, project):
        (directory / filename).parent.mkdir(parents=True)
        (directory / filename).write_text(f"config: {directory.name}")
    monkeypatch.setattr("molecule.util.Path.home", lambda: tmp_path / "nohome")
    monkeypatch.setattr("molecule.util.find_vcs_root", lambda default="": default)
    monkeypatch.setattr("molecule.util.get_collection_metadata", lambda: (None, None))
    monkeypatch.chdir(cwd)
    return shared, project, cwd, filename


@pytest.mark.parametrize(
    ("mode", "uid", "expected"),
    (
        pytest.param(0o40777, 1000, "project", id="world-writable"),
        pytest.param(0o40775, 1000, "project", id="group-writable"),
        pytest.param(0o40755, 4242, "project", id="foreign-owned"),
        pytest.param(0o40755, 1000, "shared", id="trusted-own"),
        pytest.param(0o40755, 0, "shared", id="trusted-root"),
    ),
)
def test_lookup_config_file_skips_untrusted_ancestors(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    mode: int,
    uid: int,
    expected: str,
) -> None:
    """Test the ancestor walk stops at world-writable or foreign-owned ancestors.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
        mode: st_mode reported for the nearer ancestor's parent (shared).
        uid: Owner reported for shared.
        expected: Name of the directory whose config must be found after removing project's.
    """
    shared, project, _cwd, filename = _setup_ancestor_walk(monkeypatch, tmp_path)
    (project / filename).unlink()
    _fake_stat_for(
        monkeypatch,
        {project: (0o40755, 1000), shared: (mode, uid)},
    )
    found = util.lookup_config_file(filename)
    if expected == "shared":
        assert found == str(shared / filename)
    else:
        assert found is None


@pytest.mark.parametrize(
    ("subdir", "mode", "uid"),
    (
        pytest.param(".config", 0o40775, 1000, id="config-group-writable"),
        pytest.param(".config", 0o40777, 1000, id="config-world-writable"),
        pytest.param(".config", 0o40755, 4242, id="config-foreign-owned"),
        pytest.param(".config/molecule", 0o40775, 1000, id="molecule-group-writable"),
        pytest.param(".config/molecule", 0o40755, 4242, id="molecule-foreign-owned"),
    ),
)
def test_lookup_config_file_skips_ancestor_with_untrusted_config_subtree(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    subdir: str,
    mode: int,
    uid: int,
) -> None:
    """Test a trusted ancestor is skipped when its .config subtree is writable by others.

    The walk continues, so a trusted ancestor higher up is still found.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
        subdir: Subdirectory of project reported as untrusted.
        mode: st_mode reported for the subdirectory.
        uid: Owner reported for the subdirectory.
    """
    shared, project, _cwd, filename = _setup_ancestor_walk(monkeypatch, tmp_path)
    _fake_stat_for(
        monkeypatch,
        {project: (0o40755, 1000), shared: (0o40755, 1000), project / subdir: (mode, uid)},
    )
    assert util.lookup_config_file(filename) == str(shared / filename)
    (shared / filename).unlink()
    assert util.lookup_config_file(filename) is None


@pytest.mark.parametrize(
    ("mode", "uid", "expected_shared"),
    (
        pytest.param(0o100664, 1000, False, id="file-group-writable"),
        pytest.param(0o100666, 1000, False, id="file-world-writable"),
        pytest.param(0o100644, 4242, False, id="file-foreign-owned"),
        pytest.param(0o100644, 1000, True, id="file-trusted-own"),
        pytest.param(0o100644, 0, True, id="file-trusted-root"),
    ),
)
def test_lookup_config_file_skips_ancestor_with_untrusted_config_file(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    mode: int,
    uid: int,
    expected_shared: bool,  # noqa: FBT001
) -> None:
    """Test an ancestor config file writable by others or foreign-owned is skipped.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
        mode: st_mode reported for the nearer ancestor's config file.
        uid: Owner reported for that file.
        expected_shared: Whether the file is accepted (else the one higher up is found).
    """
    shared, project, _cwd, filename = _setup_ancestor_walk(monkeypatch, tmp_path)
    _fake_stat_for(
        monkeypatch,
        {project: (0o40755, 1000), shared: (0o40755, 1000), project / filename: (mode, uid)},
    )
    expected = project if expected_shared else shared
    assert util.lookup_config_file(filename) == str(expected / filename)


def test_lookup_config_file_cwd_config_file_mode_not_checked(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Test the config file in cwd is used regardless of its mode (user chose to run there).

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
    """
    _shared, _project, cwd, filename = _setup_ancestor_walk(monkeypatch, tmp_path)
    (cwd / filename).parent.mkdir(parents=True)
    (cwd / filename).write_text("config: cwd")
    _fake_stat_for(monkeypatch, {cwd: (0o40755, 1000), cwd / filename: (0o100666, 4242)})
    assert util.lookup_config_file(filename) == str(cwd / filename)


@pytest.mark.parametrize(
    ("members", "primary_users", "expected_private"),
    (
        pytest.param([], [], True, id="empty-group"),
        pytest.param(["me"], [], True, id="only-me"),
        pytest.param(["me", "other"], [], False, id="other-member"),
        pytest.param([], ["other"], False, id="other-primary-user"),
    ),
)
def test_lookup_config_file_private_group_writable_accepted(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    members: list[str],
    primary_users: list[str],
    expected_private: bool,  # noqa: FBT001
) -> None:
    """Test group-writable (0o775/0o664) entries are trusted only for private groups (umask 002).

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
        members: Supplementary members of the group.
        primary_users: Other users having the group as primary group.
        expected_private: Whether the project's config is found (else the walk stops at project).
    """
    shared, project, _cwd, filename = _setup_ancestor_walk(monkeypatch, tmp_path)
    _fake_stat_for(
        monkeypatch,
        {
            project: (0o40775, 1000),
            shared: (0o40755, 1000),
            project / ".config": (0o40775, 1000),
            project / ".config" / "molecule": (0o40775, 1000),
            project / filename: (0o100664, 1000),
        },
    )
    fake_grp = SimpleNamespace(getgrgid=lambda _gid: SimpleNamespace(gr_mem=members))
    fake_pwd = SimpleNamespace(
        getpwuid=lambda _uid: SimpleNamespace(pw_name="me"),
        getpwall=lambda: [
            SimpleNamespace(pw_name=name, pw_gid=1000) for name in ["me", *primary_users]
        ],
    )
    monkeypatch.setitem(sys.modules, "grp", fake_grp)
    monkeypatch.setitem(sys.modules, "pwd", fake_pwd)
    # an untrusted (shared-group-writable) project directory stops the walk entirely
    expected = str(project / filename) if expected_private else None
    assert util.lookup_config_file(filename) == expected


def test_lookup_config_file_group_writable_without_grp_module_rejected(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Test group-writable entries are untrusted when group info is unavailable.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
    """
    shared, project, _cwd, filename = _setup_ancestor_walk(monkeypatch, tmp_path)
    _fake_stat_for(monkeypatch, {project: (0o40775, 1000), shared: (0o40755, 1000)})
    monkeypatch.setitem(sys.modules, "grp", None)  # makes "import grp" raise ImportError
    assert util.lookup_config_file(filename) is None


def test_lookup_config_file_untrusted_ancestor_blocks_those_above(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Test a trusted ancestor is found while an untrusted one above it is not.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
    """
    shared, project, _cwd, filename = _setup_ancestor_walk(monkeypatch, tmp_path)
    _fake_stat_for(
        monkeypatch,
        {project: (0o40755, 1000), shared: (0o41777, 4242)},
    )
    assert util.lookup_config_file(filename) == str(project / filename)
    (project / filename).unlink()
    assert util.lookup_config_file(filename) is None


def test_lookup_config_file_cwd_always_searched(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Test cwd is searched even when it looks untrusted (the user chose to run there).

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
    """
    _shared, _project, cwd, filename = _setup_ancestor_walk(monkeypatch, tmp_path)
    (cwd / filename).parent.mkdir(parents=True)
    (cwd / filename).write_text("config: cwd")
    _fake_stat_for(monkeypatch, {cwd: (0o40777, 4242)})
    assert util.lookup_config_file(filename) == str(cwd / filename)


def test_lookup_config_file_trusted_ancestor_precedence_unchanged(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Test the nearest trusted ancestor still wins over farther ones.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
    """
    shared, project, _cwd, filename = _setup_ancestor_walk(monkeypatch, tmp_path)
    _fake_stat_for(monkeypatch, {project: (0o40755, 1000), shared: (0o40755, 1000)})
    assert util.lookup_config_file(filename) == str(project / filename)


def test_lookup_config_file_search_priority_vcs_root_wins(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test lookup_config_file search priority - VCS root has highest priority.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
        caplog: pytest fixture for log capture.
    """
    # Create VCS root with config
    vcs_root = tmp_path / "vcs_root"
    vcs_root.mkdir()
    (vcs_root / ".git").mkdir()
    vcs_config = vcs_root / "molecule.yml"
    vcs_config.write_text("config: vcs_root")

    # Create fake home with config
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    home_config = fake_home / "molecule.yml"
    home_config.write_text("config: home")

    # Create collection with config
    collection_root = vcs_root / "collection"
    collection_root.mkdir()
    galaxy_content = {"name": "test", "namespace": "test"}
    galaxy_file = collection_root / "galaxy.yml"
    galaxy_file.write_text(yaml.dump(galaxy_content))
    extensions_dir = collection_root / "extensions" / "molecule"
    extensions_dir.mkdir(parents=True)
    collection_config = extensions_dir / "molecule.yml"
    collection_config.write_text("config: collection")

    # Set up mocks
    monkeypatch.setattr("molecule.util.find_vcs_root", lambda default=None: str(vcs_root))  # noqa: ARG005
    monkeypatch.setattr("molecule.util.Path.home", lambda: fake_home)

    # Change to collection directory
    monkeypatch.chdir(collection_root)

    # Clear caches
    util.get_collection_metadata.cache_clear()

    result = util.lookup_config_file("molecule.yml")

    # Should find VCS root config first (highest priority)
    assert result == str(vcs_config)
    assert "Found config file" in caplog.text


def test_lookup_config_file_search_priority_collection_over_home(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test lookup_config_file search priority - collection over home directory.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
        caplog: pytest fixture for log capture.
    """
    # Create fake home with config
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    home_config = fake_home / "molecule.yml"
    home_config.write_text("config: home")

    # Create collection with config
    collection_root = tmp_path / "collection"
    collection_root.mkdir()
    galaxy_content = {"name": "test", "namespace": "test"}
    galaxy_file = collection_root / "galaxy.yml"
    galaxy_file.write_text(yaml.dump(galaxy_content))
    extensions_dir = collection_root / "extensions" / "molecule"
    extensions_dir.mkdir(parents=True)
    collection_config = extensions_dir / "molecule.yml"
    collection_config.write_text("config: collection")

    # Set up mocks - no VCS root found
    monkeypatch.setattr("molecule.util.find_vcs_root", lambda default="": default)
    monkeypatch.setattr("molecule.util.Path.home", lambda: fake_home)

    # Change to collection directory
    monkeypatch.chdir(collection_root)

    # Clear caches
    util.get_collection_metadata.cache_clear()

    result = util.lookup_config_file("molecule.yml")

    # Should find collection config (higher priority than home)
    assert result == str(collection_config)
    assert "Found config file" in caplog.text


def test_lookup_config_file_not_found(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Test lookup_config_file returns None when config file not found.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
    """
    # Create empty directories
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    work_dir = tmp_path / "workdir"
    work_dir.mkdir()

    # Set up mocks - no VCS root, no collection
    monkeypatch.setattr("molecule.util.find_vcs_root", lambda default="": default)
    monkeypatch.setattr("molecule.util.Path.home", lambda: fake_home)

    # Change to work directory
    monkeypatch.chdir(work_dir)

    # Clear caches
    util.get_collection_metadata.cache_clear()

    result = util.lookup_config_file("nonexistent.yml")

    assert result is None


def test_lookup_config_file_handles_path_filename_extraction(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test lookup_config_file correctly extracts filename from path.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
        caplog: pytest fixture for log capture.
    """
    # Create collection structure
    collection_root = tmp_path / "collection"
    collection_root.mkdir()

    # Create galaxy.yml
    galaxy_content = {"name": "test", "namespace": "test"}
    galaxy_file = collection_root / "galaxy.yml"
    galaxy_file.write_text(yaml.dump(galaxy_content))

    # Create config in extensions/molecule/ with just the filename
    extensions_dir = collection_root / "extensions" / "molecule"
    extensions_dir.mkdir(parents=True)
    config_file = extensions_dir / "config.yml"
    config_file.write_text("config: test")

    # Change to collection directory
    monkeypatch.chdir(collection_root)

    # Mock find_vcs_root to return empty
    monkeypatch.setattr("molecule.util.find_vcs_root", lambda default="": default)

    # Clear caches
    util.get_collection_metadata.cache_clear()

    # Test with a full path - should extract just the filename
    result = util.lookup_config_file("/some/path/config.yml")

    assert result == str(config_file)
    assert "Found config file" in caplog.text


def test_lookup_config_file_collection_no_extensions_dir(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Test lookup_config_file when collection exists but no extensions directory.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
    """
    # Create collection without extensions directory
    collection_root = tmp_path / "collection"
    collection_root.mkdir()

    # Create galaxy.yml
    galaxy_content = {"name": "test", "namespace": "test"}
    galaxy_file = collection_root / "galaxy.yml"
    galaxy_file.write_text(yaml.dump(galaxy_content))

    # Create home config as fallback
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    home_config = fake_home / "molecule.yml"
    home_config.write_text("config: home")

    # Set up mocks
    monkeypatch.setattr("molecule.util.find_vcs_root", lambda default="": default)
    monkeypatch.setattr("molecule.util.Path.home", lambda: fake_home)

    # Change to collection directory
    monkeypatch.chdir(collection_root)

    # Clear caches
    util.get_collection_metadata.cache_clear()

    result = util.lookup_config_file("molecule.yml")

    # Should fall back to home directory since collection extensions dir doesn't exist
    assert result == str(home_config)


def test_find_vcs_root_skips_fake_git_dir(tmp_path: Path) -> None:
    """Ensure find_vcs_root ignores .git dirs without HEAD (e.g. GitKraken).

    Args:
        tmp_path: pytest fixture for temporary directory.
    """
    # Real repo at top level
    repo = tmp_path / "repo"
    repo.mkdir()
    git_dir = repo / ".git"
    git_dir.mkdir()
    (git_dir / "HEAD").write_text("ref: refs/heads/main\n")

    # Subdirectory with a spurious .git created by GitKraken
    subdir = repo / "infra"
    subdir.mkdir()
    fake_git = subdir / ".git"
    fake_git.mkdir()
    (fake_git / "gk").mkdir()

    util.find_vcs_root.cache_clear()
    result = util.find_vcs_root(location=str(subdir))
    assert result == str(repo)


def test_find_vcs_root_in_git_worktree(tmp_path: Path) -> None:
    """Ensure find_vcs_root recognizes a worktree where .git is a file.

    In a git worktree the ".git" entry is a file containing a
    "gitdir: <path>" pointer rather than a directory.

    Args:
        tmp_path: pytest fixture for temporary directory.
    """
    # Worktree root: .git is a file pointing at the main repo's gitdir.
    worktree = tmp_path / "worktree"
    worktree.mkdir()
    git_file = worktree / ".git"
    git_file.write_text(f"gitdir: {tmp_path / 'main' / '.git' / 'worktrees' / 'wt'}\n")

    subdir = worktree / "infra"
    subdir.mkdir()

    util.find_vcs_root.cache_clear()
    result = util.find_vcs_root(location=str(subdir))
    assert result == str(worktree)


@pytest.mark.parametrize(
    "bogus_pointer",
    (
        # Not a gitdir pointer at all.
        "not a gitdir pointer\n",
        # Missing the required space after the colon; git rejects these
        # with "invalid gitfile format".
        "gitdir:",
        "gitdir:\n",
        "gitdir:/tmp/target\n",
        # Correct prefix but empty path; git rejects with "no path in gitfile".
        "gitdir: ",
        "gitdir: \n",
    ),
    ids=(
        "no-prefix",
        "no-space-empty",
        "no-space-newline",
        "no-space-path",
        "empty-path",
        "empty-path-newline",
    ),
)
def test_find_vcs_root_skips_bogus_git_file(tmp_path: Path, bogus_pointer: str) -> None:
    """Ensure find_vcs_root ignores a .git file with a malformed pointer.

    Git only accepts a ``.git`` pointer file whose contents start with the
    exact ``gitdir: `` prefix (colon + space) followed by a non-empty path.
    Anything else must not be treated as a repository root, otherwise
    ``find_vcs_root()`` (and callers such as ``lookup_config_file``) would
    pick up an unrelated ancestor and use the wrong project config.

    Args:
        tmp_path: pytest fixture for temporary directory.
        bogus_pointer: A malformed ``.git`` pointer file body.
    """
    # Real repo at top level.
    repo = tmp_path / "repo"
    repo.mkdir()
    git_dir = repo / ".git"
    git_dir.mkdir()
    (git_dir / "HEAD").write_text("ref: refs/heads/main\n")

    # Subdirectory with a .git file whose contents are not a valid pointer.
    subdir = repo / "infra"
    subdir.mkdir()
    (subdir / ".git").write_text(bogus_pointer)

    util.find_vcs_root.cache_clear()
    result = util.find_vcs_root(location=str(subdir))
    assert result == str(repo)


def test_find_vcs_root_skips_unreadable_git_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ensure find_vcs_root ignores a .git file that cannot be read.

    If reading the ".git" file raises OSError (e.g. permission denied),
    the entry should be skipped rather than crash.

    Args:
        tmp_path: pytest fixture for temporary directory.
        monkeypatch: pytest fixture for patching attributes.
    """
    # Real repo at top level.
    repo = tmp_path / "repo"
    repo.mkdir()
    git_dir = repo / ".git"
    git_dir.mkdir()
    (git_dir / "HEAD").write_text("ref: refs/heads/main\n")

    # Subdirectory with a .git file that will fail to read.
    subdir = repo / "infra"
    subdir.mkdir()
    unreadable = subdir / ".git"
    unreadable.write_text("gitdir: /somewhere\n")

    original_read_text = Path.read_text

    def raise_for_target(
        self: Path,
        encoding: str | None = None,
        errors: str | None = None,
    ) -> str:
        if self == unreadable:
            msg = "simulated permission error"
            raise PermissionError(msg)
        return original_read_text(self, encoding=encoding, errors=errors)

    monkeypatch.setattr(Path, "read_text", raise_for_target)

    util.find_vcs_root.cache_clear()
    result = util.find_vcs_root(location=str(subdir))
    assert result == str(repo)


def test_find_vcs_root_skips_binary_git_file(tmp_path: Path) -> None:
    """Ensure find_vcs_root ignores a .git file with invalid UTF-8 contents.

    A stray binary file that happens to be named ``.git`` must not abort
    the walk with ``UnicodeDecodeError`` when we attempt to decode the
    pointer as UTF-8. The entry should be treated the same as any other
    malformed pointer and skipped.

    Args:
        tmp_path: pytest fixture for temporary directory.
    """
    # Real repo at top level.
    repo = tmp_path / "repo"
    repo.mkdir()
    git_dir = repo / ".git"
    git_dir.mkdir()
    (git_dir / "HEAD").write_text("ref: refs/heads/main\n")

    # Subdirectory with a .git file whose bytes are not valid UTF-8.
    subdir = repo / "infra"
    subdir.mkdir()
    # 0xFF is never a valid UTF-8 lead byte.
    (subdir / ".git").write_bytes(b"\xff\xfe\x00binary garbage\x00")

    util.find_vcs_root.cache_clear()
    result = util.find_vcs_root(location=str(subdir))
    assert result == str(repo)


@pytest.mark.parametrize(
    ("input_value", "expected"),
    (
        (True, True),
        (False, False),
        ("yes", True),
        ("YES", True),
        ("on", True),
        ("ON", True),
        ("1", True),
        ("true", True),
        ("TRUE", True),
        ("no", False),
        ("off", False),
        ("0", False),
        ("false", False),
        (1, True),
        (0, False),
        ("", False),
    ),
)
def test_boolean_valid_inputs(input_value: object, expected: bool) -> None:  # noqa: FBT001
    """Test boolean function with valid inputs.

    Args:
        input_value: The input value to test.
        expected: The expected boolean result.
    """
    assert util.boolean(input_value) is expected


@pytest.mark.parametrize(
    "input_value",
    (
        None,
        "random",
        42,
        "invalid",
    ),
)
def test_boolean_invalid_values(input_value: object) -> None:
    """Test boolean function raises TypeError for invalid inputs.

    Args:
        input_value: The invalid input value to test.
    """
    with pytest.raises(TypeError):
        util.boolean(input_value)


@pytest.mark.parametrize(
    ("input_value", "default_value", "expected"),
    (
        (None, False, False),
        ("random", True, True),
        (42, False, False),
        ("invalid", True, True),
        ("yes", False, True),  # Valid input should ignore default
        ("no", True, False),  # Valid input should ignore default
    ),
)
def test_boolean_with_default(input_value: object, default_value: bool, expected: bool) -> None:  # noqa: FBT001
    """Test boolean function with default parameter.

    Args:
        input_value: The input value to test.
        default_value: The default value to use for invalid inputs.
        expected: The expected boolean result.
    """
    assert util.boolean(input_value, default=default_value) is expected


def test_lookup_config_file_warns_when_untrusted_ancestor_skipped(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test a warning names the skipped ancestor when it holds a config file.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
        caplog: pytest fixture capturing log records.
    """
    shared, project, _cwd, filename = _setup_ancestor_walk(monkeypatch, tmp_path)
    (project / filename).unlink()
    _fake_stat_for(monkeypatch, {project: (0o40755, 1000), shared: (0o40755, 4242)})
    with caplog.at_level(logging.WARNING, logger="molecule.util"):
        found = util.lookup_config_file(filename)
    assert found is None
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert str(shared / filename) in warnings[0]
    assert "another user" in warnings[0]


def test_lookup_config_file_silent_when_untrusted_ancestor_has_no_config(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test no warning is logged when a skipped ancestor has no config file.

    Args:
        monkeypatch: pytest fixture for patching.
        tmp_path: pytest fixture for temporary directory.
        caplog: pytest fixture capturing log records.
    """
    shared, project, _cwd, filename = _setup_ancestor_walk(monkeypatch, tmp_path)
    (project / filename).unlink()
    (shared / filename).unlink()
    _fake_stat_for(monkeypatch, {project: (0o40755, 1000), shared: (0o40755, 4242)})
    with caplog.at_level(logging.WARNING, logger="molecule.util"):
        found = util.lookup_config_file(filename)
    assert found is None
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]
