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
"""Molecule Utils Module."""

from __future__ import annotations

import copy
import fnmatch
import logging
import os
import re
import stat
import sys
import tempfile

from pathlib import Path
from typing import TYPE_CHECKING, overload

import click
import jinja2
import yaml

from ansible_compat.ports import cache

from molecule.constants import (
    MOLECULE_COLLECTION_GLOB,
    MOLECULE_COLLECTION_ROOT,
    MOLECULE_GLOB,
    MOLECULE_HEADER,
    MOLECULE_ROOT,
)
from molecule.exceptions import ConfigLoadError, MoleculeError


if TYPE_CHECKING:
    from collections.abc import Generator, Iterable, MutableMapping, Sequence
    from io import TextIOWrapper
    from typing import Any, NoReturn, TypeVar
    from warnings import WarningMessage

    from molecule.types import CollectionData, CommandArgs, ConfigData, Options, PlatformData

    NestedDict = MutableMapping[str, Any]
    _T = TypeVar("_T", bound=NestedDict)


LOG = logging.getLogger(__name__)


class SafeDumper(yaml.SafeDumper):
    """SafeDumper YAML Class."""

    def increase_indent(
        self,
        flow: bool = False,  # noqa: FBT001, FBT002
        indentless: bool = False,  # noqa: ARG002, FBT001, FBT002
    ) -> None:
        """Increase indent of the YAML structure.

        Args:
            flow: Whether to reset indenting on newline.
            indentless: Whether to skip additional indenting.
        """
        return super().increase_indent(flow, indentless=False)


def print_environment_vars(env: dict[str, str] | None) -> None:
    """Log ``Ansible`` and ``Molecule`` environment variables and returns None.

    Args:
        env: A dict containing the shell's environment as collected by ``os.environ``.
    """
    if not env:
        return

    logger = logging.getLogger(__name__)

    sections: dict[str, list[tuple[str, str]]] = {}

    for n in ["ANSIBLE", "MOLECULE"]:
        sections[n] = [(k, v) for (k, v) in sorted(env.items()) if k.startswith(f"{n}_")]
        logger.debug("%s ENVIRONMENT:\n%s\n", n, "\n".join(f"{k}: {v}" for (k, v) in sections[n]))

    logger.debug(
        "SHELL REPLAY: %s",
        " ".join(f"{k}={v}" for _, es in sections.items() for (k, v) in es),
    )


def sysexit(code: int = 1) -> NoReturn:
    """Perform a system exit with given code.

    Args:
        code: The return code to emit.
    """
    sys.exit(code)


def sysexit_with_message(
    msg: str,
    code: int = 1,
    warns: Sequence[WarningMessage] = (),
) -> NoReturn:
    """Wrapper around sysexit to also display a message.

    Args:
        msg: The message to display.
        code: The return code to exit with.
        warns: A series of warnings to send alongside the message.
    """
    for warning in warns:
        LOG.warning(warning.message)

    # For success (code 0), always use info logging
    # For failures (code != 0), use debug-aware logging
    if code == 0:
        LOG.info(msg)
    else:
        # Show only the error message in normal mode for failures
        LOG.error(msg)

    sysexit(code)


def is_debug_mode(ctx: click.Context | None) -> bool:
    """Return whether ``--debug`` is set on the given click context.

    Args:
        ctx: The active click context, or None if unavailable.

    Returns:
        True when debug mode is enabled, otherwise False.
    """
    if ctx and ctx.obj and isinstance(ctx.obj, dict):
        return bool(ctx.obj.get("args", {}).get("debug", False))
    return False


def sysexit_from_exception(exc: MoleculeError) -> NoReturn:
    """Wrapper for sysexit to display messages and use return code from an exception.

    Args:
        exc: The exception to determine exit values from.
    """
    if is_debug_mode(click.get_current_context(silent=True)):
        # Show full traceback in debug mode for failures
        LOG.exception(exc.message)  # noqa: LOG004
        sysexit(exc.code)
    else:
        sysexit_with_message(exc.message, exc.code)


def os_walk(
    directory: str | Path,
    pattern: str,
    excludes: list[str] | None = None,
    *,
    followlinks: bool = False,
) -> Generator[str, None, None]:
    """Navigate recursively and retried files based on pattern.

    Args:
        directory: The base directory.
        pattern: A pattern against which to match files on.
        excludes: A list of directory names to not look in.
        followlinks: Whether or not to follow symbolic links.

    Yields:
        File paths that match the filters provided.
    """
    if excludes is None:
        excludes = []

    for root, dirs, files in os.walk(directory, topdown=True, followlinks=followlinks):
        dirs[:] = [d for d in dirs if d not in excludes]
        for basename in files:
            if fnmatch.fnmatch(basename, pattern):
                filename = Path(root) / basename

                yield str(filename)


def render_template(template: str, **kwargs: str | dict[str, str]) -> str:
    """Render a jinaj2 template.

    Args:
        template: The jinja template to render.
        **kwargs: Values to render in the template.

    Returns:
        The rendered template.
    """
    t = jinja2.Environment(
        autoescape=jinja2.select_autoescape(
            default_for_string=False,
            default=False,
        ),
    )
    return t.from_string(template).render(kwargs)


def _prepare_write(
    filename: str | Path,
    content: str,
    header: str | None,
) -> tuple[Path, str]:
    """Apply the default header and coerce ``filename`` to ``Path``.

    Args:
        filename: The target file.
        content: The data to be written.
        header: When None, prepend the default header; else leave content as-is.

    Returns:
        The target as a ``Path`` and the content to write.
    """
    if header is None:
        content = MOLECULE_HEADER + "\n\n" + content
    return Path(filename), content


def write_file(filename: str | Path, content: str, header: str | None = None) -> None:
    """Write a file with the given filename and content.

    Args:
        filename: The target file.
        content: A string containing the data to be written.
        header: A header, if None it will use default header.
    """
    filename, content = _prepare_write(filename, content, header)
    filename.parent.mkdir(exist_ok=True)
    filename.write_text(content)


def atomic_write_file(filename: str | Path, content: str, header: str | None = None) -> None:
    """Write a file atomically: temp file in the target's dir, then ``Path.replace``.

    A concurrent reader always sees the whole old or new file, never a partial
    one. The file is created mode 0600 (via mkstemp), not umask-derived.

    Args:
        filename: The target file.
        content: A string containing the data to be written.
        header: A header, if None it will use default header.
    """
    filename, content = _prepare_write(filename, content, header)
    filename.parent.mkdir(exist_ok=True)

    fd, tmp_name = tempfile.mkstemp(
        dir=filename.parent,
        prefix=f".{filename.name}.",
        suffix=".tmp",
    )
    tmp_path = Path(tmp_name)
    replaced = False
    try:
        with os.fdopen(fd, "w") as f:
            f.write(content)
        tmp_path.replace(filename)
        replaced = True
    finally:
        if not replaced:
            tmp_path.unlink(missing_ok=True)


def molecule_prepender(content: str) -> str:
    """Return molecule identification header.

    Args:
        content: Molecule content to prepend.

    Returns:
        Provided content prepended with MOLECULE_HEADER.
    """
    return MOLECULE_HEADER + "\n\n" + content


def file_prepender(filename: str | Path) -> None:
    """Prepend an informational header on files managed by Molecule and returns None.

    Args:
        filename: A string containing the target filename.
    """
    if isinstance(filename, str):
        filename = Path(filename)

    with filename.open("r+") as f:
        content = f.read()
        f.seek(0, 0)
        f.write(molecule_prepender(content))


def safe_dump(data: object, explicit_start: bool = True) -> str:  # noqa: FBT001, FBT002
    """Dump the provided data to a YAML document and returns a string.

    Args:
        data: The object to dump.
        explicit_start: An optional bool to toggle explicit document start.

    Returns:
        The YAML document in a string.
    """
    return yaml.dump(
        data,
        Dumper=SafeDumper,
        default_flow_style=False,
        explicit_start=explicit_start,
    )


def _friendly_yaml_error(exc: yaml.YAMLError, filename: str | Path | None) -> str:
    """Build a readable message for a YAML parse failure.

    Args:
        exc: The YAML error raised while parsing.
        filename: Source file name, when known.

    Returns:
        An error message describing the file, location, and problem.
    """
    source = f"'{filename}'" if filename else "the YAML content"
    mark = getattr(exc, "problem_mark", None)
    location = f" (line {mark.line + 1}, column {mark.column + 1})" if mark else ""

    problem = getattr(exc, "problem", "") or ""
    if isinstance(exc, yaml.constructor.ConstructorError) and "constructor for the tag" in problem:
        tag = problem.rsplit(" ", 1)[-1].strip("'\"")
        return (
            f"Unable to load {source}{location}: the '{tag}' YAML tag is not "
            "supported in Molecule configuration files. Remove the tag from the file."
        )

    # PyYAML splits some reasons across context and problem; keep both.
    context = getattr(exc, "context", "") or ""
    detail = f"{context}, {problem}" if context and problem else (problem or context or str(exc))
    return f"Unable to load {source}{location}: {detail}"


def safe_load(string: str | TextIOWrapper, filename: str | Path | None = None) -> Any:  # noqa: ANN401
    """Parse the provided string returns a dict.

    Args:
        string: A string to be parsed.
        filename: Optional source file name, used only to make the error
            message point at the offending file when parsing fails.

    Returns:
        The parsed YAML (dict, list, scalar, or {} if empty).

    Raises:
        ConfigLoadError: when YAML loading fails.
    """
    try:
        return yaml.safe_load(string) or {}
    except yaml.YAMLError as e:
        msg = _friendly_yaml_error(e, filename)
        raise ConfigLoadError(msg) from e


def safe_load_file(filename: str | Path) -> Any:  # noqa: ANN401
    """Parse the provided YAML file and returns a dict.

    Args:
        filename: The file to parse.

    Returns:
        A dict of the parsed string.
    """
    if isinstance(filename, str):
        filename = Path(filename)

    with filename.open() as stream:
        return safe_load(stream, filename)


def instance_with_scenario_name(instance_name: str, scenario_name: str) -> str:
    """Format instance name that includes scenario.

    Args:
        instance_name: Name of the instance.
        scenario_name: Name of the scenario.

    Returns:
        Combined instance and scenario names.
    """
    return f"{instance_name}-{scenario_name}"


def verbose_flag(options: Options) -> list[str]:
    """Return computed verbosity flag.

    Args:
        options: Full commandline options list.

    Returns:
        The appropriate verbosity option.
    """
    verbose = "v"
    flags = []
    for _i in range(3):
        if options.get(verbose):
            flags = [f"-{verbose}"]
            del options[verbose]
            if options.get("verbose"):
                del options["verbose"]
            break
        verbose = verbose + "v"

    return flags


def filter_verbose_permutation(options: Options) -> Options:
    """Clean verbose information.

    Args:
        options: Dictionary of commandline options.

    Returns:
        Dictionary of options without verbose options included.
    """
    return {k: options[k] for k in options if not re.match(r"^v+$", k)}


@overload
def abs_path(path: Path) -> Path: ...


@overload
def abs_path(path: str | None) -> str: ...


def abs_path(path: str | Path | None) -> str | Path:
    """Return absolute path.

    Args:
        path: File path to create absolute path from.

    Returns:
        Absolute path of path.
    """
    if not path:
        return ""

    output_type = type(path)
    if isinstance(path, Path):
        path = str(path)
    path = os.path.abspath(path)  # noqa: PTH100

    return output_type(path)


def merge_dicts(a: _T, b: _T) -> _T:
    """Merge the values of b into a and returns a new dict.

    This function uses the same algorithm as Ansible's `combine(recursive=True)` filter.

    Args:
        a: the target dictionary
        b: the dictionary to import

    Returns:
        A dictionary with b applied on to a
    """
    result = copy.deepcopy(a)

    for k, b_v in b.items():
        a_v = a.get(k)
        if a_v is not None and isinstance(a_v, dict) and isinstance(b_v, dict):
            result[k] = merge_dicts(a_v, b_v)
        else:
            result[k] = b_v

    return result


def validate_parallel_cmd_args(cmd_args: CommandArgs) -> None:
    """Prevents use of options incompatible with parallel mode.

    Args:
        cmd_args: Arguments to validate.

    Raises:
        MoleculeError: when incompatible options are present.
    """
    if cmd_args.get("parallel") and cmd_args.get("destroy") == "never":
        msg = 'Combining "--parallel" and "--destroy=never" is not supported'
        raise MoleculeError(msg)


def _parallelize_platforms(
    config: ConfigData,
    run_uuid: str,
) -> list[PlatformData]:
    def parallelize(platform: PlatformData) -> PlatformData:
        platform["name"] = f"{platform['name']}-{run_uuid}"
        return platform

    return [parallelize(platform) for platform in config["platforms"]]


def _filter_platforms(
    config: ConfigData,
    platform_name: str,
) -> list[PlatformData]:
    for platform in config["platforms"]:
        if platform["name"] == platform_name:
            return [platform]

    return []


def _is_valid_vcs_dir(path: Path, name: str) -> bool:
    """Check if a VCS entry marks a genuine repository root.

    Args:
        path: Parent directory to check.
        name: VCS entry name (e.g. ".git", ".hg", ".svn").

    Returns:
        Whether the VCS entry marks a genuine repository root.
    """
    vcs_entry = path / name
    # In a git worktree (or a submodule) the ".git" entry is a file
    # containing a "gitdir: <path>" pointer rather than a directory.
    # Git itself requires the exact "gitdir: " prefix (colon + space) followed
    # by a non-empty path; anything else is rejected with "invalid gitfile
    # format" or "no path in gitfile". Mirror that so we don't treat a
    # malformed pointer as a valid repository root.
    if name == ".git" and vcs_entry.is_file():
        try:
            pointer = vcs_entry.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            # OSError covers permission / IO failures; UnicodeDecodeError
            # covers stray binary files that happen to be named ".git".
            # Either way, treat the entry as not a valid pointer and keep
            # walking rather than aborting find_vcs_root().
            return False
        prefix = "gitdir: "
        return pointer.startswith(prefix) and bool(pointer[len(prefix) :].strip())
    if not vcs_entry.is_dir():
        return False
    # A real .git directory always contains a HEAD file.
    # Bare repos and regular repos all have it.
    # Spurious .git dirs (e.g. created by GitKraken) do not.
    if name == ".git":
        return (vcs_entry / "HEAD").exists()
    return True


@cache
def find_vcs_root(
    location: str | Path = "",
    dirs: tuple[str, ...] = (".git", ".hg", ".svn"),
    default: str = "",
) -> str:
    """Return current repository root directory.

    Args:
        location: Location to begin searching from.
        dirs: VCS config directory names to look for.
        default: Default value to return if no VCS directory found.

    Returns:
        The ancestor path containing VCS folders or default if none are found.
    """
    if not location:
        location = Path.cwd()
    if isinstance(location, str):
        location = Path(location)

    prev, location = None, location.absolute()
    while prev != location:
        if any(_is_valid_vcs_dir(location, d) for d in dirs):
            return str(location)
        prev, location = (location, location.parent)
    return default


def _is_private_group(gid: int, username: str) -> bool:
    """Tell whether a group has no member other than the given user.

    Args:
        gid: Numeric group id.
        username: The only user allowed to belong to the group.

    Returns:
        True for a user-private group; False if another user belongs to it or it cannot be
        determined (no grp/pwd modules, unknown group).
    """
    try:
        import grp  # noqa: PLC0415
        import pwd  # noqa: PLC0415
    except ImportError:  # pragma: no cover
        return False
    try:
        members = set(grp.getgrgid(gid).gr_mem)
        members.update(user.pw_name for user in pwd.getpwall() if user.pw_gid == gid)
    except (KeyError, OSError):
        return False
    return members <= {username}


def _is_trusted_config_entry(path: Path) -> bool:
    """Tell whether a file or directory is safe to read project config from.

    An entry is trusted when it is owned by the current user or root and is not world-writable
    nor group-writable, except that group-write is accepted when the group has no member other
    than the current user (user-private groups, e.g. umask 002). Without POSIX ownership
    information (Windows) every entry is trusted, preserving the previous behavior.

    Args:
        path: File or directory to check.

    Returns:
        False if another local user could have planted or modified the entry.
    """
    if not hasattr(os, "getuid"):
        return True
    try:
        info = path.stat()
    except OSError:
        return False
    if info.st_uid not in (os.getuid(), 0) or info.st_mode & stat.S_IWOTH:
        return False
    if not info.st_mode & stat.S_IWGRP:
        return True
    try:
        import pwd  # noqa: PLC0415

        username = pwd.getpwuid(os.getuid()).pw_name
    except (ImportError, KeyError):
        return False
    return _is_private_group(info.st_gid, username)


def _is_trusted_config_path(directory: Path, filename: str) -> bool:
    """Tell whether every entry leading from a directory to a config file is trusted.

    Args:
        directory: Directory the config file name is relative to.
        filename: Config file name, possibly with subdirectories.

    Returns:
        False if any intermediate directory (e.g. .config, .config/molecule) or the config
        file itself is untrusted.
    """
    current = directory
    for part in Path(filename).parts:
        current /= part
        if not _is_trusted_config_entry(current):
            return False
    return True


def _warn_skipped_config(candidate: Path, reason: str) -> None:
    """Log a warning when an untrusted location skipped a config file that exists.

    Args:
        candidate: Config file path that was skipped.
        reason: Why the location was not trusted.
    """
    if candidate.is_file():
        LOG.warning(
            "Ignoring config file %s: %s. Fix the permissions or move the project to use it.",
            candidate,
            reason,
        )


def lookup_config_file(filename: str) -> str | None:
    """Return config file PATH.

    Args:
        filename: Config file name to find.

    Returns:
        Path to config file or None if not found.
    """
    search_paths: list[Path] = []

    # project root (VCS root)
    vcs_root = find_vcs_root(default="")
    root = Path(vcs_root).expanduser() if vcs_root else None
    if root:
        search_paths.append(root / filename)

    # current working directory and its ancestors (up to the VCS root if any),
    # so projects without a VCS directory are still supported. The home directory
    # is left to the final fallback so the collection config keeps precedence.
    # cwd is always searched (the user chose to run there), but the walk stops at the
    # first ancestor that is group/world-writable or owned by another user (e.g. /tmp),
    # and ancestor candidates whose own subdirectories (e.g. .config/molecule) or config
    # file are untrusted are skipped, so config planted by another local user is never picked up.
    home = Path.home()
    # compare resolved paths: HOME may be spelled through a symlink while cwd is physical
    resolved_home = home.resolve()
    resolved_root = root.resolve() if root else None
    cwd = Path.cwd()
    for directory in (cwd, *cwd.parents):
        if directory.resolve() == resolved_home and directory.resolve() != resolved_root:
            break
        if directory != cwd and not _is_trusted_config_entry(directory):
            _warn_skipped_config(
                directory / filename,
                f"directory {directory} is owned by another user or writable by other users",
            )
            break
        if directory == cwd or _is_trusted_config_path(directory, filename):
            search_paths.append(directory / filename)
        else:
            _warn_skipped_config(
                directory / filename,
                f"a config subdirectory or the config file under {directory} is owned by "
                "another user or writable by other users",
            )
        if resolved_root and directory.resolve() == resolved_root:
            break

    # collection path
    collection_dir, _ = get_collection_metadata()
    if collection_dir:
        search_paths.append(Path(collection_dir / MOLECULE_COLLECTION_ROOT / Path(filename).name))

    # home directory
    search_paths.append(home / filename)

    for path in search_paths:
        if path.is_file():
            LOG.info("Found config file %s", path)
            return str(path)
    return None


def boolean(value: object, *, default: bool | None = None) -> bool:
    """Evaluate any object as boolean matching ansible behavior.

    Args:
        value: The value to evaluate as a boolean.
        default: If provided, return this value for invalid inputs instead of raising TypeError.

    Returns:
        The boolean value of value, or default if value is invalid and default is provided.

    Raises:
        TypeError: If value does not resolve to a valid boolean and no default is provided.
    """
    # Based on https://github.com/ansible/ansible/blob/devel/lib/ansible/module_utils/parsing/convert_bool.py

    BOOLEANS_TRUE = frozenset(  # noqa: N806
        ("y", "yes", "on", "1", "true", "t", 1, 1.0, True),
    )
    BOOLEANS_FALSE = frozenset(  # noqa: N806
        ("n", "no", "off", "0", "false", "f", 0, 0.0, False, ""),
    )
    BOOLEANS = BOOLEANS_TRUE.union(BOOLEANS_FALSE)  # noqa: N806

    if isinstance(value, bool):
        return value

    normalized_value = str(value).lower().strip()

    if normalized_value in BOOLEANS_TRUE:
        return True
    if normalized_value in BOOLEANS_FALSE:
        return False

    # If we have a default, return it for invalid values
    if default is not None:
        return default

    raise TypeError(  # noqa: TRY003
        f"The value '{value!s}' is not a valid boolean.  Valid booleans include: {', '.join(repr(i) for i in BOOLEANS)!s}",  # noqa: EM102
    )


def dict2args(data: MutableMapping[str, str | bool]) -> list[str]:
    """Convert a dictionary of options to command like arguments.

    Args:
        data: Arguments dictionary to flatten.

    Returns:
        A list of command-like flags represented by the dictionary.
    """
    result = []
    # keep sorting in order to achieve a predictable behavior
    for k, v in sorted(data.items()):
        if v is not False:
            prefix = "-" if len(k) == 1 else "--"
            result.append(f"{prefix}{k}".replace("_", "-"))
            if v is not True:
                # { foo: True } should produce --foo without any values
                result.append(v)
    return result


def oxford_comma(listed: Iterable[bool | str | Path], condition: str = "and") -> str:
    """Format a list into a sentence.

    Args:
        listed: List of string entries to modify
        condition: String to splice into string, usually 'and'

    Returns:
        Modified string
    """
    match [f"'{entry!s}'" for entry in listed]:
        case [one]:
            return one
        case [one, two]:
            return f"{one} {condition} {two}"
        case [*front, back]:
            return f"{', '.join(front)}, {condition} {back}"
        case _:
            return ""


@cache
def get_collection_metadata() -> tuple[Path, CollectionData] | tuple[None, None]:
    """Get collection directory and metadata.

    Returns:
        Tuple of (collection_directory, collection_data) if in a valid collection,
        or (None, None) if not in collection or galaxy.yml is invalid.
        Collection data dict contains at least 'name' and 'namespace' keys.
        Only returns collection info when galaxy.yml is valid.
    """
    cwd = Path.cwd()
    galaxy_file = cwd / "galaxy.yml"

    try:
        galaxy_data: CollectionData = safe_load_file(galaxy_file)
        important_keys = {"name", "namespace"}

        if not isinstance(galaxy_data, dict):
            LOG.warning("Invalid galaxy.yml format at %s", galaxy_file)
            return None, None

        if missing_keys := important_keys.difference(galaxy_data.keys()):
            LOG.warning(
                "galaxy.yml at %s is missing required fields: %s",
                galaxy_file,
                oxford_comma(missing_keys),
            )
            return None, None
    except FileNotFoundError:
        LOG.debug("No galaxy.yml found at %s", galaxy_file)
        return None, None
    except (OSError, yaml.YAMLError, MoleculeError) as exc:
        LOG.warning("Failed to load galaxy.yml at %s: %s", galaxy_file, exc)
        return None, None
    else:
        LOG.debug("Found galaxy.yml at %s", galaxy_file)
        return cwd, galaxy_data


@cache
def get_effective_molecule_glob() -> str:
    """Get the appropriate glob pattern.

    Returns:
        Glob pattern string for finding molecule.yml files.
        Returns MOLECULE_COLLECTION_GLOB if in collection,
        otherwise returns MOLECULE_GLOB.
    """
    # User provided
    if "MOLECULE_GLOB" in os.environ:
        return os.environ["MOLECULE_GLOB"]

    # No collection detected
    collection_dir, collection_data = get_collection_metadata()
    if not collection_dir or not collection_data:
        return MOLECULE_GLOB

    # Molecule found in root of collection
    if (Path.cwd() / MOLECULE_ROOT).exists():
        msg = f"Molecule scenarios should migrate to '{MOLECULE_COLLECTION_ROOT}'"
        LOG.warning(msg)
        return MOLECULE_GLOB

    # Molecule not found in collection use extensions
    msg = f"Collection '{collection_data['namespace']}.{collection_data['name']}' detected."
    LOG.info(msg)
    msg = f"Scenarios will be used from '{MOLECULE_COLLECTION_ROOT}'"
    LOG.info(msg)
    return MOLECULE_COLLECTION_GLOB


def to_bool(a: object) -> bool:
    """Return a bool for the arg.

    Args:
        a: A value to coerce to bool.

    Returns:
        A bool representation of a.
    """
    if a is None or isinstance(a, bool):
        return bool(a)
    if isinstance(a, str):
        a = a.lower()
    return a in ("yes", "on", "1", "true", 1)
